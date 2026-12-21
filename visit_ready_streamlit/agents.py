"""The three Visit Ready agents, on the Claude API.

1. Clearance agent (the clinic's front desk): answers staff, reads the schedule, hands work to the others.
2. Prior auth agent (the clinic's authorization desk): deadlines, documents, drafts, submit requests.
3. Health plan agent (Maple Care's benefits desk): plan rules only. It never receives patient names or visit ids.

Each agent is a manual tool-use loop. Anything that goes out of the clinic (submitting a prior authorization,
sending a cost estimate) is only queued here; a person confirms it in the app.
"""

from __future__ import annotations

import json
import os
import re
from typing import Callable

import anthropic

import core

MODEL = os.environ.get("VISIT_READY_MODEL", "claude-opus-5-5")
MAX_ROUNDS = 12

Handler = Callable[[dict], object]


def has_key() -> bool:
    """True when the app was given an Anthropic API key (Databricks secret resource or environment)."""
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties or {}, "required": required or []}}


def run_loop(client: anthropic.Anthropic, system: str, messages: list, tools: list[dict],
             handlers: dict[str, Handler]) -> str:
    """Run one agent until it answers. Appends every turn to `messages` (append-only) and returns the answer text."""
    for _ in range(MAX_ROUNDS):
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=system,
            messages=messages,
            tools=tools,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason == "refusal":
            return "The model declined this request."
        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if b.type == "text").strip() or "(no answer)"
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            try:
                out = handlers[block.name](dict(block.input or {}))
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": out if isinstance(out, str) else json.dumps(out, default=str)})
            except Exception as err:  # the agent sees the error and carries on
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {err}",
                                "is_error": True})
        messages.append({"role": "user", "content": results})
    return "The agents stopped after too many steps. Try a narrower question."


def redact(text: str) -> tuple[str, bool]:
    """Remove patient names and visit ids before anything goes to the health plan."""
    out = re.sub(r"\bA-\d{3}\b", "[visit]", re.sub(r"\bPatient [A-Z]\b", "[patient]", str(text or "")))
    return out, out != str(text or "")


class VisitReadyAgents:
    """The three agents over one demo state.

    :param state: The demo state from core.fresh(); agents read and change it.
    :param pending: The list of actions waiting for a person to confirm; agents append to it.
    :param log: The list of (agent, what it did) lines shown in the app.
    """

    def __init__(self, state: dict, pending: list, log: list, roi_inputs: dict,
                 client: anthropic.Anthropic | None = None):
        self.state, self.pending, self.log, self.roi_inputs = state, pending, log, roi_inputs
        self.client = client or anthropic.Anthropic()

    def _log(self, agent: str, text: str) -> None:
        self.log.append((agent, text))

    def _visit_view(self, c: dict) -> dict:
        return {"visitId": c["visitId"], "patient": c["patient"], "day": core.fmt(c["date"]), "date": c["date"],
                "time": c["time"], "service": c["service"], "cpt": c["cpt"], "planId": c["planId"],
                "status": c["status"], "nextSteps": [f"{x['code']}: {x['nextStep']}" for x in c["codes"]],
                "notes": c["notes"], "patientCost": c["patientCost"], "basis": c["basis"], "priorAuth": c["priorAuth"]}

    def _queue(self, kind: str, visit_id: str, agent: str) -> dict:
        vid = str(visit_id).strip().upper()
        c = self.state["checks"].get(vid)
        if not c:
            raise KeyError(f"No visit {visit_id}.")
        if kind == "submit_pa" and (not c["priorAuth"] or c["priorAuth"]["status"] != "draft"):
            raise ValueError(f"Draft the prior authorization for {vid} first.")
        if kind == "send_estimate" and c["patientCost"] is None:
            raise ValueError(f"No cost estimate for {vid}.")
        if not any(p["kind"] == kind and p["visitId"] == vid for p in self.pending):
            self.pending.append({"kind": kind, "visitId": vid, "by": agent})
        self._log(agent, f"asked staff to confirm {'submitting the prior authorization' if kind == 'submit_pa' else 'sending the estimate'} for {vid}")
        return {"status": "waiting_for_staff", "note": "Queued. A person must click Confirm in the app before it goes out."}

    # ---- Agent 3: the health plan ----
    def health_plan_agent(self, args: dict) -> str:
        question, removed = redact(args.get("question", ""))
        facts = {k: args[k] for k in ("planId", "cpt", "deductibleRemaining") if args.get(k) not in (None, "")}
        self._log("Clearance agent → Health plan agent",
                  f'"{question}" {facts or ""}{" · patient identifiers removed" if removed else ""}')
        tools = [
            _tool("get_plan_benefits", "Maple Care's published plans and benefit rows: coverage, prior authorization, decision days, documents and allowed amounts. Optional planId filters the rows.",
                  {"planId": {"type": "string", "enum": list(core.PLANS)}}),
            _tool("check_service", "Check one service code on one plan: coverage, prior authorization rules and the patient's estimated cost. deductibleRemaining (USD still owed) is optional.",
                  {"planId": {"type": "string"}, "cpt": {"type": "string"}, "deductibleRemaining": {"type": "number"}},
                  ["planId", "cpt"]),
        ]

        def benefits(a: dict) -> dict:
            self._log("Health plan agent", f"read published benefits {a.get('planId') or ''}".strip())
            return core.benefits_table(a.get("planId"))

        def check(a: dict) -> dict:
            self._log("Health plan agent", f"check_service {a.get('planId')} {a.get('cpt')}")
            return core.check_service(a.get("planId"), a.get("cpt"), a.get("deductibleRemaining"))

        system = (f"You are the benefits agent of {core.PAYER}, a synthetic demo health plan. A clinic's clearance agent "
                  "asks you questions. Answer only from your tools and never guess. You do not receive, and must not ask "
                  "for, patient names or identifiers. Reply in under 100 words, plain text, no markdown.")
        content = f"Question: {question}" + (f"\nDetails given: {json.dumps(facts)}" if facts else "")
        answer = run_loop(self.client, system, [{"role": "user", "content": content}], tools,
                          {"get_plan_benefits": benefits, "check_service": check})
        self._log("Health plan agent → Clearance agent", "answered")
        return answer

    # ---- Agent 2: prior authorization ----
    def prior_auth_agent(self, args: dict) -> str:
        request = str(args.get("request", ""))
        self._log("Clearance agent → Prior auth agent", f'"{request}"')
        tools = [
            _tool("get_visit_check", "One visit's check: plan, service, status, next steps and prior authorization details (status, decision days, send-by date, documents).",
                  {"visitId": {"type": "string"}}, ["visitId"]),
            _tool("list_prior_auth_visits", "Every visit in the next 14 days that needs prior authorization, with status and dates."),
            _tool("draft_prior_auth", "Create a draft prior authorization request for a visit. It stays in the clinic; nothing is sent. Returns the document checklist.",
                  {"visitId": {"type": "string"}}, ["visitId"]),
            _tool("request_submit_prior_auth", "Queue a drafted request for staff to confirm in the app; it is sent to the health plan only after they confirm.",
                  {"visitId": {"type": "string"}}, ["visitId"]),
        ]

        def get_check(a: dict) -> dict:
            self._log("Prior auth agent", f"read visit {a.get('visitId')}")
            return core.get_check(self.state, a.get("visitId"))

        def list_pa(_a: dict) -> list:
            self._log("Prior auth agent", "listed visits needing prior authorization")
            return [self._visit_view(c) for c in core.visits(self.state) if c["priorAuth"]]

        def draft(a: dict) -> dict:
            out = core.draft_prior_auth(self.state, a.get("visitId"))
            self._log("Prior auth agent", f"drafted the request for {out['visitId']}")
            return out

        system = (f"You are the prior authorization agent at {core.CLINIC}, a synthetic demo. Today is "
                  f"{core.fmt(self.state['today'])} ({self.state['today']}). The clinic's clearance agent sends you requests. "
                  "Use your tools; never invent dates, documents or statuses. A request must reach the plan by its send-by "
                  "date (visit date minus the plan's decision days). Drafting is safe; submitting only happens after staff "
                  "confirm. Report back in under 120 words, plain text, no markdown: status, key dates written like "
                  "'Fri, Dec 25', documents still needed, and what you did.")
        answer = run_loop(self.client, system, [{"role": "user", "content": f"Request: {request}"}], tools,
                          {"get_visit_check": get_check, "list_prior_auth_visits": list_pa, "draft_prior_auth": draft,
                           "request_submit_prior_auth": lambda a: self._queue("submit_pa", a.get("visitId"), "Prior auth agent")})
        self._log("Prior auth agent → Clearance agent", "reported back")
        return answer

    # ---- Agent 1: clearance (talks to staff) ----
    def clearance_tools(self) -> tuple[list[dict], dict[str, Handler]]:
        roi_props = {k: {"type": "number"} for k in core.ROI_FIELDS}
        tools = [
            _tool("get_schedule", "Booked visits in a window with each visit's status, next steps and patient cost. window: today, tomorrow, this_week (next 7 days), next_week (days 7-13) or all (14 days).",
                  {"window": {"type": "string", "enum": list(core.WINDOWS)}}),
            _tool("get_visit_check", "Full check for one visit id (like A-109), including the deductible still owed.",
                  {"visitId": {"type": "string"}}, ["visitId"]),
            _tool("ask_prior_auth_agent", "Hand prior authorization work (deadlines, documents, drafting, submitting) to the clinic's prior auth agent. Give a clear request with visit ids. Returns its report.",
                  {"request": {"type": "string"}}, ["request"]),
            _tool("ask_health_plan_agent", "Ask Maple Care Health Plan's agent about plan rules: coverage, prior authorization decision time and documents, or cost for a plan, service code and deductible. Never include patient names or visit ids.",
                  {"question": {"type": "string"}, "planId": {"type": "string"}, "cpt": {"type": "string"},
                   "deductibleRemaining": {"type": "number"}}, ["question"]),
            _tool("request_cost_estimate", "Queue a cost estimate for staff to confirm in the app; it goes to the patient only after they confirm.",
                  {"visitId": {"type": "string"}}, ["visitId"]),
            _tool("estimate_roi", "Yearly savings, ROI multiple and payback for automated clearance. Any assumption can be overridden; the rest use the app's ROI inputs.",
                  roi_props),
        ]

        def schedule(a: dict) -> dict:
            w = a.get("window") if a.get("window") in core.WINDOWS else "all"
            self._log("Clearance agent", f"read the schedule ({core.WINDOWS[w].lower()})")
            return {"summary": core.summary(self.state, w), "visits": [self._visit_view(c) for c in core.visits(self.state, w)]}

        def visit(a: dict) -> dict:
            self._log("Clearance agent", f"read visit {a.get('visitId')}")
            return core.get_check(self.state, a.get("visitId"))

        def roi(a: dict) -> dict:
            self._log("Clearance agent", "estimated ROI")
            inputs = dict(self.roi_inputs)
            for k in core.ROI_FIELDS:
                if isinstance(a.get(k), (int, float)):
                    inputs[k] = a[k]
            return {"assumptions": inputs, "result": core.roi(inputs, core.auto_cleared_share(self.state))}

        handlers = {"get_schedule": schedule, "get_visit_check": visit, "ask_prior_auth_agent": self.prior_auth_agent,
                    "ask_health_plan_agent": self.health_plan_agent,
                    "request_cost_estimate": lambda a: self._queue("send_estimate", a.get("visitId"), "Clearance agent"),
                    "estimate_roi": roi}
        return tools, handlers

    def clearance_system(self) -> str:
        rules = "\n".join(f"{k}: {v}" for k, v in core.RULES.items())
        return (f"You are the clearance agent at {core.CLINIC}, a synthetic demo. Today is {core.fmt(self.state['today'])} "
                f"({self.state['today']}). Patients book visits with the clinic; you help front-desk staff make every booked "
                "visit in the next 14 days ready: coverage, prior authorization and patient cost. Use your tools and never "
                f"invent data. Clearance rules:\n{rules}\n"
                "Hand prior authorization work to ask_prior_auth_agent. Ask the health plan only through ask_health_plan_agent, "
                "with plan id, service code and deductible, never patient names or visit ids. Anything that goes out waits for "
                "staff to confirm in the app. Answer in under 150 words, plain text without tables, dates like 'Fri, Dec 25', "
                "and end with the next step for staff.")

    def ask(self, history: list, question: str) -> str:
        """Ask the clearance agent. `history` is the API conversation, kept by the app and appended to."""
        self._log("Staff → Clearance agent", f'"{question}"')
        history.append({"role": "user", "content": question})
        tools, handlers = self.clearance_tools()
        return run_loop(self.client, self.clearance_system(), history, tools, handlers)
