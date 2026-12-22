"""The Visit Ready agents: patient call to claim.

Clinic side
  1. Eligibility Agent      builds an X12 270, sends it to the health plan, parses the 271.
  2. Scheduling Agent       books an in-network doctor based on the 271 (after the prior-auth window if needed).
  3. Prior Auth Agent       puts every service that needs authorization in the approval queue.
  4. Coding & Billing Agent reads the doctor's note, picks ICD-10 and CPT codes, builds the claim (837P).
Payer side
  5. Health Plan Agent      answers the 270 with a 271.

Rules and the 271 decide coverage, booking and holds. Claude (optional) only reads the note, and may only
choose codes from the master code tables. People approve every authorization and every claim.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta

import x12

AGENT_CARDS = [
    ("Eligibility Agent", "Clinic", "Builds the X12 270 request, sends it to the patient's health plan and reads the 271 reply."),
    ("Health Plan Agent", "Payer", "Answers a 270 with a 271: coverage dates, benefits, deductible, copay, prior-auth flag."),
    ("Scheduling Agent", "Clinic", "Books the earliest in-network doctor for the service; waits for the prior-auth window."),
    ("Prior Auth Agent", "Clinic", "Puts every service that needs authorization in the approval queue with the documents needed."),
    ("Coding & Billing Agent", "Clinic", "Reads the visit note, picks ICD-10 and CPT codes from the master list, builds the claim."),
]
SLOTS = ["09:00", "11:00", "14:00", "16:00"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class Master:
    """Index over the master tables."""

    def __init__(self, tables: dict) -> None:
        self.t = tables
        self.plans = {p["plan_id"]: p for p in tables["plans"]}
        self.plan_by_payer = {p["payer_id"]: p for p in tables["plans"]}
        self.members = {m["member_id"]: m for m in tables["members"]}
        self.benefits = {(b["plan_id"], b["cpt"]): b for b in tables["benefits"]}
        self.cpt = {c["cpt"]: c for c in tables["cpt_codes"]}
        self.icd = {c["code"]: c for c in tables["icd10_codes"]}
        self.docs: dict[str, list[str]] = {}
        for d in tables["pa_documents"]:
            self.docs.setdefault(d["cpt"], []).append(d["document"])


# ---------------------------------------------------------------- payer side


class HealthPlanAgent:
    def __init__(self, m: Master) -> None:
        self.m = m

    def respond(self, x270: str) -> str:
        req = x12.parse_270(x270)
        plan = self.m.plan_by_payer.get(req.get("payer_id", ""))
        member = self.m.members.get(req.get("member_id", ""))
        if not plan or not member or member["plan_id"] != plan["plan_id"]:
            return x12.build_271(req, None, plan, None, False)
        cpts = [c for c, row in self.m.cpt.items() if row["service_type"] == req["service_type"]]
        benefit = next((self.m.benefits[(plan["plan_id"], c)] for c in cpts if (plan["plan_id"], c) in self.m.benefits), None)
        if req["service_type"] == "98":  # office visits: answer for the E/M code family
            benefit = self.m.benefits.get((plan["plan_id"], "99213"), benefit)
        active = member["coverage_start"] <= req["service_date"] <= member["coverage_end"]
        return x12.build_271(req, member, plan, benefit, active)


# ---------------------------------------------------------------- clinic side


class EligibilityAgent:
    def __init__(self, m: Master, plan_agent: HealthPlanAgent) -> None:
        self.m, self.plan_agent, self.control = m, plan_agent, 0

    def verify(self, member_id: str, first: str, last: str, payer_id: str, cpt: str, service_date: str) -> dict:
        self.control += 1
        plan = self.m.plan_by_payer[payer_id]
        stc = self.m.cpt[cpt]["service_type"]
        trace = f"VR{date.today().strftime('%m%d')}{self.control:04d}"
        x270 = x12.build_270(member_id, first, last, plan["payer"], payer_id, stc, service_date, trace, self.control)
        x271 = self.plan_agent.respond(x270)
        return {"x270": x270, "x271": x271, "service_type": stc, "plan": plan, "parsed": x12.parse_271(x271, stc)}


class SchedulingAgent:
    def __init__(self, m: Master) -> None:
        self.m = m

    def book(self, cpt: str, elig: dict, preferred: str, booked: set, today: date) -> dict:
        p, plan = elig["parsed"], elig["plan"]
        if not p["found"]:
            return {"booked": False, "reason": "The health plan could not find this member (271 AAA*75). Ask for the current insurance card; nothing booked."}
        if not p["active"]:
            return {"booked": False, "reason": f"Coverage is not active (271 EB*6, ended {p['coverage_end']}). Ask about new insurance or self-pay; nothing booked."}
        if p["covered"] is False:
            return {"booked": False, "reason": f"{self.m.cpt[cpt]['description']} is not covered by {plan['plan_name']} (271 EB*I). Offer self-pay or another service; nothing booked."}
        specialty = self.m.cpt[cpt]["specialty"]
        doctors = [d for d in self.m.t["doctors"] if d["specialty"] == specialty and plan["plan_id"] in d["networks"].split("|")]
        if not doctors:
            return {"booked": False, "reason": f"No in-network {specialty} doctor for {plan['plan_name']}."}
        earliest = max(date.fromisoformat(preferred), today)
        note = ""
        if p["auth_required"]:
            pa_ready = today + timedelta(days=int(plan["pa_turnaround_days"]))
            if pa_ready > earliest:
                earliest, note = pa_ready, f" Booked after the plan's {plan['pa_turnaround_days']}-day prior-auth decision time."
        for offset in range(60):
            day = earliest + timedelta(days=offset)
            for slot in SLOTS:
                for d in doctors:
                    if WEEKDAYS[day.weekday()] in d["days"].split("|") and (d["doctor_id"], day.isoformat(), slot) not in booked:
                        status = "Booked, pending prior authorization" if p["auth_required"] else "Booked"
                        return {"booked": True, "reason": f"In-network {specialty} slot found.{note}",
                                "appointment": {"doctor_id": d["doctor_id"], "doctor": d["name"], "npi": d["npi"],
                                                "specialty": specialty, "date": day.isoformat(), "time": slot, "status": status}}
        return {"booked": False, "reason": "No free slot in the next 60 days."}


class PriorAuthAgent:
    def __init__(self, m: Master) -> None:
        self.m = m

    def request(self, appt: dict, elig: dict, today: date) -> dict | None:
        if not elig["parsed"]["auth_required"]:
            return None
        return {"appt_id": appt["appt_id"], "member_id": appt["member_id"], "patient": appt["patient"], "cpt": appt["cpt"],
                "service": self.m.cpt[appt["cpt"]]["description"], "payer": elig["plan"]["payer"], "visit_date": appt["date"],
                "documents": self.m.docs.get(appt["cpt"], []), "send_by": today.isoformat(), "status": "Pending approval",
                "auth_number": ""}


# ---------------------------------------------------------------- coding and billing


def _sentence(note: str, word: str) -> str:
    for s in re.split(r"(?<=[.;])\s+", note):
        if word.lower() in s.lower():
            return s.strip()
    return ""


def code_with_rules(note: str, cpt: str, m: Master) -> dict:
    low = note.lower()
    dx = []
    for code, row in m.icd.items():
        hits = [k for k in row["keywords"].split("|") if k and k in low]
        if hits:
            first = min(hits, key=low.index)
            dx.append({"code": code, "evidence": _sentence(note, first), "_at": low.index(first)})
    replaced = {r for d in dx for r in m.icd[d["code"]]["replaces"].split("|") if r}
    # principal diagnosis first: the condition the note documents first
    dx = [{"code": d["code"], "evidence": d["evidence"]} for d in sorted(dx, key=lambda d: d["_at"]) if d["code"] not in replaced]
    px = [{"cpt": cpt, "units": 1, "evidence": "Scheduled service"}]
    for code, row in m.cpt.items():
        hit = next((k for k in row["keywords"].split("|") if k and k in low), None)
        if hit and code != cpt and not row["bookable"]:
            px.append({"cpt": code, "units": 1, "evidence": _sentence(note, hit)})
    return {"source": "Rules (keyword match against the master code tables)", "diagnoses": dx, "procedures": px, "warnings": []}


def code_with_claude(note: str, cpt: str, m: Master, client=None) -> dict:
    import anthropic

    client = client or anthropic.Anthropic()
    icd_list = "\n".join(f"{c}: {r['description']}" for c, r in m.icd.items())
    cpt_list = "\n".join(f"{c}: {r['description']}" for c, r in m.cpt.items())
    prompt = (f"Visit note:\n{note}\n\nScheduled service CPT: {cpt}\n\nAllowed ICD-10 codes:\n{icd_list}\n\nAllowed CPT codes:\n{cpt_list}\n\n"
              'Return JSON only: {"diagnoses":[{"code":"...","evidence":"exact sentence from the note"}],'
              '"procedures":[{"cpt":"...","units":1,"evidence":"exact sentence from the note"}]}. '
              "List the principal diagnosis first. Do not code a symptom when a related definitive diagnosis is documented.")
    response = client.beta.messages.create(
        model=os.environ.get("VISIT_READY_MODEL", "claude-opus-5-5"), max_tokens=4000,
        system="You are a careful medical coding assistant for a demo with synthetic notes. Choose codes only from the "
               "allowed lists and only when the note documents them. Never invent codes.",
        messages=[{"role": "user", "content": prompt}], output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    if response.stop_reason == "refusal":
        raise ValueError("model declined")
    text = "".join(b.text for b in response.content if b.type == "text")
    found = re.search(r"\{.*\}", text, re.S)
    raw = json.loads(found.group(0)) if found else {}
    warnings, dx, px = [], [], []
    for d in raw.get("diagnoses", []):
        (dx if d.get("code") in m.icd else warnings).append(d if d.get("code") in m.icd else f"Dropped unknown ICD-10 code {d.get('code')}")
    for p in raw.get("procedures", []):
        if p.get("cpt") in m.cpt:
            px.append({"cpt": p["cpt"], "units": int(p.get("units") or 1), "evidence": p.get("evidence", "")})
        else:
            warnings.append(f"Dropped unknown CPT code {p.get('cpt')}")
    if not any(p["cpt"] == cpt for p in px):
        px.insert(0, {"cpt": cpt, "units": 1, "evidence": "Scheduled service"})
    return {"source": "Claude (codes limited to the master code tables)", "diagnoses": dx, "procedures": px, "warnings": warnings}


def code_note(note: str, cpt: str, m: Master, use_claude: bool, client=None) -> dict:
    if use_claude:
        try:
            return code_with_claude(note, cpt, m, client)
        except Exception as err:  # noqa: BLE001 - fall back to rules so billing still works
            out = code_with_rules(note, cpt, m)
            out["warnings"].append(f"Claude was unavailable ({type(err).__name__}); used rules instead.")
            return out
    return code_with_rules(note, cpt, m)


def build_claim(appt: dict, coding: dict, elig: dict, m: Master, claim_no: int) -> dict:
    plan, p = elig["plan"], elig["parsed"]
    remaining = float(p["deductible_remaining"] or 0)
    coins = float(plan["coinsurance_pct"]) / 100
    lines, notes = [], []
    for proc in coding["procedures"]:
        b = m.benefits.get((plan["plan_id"], proc["cpt"]))
        allowed = float(b["allowed_amount"]) * proc["units"] if b else 0.0
        if not b or not b["covered"]:
            notes.append(f"{proc['cpt']} is not covered by {plan['plan_name']}: patient responsibility.")
            patient = allowed
        elif b["copay_applies"]:
            patient = min(float(plan["copay"]), allowed)
        else:
            ded = min(remaining, allowed)
            remaining -= ded
            patient = ded + (allowed - ded) * coins
        lines.append({"cpt": proc["cpt"], "description": m.cpt[proc["cpt"]]["description"], "units": proc["units"],
                      "charge": allowed, "patient": round(patient, 2), "plan_pays": round(allowed - patient, 2),
                      "needs_auth": bool(b and b["pa_required"])})
    claim = {"claim_id": f"CLM{claim_no:05d}", "appt_id": appt["appt_id"], "member_id": appt["member_id"],
             "first": appt["first"], "last": appt["last"], "payer": plan["payer"], "payer_id": plan["payer_id"],
             "service_date": appt["date"], "doctor_npi": appt["npi"],
             "doctor_first": appt["doctor"].replace("Dr. ", "").split()[0].upper(),
             "doctor_last": appt["doctor"].split()[-1].upper(),
             "diagnoses": [{"code": d["code"], "description": m.icd[d["code"]]["description"]} for d in coding["diagnoses"]],
             "lines": lines, "total_charge": round(sum(x["charge"] for x in lines), 2),
             "patient_total": round(sum(x["patient"] for x in lines), 2), "notes": notes, "status": "Pending review"}
    if not claim["diagnoses"]:
        claim["notes"].append("No diagnosis found in the note: a coder must add one before submitting.")
    return claim


def claim_hold(claim: dict, auth_queue: list[dict]) -> str:
    """Why a claim can't go out yet, or '' if it can."""
    if not claim["diagnoses"]:
        return "No diagnosis code."
    for line in claim["lines"]:
        if line["needs_auth"]:
            item = next((a for a in auth_queue if a["appt_id"] == claim["appt_id"]), None)
            if not item or item["status"] != "Approved":
                return f"{line['cpt']} needs prior authorization, which is not approved yet."
    return ""


def has_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))
