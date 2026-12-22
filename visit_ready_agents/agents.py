"""The three Visit Ready agents.

1. Health Plan Agent   - the payer's side. Answers coverage and benefit questions from a member ID only.
2. Prior Auth Agent    - the clinic's authorization desk. Checks documents and deadlines, drafts requests.
3. Front Desk Agent    - the clinic's coordinator. Clears each booked visit by asking the other two,
                         estimates what the patient owes, and decides: ready, needs approval, or needs a person.

Agents talk by messages (skill + JSON request -> JSON response) recorded on a Bus, the same shape an
agent-to-agent API would use. Rules make every decision; nothing leaves the clinic until a person approves.
An optional Claude call writes a plain-English note for staff.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

AGENT_CARDS = {
    "health_plan": {"name": "Health Plan Agent", "side": "Payer",
                    "skills": [{"id": "check_eligibility", "input": "member_id, cpt, service_date, auth_number",
                                "output": "coverage, benefit, prior-auth requirement"}],
                    "privacy": "Receives a member ID and service code only; never a patient name."},
    "prior_auth": {"name": "Prior Auth Agent", "side": "Clinic",
                   "skills": [{"id": "prepare_prior_auth", "input": "visit, required documents, attached documents",
                               "output": "status, missing documents, send-by date"}],
                   "privacy": "Works on the clinic's own records."},
    "front_desk": {"name": "Front Desk Agent", "side": "Clinic",
                   "skills": [{"id": "clear_visit", "input": "appointment",
                               "output": "route, reasons, proposed actions, patient cost"}],
                   "privacy": "Coordinates; proposes actions that a person approves."},
}

ROUTES = {"ready": "Ready", "approval": "Needs approval", "waiting": "Waiting on plan", "person": "Needs a person"}


class Bus:
    """Records every agent-to-agent message, like an API log."""

    def __init__(self) -> None:
        self.messages: list[dict] = []

    def send(self, sender: str, receiver: str, skill: str, request: dict, handler) -> dict:
        response = handler(request)
        self.messages.append({"from": sender, "to": receiver, "skill": skill, "request": request, "response": response})
        return response


class HealthPlanAgent:
    def __init__(self, master: dict) -> None:
        self.plans = {p["plan_id"]: p for p in master["plans"]}
        self.members = {m["member_id"]: m for m in master["members"]}
        self.benefits = {(b["plan_id"], b["cpt"]): b for b in master["benefits"]}
        self.auths = {a["auth_number"]: a for a in master["prior_auths"]}
        self.docs: dict[str, list[str]] = {}
        for d in master["pa_documents"]:
            self.docs.setdefault(d["cpt"], []).append(d["document"])

    def check_eligibility(self, req: dict) -> dict:
        m = self.members.get(req["member_id"])
        if not m:
            return {"found": False}
        plan, cpt, day = self.plans[m["plan_id"]], req["cpt"], req["service_date"]
        b = self.benefits.get((m["plan_id"], cpt)) or {"covered": False, "pa_required": False,
                                                       "allowed_amount": 0, "copay_applies": False}
        a = self.auths.get(req.get("auth_number") or "")
        on_file = bool(a and a["member_id"] == req["member_id"] and a["cpt"] == cpt
                       and a["status"] == "approved" and a["valid_to"] >= day)
        return {
            "found": True, "plan_name": plan["plan_name"], "payer": plan["payer"],
            "active": m["coverage_start"] <= day <= m["coverage_end"], "coverage_end": m["coverage_end"],
            "covered": bool(b["covered"]), "pa_required": bool(b["pa_required"]), "auth_on_file": on_file,
            "pa_turnaround_days": int(plan["pa_turnaround_days"]),
            "required_documents": self.docs.get(cpt, []) if b["pa_required"] else [],
            "benefit": {"allowed_amount": float(b["allowed_amount"]), "copay_applies": bool(b["copay_applies"]),
                        "copay": float(plan["copay"]), "coinsurance_pct": float(plan["coinsurance_pct"]),
                        "deductible_remaining": max(float(plan["deductible"]) - float(m["deductible_met"]), 0.0)},
        }


class PriorAuthAgent:
    def __init__(self, submitted: set[str]) -> None:
        self.submitted = submitted  # appointment ids whose request a person approved

    def prepare(self, req: dict) -> dict:
        if req["auth_on_file"]:
            return {"status": "on_file"}
        if req["appt_id"] in self.submitted:
            return {"status": "submitted"}
        attached = {d for d in req["docs_attached"].split("|") if d}
        missing = [d for d in req["required_documents"] if d not in attached]
        send_by = (date.fromisoformat(req["visit_date"]) - timedelta(days=req["turnaround_days"])).isoformat()
        late = send_by < req["today"]
        status = "missing_documents" if missing else "ready_to_submit"
        return {"status": status, "missing": missing, "send_by": send_by, "late": late}


def patient_cost(benefit: dict) -> float:
    allowed = benefit["allowed_amount"]
    if benefit["copay_applies"]:
        return round(min(benefit["copay"], allowed), 2)
    ded = min(benefit["deductible_remaining"], allowed)
    return round(ded + (allowed - ded) * benefit["coinsurance_pct"] / 100, 2)


class FrontDeskAgent:
    def __init__(self, master: dict, threshold: float = 300, approved: set[str] | None = None,
                 today: date | None = None) -> None:
        self.approved = approved or set()  # action ids a person approved, e.g. "A-108:submit_prior_auth"
        submitted = {a.split(":")[0] for a in self.approved if a.endswith(":submit_prior_auth")}
        self.plan_agent, self.pa_agent = HealthPlanAgent(master), PriorAuthAgent(submitted)
        self.threshold, self.today = threshold, (today or date.today()).isoformat()

    def clear(self, appt: dict) -> dict:
        bus = Bus()
        elig = bus.send("front_desk", "health_plan", "check_eligibility",
                        {"member_id": appt["member_id"], "cpt": appt["cpt"], "service_date": appt["visit_date"],
                         "auth_number": appt["auth_number"]}, self.plan_agent.check_eligibility)
        reasons, actions, waiting, cost = [], [], False, None
        if not elig["found"]:
            reasons.append(f"Member {appt['member_id']} not found at the health plan. Ask for the current insurance card.")
        elif not elig["active"]:
            reasons.append(f"Coverage ended {elig['coverage_end']}. Ask the patient about new insurance.")
        elif not elig["covered"]:
            reasons.append(f"{appt['service_name']} is not covered by {elig['plan_name']}. Discuss self-pay or another service.")
        else:
            cost = patient_cost(elig["benefit"])
            if elig["pa_required"]:
                pa = bus.send("front_desk", "prior_auth", "prepare_prior_auth",
                              {"appt_id": appt["appt_id"], "visit_date": appt["visit_date"], "today": self.today,
                               "auth_on_file": elig["auth_on_file"], "required_documents": elig["required_documents"],
                               "docs_attached": appt["docs_attached"], "turnaround_days": elig["pa_turnaround_days"]},
                              self.pa_agent.prepare)
                if pa["status"] == "submitted":
                    waiting = True
                elif pa["status"] == "missing_documents":
                    reasons.append("Prior authorization needed; missing: " + "; ".join(pa["missing"])
                                   + f". Send by {pa['send_by']}." + (" Already late: ask the plan for an urgent review or reschedule." if pa["late"] else ""))
                elif pa["status"] == "ready_to_submit" and pa["late"]:
                    reasons.append(f"Prior authorization is ready but the send-by date {pa['send_by']} has passed. Ask for an urgent review or reschedule.")
                elif pa["status"] == "ready_to_submit":
                    actions.append({"id": f"{appt['appt_id']}:submit_prior_auth", "kind": "submit_prior_auth",
                                    "label": f"Submit prior authorization to {elig['payer']} (send by {pa['send_by']})"})
            if cost >= self.threshold:
                aid = f"{appt['appt_id']}:send_estimate"
                if aid not in self.approved:
                    actions.append({"id": aid, "kind": "send_estimate",
                                    "label": f"Send the patient a cost estimate of about ${cost:,.0f}"})
        route = "person" if reasons else "approval" if actions else "waiting" if waiting else "ready"
        return {"appt": appt, "route": route, "reasons": reasons, "actions": actions, "patient_cost": cost,
                "plan": elig.get("plan_name", "Unknown"), "messages": bus.messages}


def clear_all(master: dict, start: str, end: str, threshold: float, approved: set[str],
              today: date | None = None) -> list[dict]:
    agent = FrontDeskAgent(master, threshold, approved, today)
    appts = sorted((a for a in master["appointments"] if start <= a["visit_date"] <= end),
                   key=lambda a: (a["visit_date"], a["visit_time"]))
    return [agent.clear(a) for a in appts]


# ---------------------------------------------------------------- optional Claude note


def has_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def staff_note(result: dict, client=None) -> str:
    """Ask Claude for a 3-line note for front-desk staff. Uses only the agents' facts; no patient names."""
    import anthropic

    client = client or anthropic.Anthropic()
    a = result["appt"]
    facts = {"appointment": a["appt_id"], "date": a["visit_date"], "service": a["service_name"], "plan": result["plan"],
             "outcome": ROUTES[result["route"]], "reasons": result["reasons"],
             "proposed_actions": [x["label"] for x in result["actions"]], "patient_cost": result["patient_cost"]}
    response = client.beta.messages.create(
        model=os.environ.get("VISIT_READY_MODEL", "claude-opus-5-5"),
        max_tokens=2000,
        system="You write short notes for a clinic front desk. Use only the facts given. No medical advice. "
               "At most 3 short lines: the situation, then the next step. Plain text.",
        messages=[{"role": "user", "content": str(facts)}],
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        return "The model declined to write this note."
    return "".join(b.text for b in response.content if b.type == "text").strip()
