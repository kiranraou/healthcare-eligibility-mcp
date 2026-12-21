"""Visit Ready: the clinic's schedule, the health plan's published rules, the clearance rules and the ROI model.

Everything here is synthetic demo data. It mirrors visit_ready_web (the open-web version) so both demos
give the same answers. Dates are relative to today, so the demo never goes stale.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta

# ---- Maple Care Health Plan: published rules (synthetic) ----
PAYER = "Maple Care Health Plan"

PLANS = {
    "PPO_GOLD": {"name": "Maple PPO Gold", "deductible": 500, "officeCopay": 25, "coinsurancePct": 20},
    "HMO_SILVER": {"name": "Maple HMO Silver", "deductible": 1500, "officeCopay": 40, "coinsurancePct": 30},
}

SERVICES = {
    "99213": "Office visit",
    "71046": "Chest X-ray",
    "73721": "Knee MRI",
    "97110": "Physical therapy",
    "29881": "Knee arthroscopy (surgery)",
}

PA_DOCUMENTS = {
    "73721": ["Clinical notes from the last 60 days", "6 weeks of physiotherapy or medication documented",
              "Knee X-ray report", "ICD-10 diagnosis code"],
    "29881": ["Clinical notes from the last 60 days", "Knee MRI report", "Failed conservative treatment documented",
              "Surgeon's operative plan", "ICD-10 diagnosis code"],
}

PA_TURNAROUND_DAYS = {"PPO_GOLD": 3, "HMO_SILVER": 5}

# plan|cpt -> (covered, prior authorization required, allowed amount in USD, copay applies)
BENEFITS = {
    "PPO_GOLD|99213": (True, False, 110, True),
    "PPO_GOLD|71046": (True, False, 90, False),
    "PPO_GOLD|73721": (True, True, 950, False),
    "PPO_GOLD|97110": (True, False, 60, False),
    "PPO_GOLD|29881": (True, True, 2400, False),
    "HMO_SILVER|99213": (True, False, 95, True),
    "HMO_SILVER|71046": (True, False, 80, False),
    "HMO_SILVER|73721": (True, True, 820, False),
    "HMO_SILVER|97110": (False, False, 0, False),
    "HMO_SILVER|29881": (True, True, 2100, False),
}


def benefit_row(plan_id: str, cpt: str) -> dict | None:
    """One published benefit row, or None when the plan or service is unknown."""
    b = BENEFITS.get(f"{plan_id}|{cpt}")
    if not b:
        return None
    covered, pa, allowed, copay = b
    row = {"planId": plan_id, "cpt": cpt, "service": SERVICES[cpt], "covered": covered,
           "priorAuthRequired": pa, "allowedAmount": allowed, "copayApplies": copay}
    if pa and covered:
        row["priorAuthTurnaroundDays"] = PA_TURNAROUND_DAYS[plan_id]
        row["priorAuthDocuments"] = list(PA_DOCUMENTS[cpt])
    return row


def benefits_table(plan_id: str | None = None) -> dict:
    """The plan's whole public benefit table, optionally for one plan."""
    rows = [benefit_row(p, c) for p in PLANS for c in SERVICES]
    if plan_id:
        rows = [r for r in rows if r["planId"] == plan_id]
    return {"payer": PAYER, "plans": [{"planId": k, **v} for k, v in PLANS.items()], "services": rows}


def patient_cost(plan: dict, row: dict, deductible_remaining: float) -> tuple[float, str]:
    """What the patient pays for one covered service, and how it was worked out."""
    if row["copayApplies"]:
        return min(plan["officeCopay"], row["allowedAmount"]), f"Office copay of ${plan['officeCopay']}."
    allowed = row["allowedAmount"]
    ded = min(deductible_remaining, allowed)
    cost = round(ded + (allowed - ded) * plan["coinsurancePct"] / 100, 2)
    return cost, f"${ded:g} toward the deductible, then {plan['coinsurancePct']}% coinsurance on ${allowed - ded:g}."


def check_service(plan_id: str, cpt: str, deductible_remaining: float | None = None) -> dict:
    """The health plan's check of one service on one plan, with the patient's estimated cost."""
    plan = PLANS.get(str(plan_id))
    if not plan:
        return {"ok": False, "reason": f'No plan "{plan_id}". Plans: {", ".join(PLANS)}.'}
    row = benefit_row(str(plan_id), str(cpt))
    if not row:
        return {"ok": False, "reason": f'Unknown service code "{cpt}". Codes: {", ".join(SERVICES)}.'}
    remaining = plan["deductible"] if deductible_remaining in (None, "") else float(deductible_remaining)
    if remaining < 0 or remaining > plan["deductible"]:
        return {"ok": False, "reason": f"deductibleRemaining must be 0 to {plan['deductible']}."}
    out = {"ok": True, "payer": PAYER, "planName": plan["name"], **row, "patientCost": None,
           "basis": "Not covered: the patient pays the clinic's self-pay price."}
    if row["covered"]:
        out["patientCost"], out["basis"] = patient_cost(plan, row, remaining)
    return out


# ---- Visit Ready Clinic: schedule and clearance rules (synthetic) ----
CLINIC = "Visit Ready Clinic"
HORIZON_DAYS = 14

RULES = {
    "COV0": "Health plan API unreachable: check eligibility by phone or portal.",
    "COV1": "Plan not recognized by the health plan: ask the patient for a current card.",
    "COV2": "Coverage ends before the visit: ask for new insurance or offer self-pay.",
    "COV3": "Service not covered on this plan: discuss self-pay or an alternative before the visit.",
    "PA1": "Prior authorization needed: send the request by {date}.",
    "PA2": "Prior authorization can't be decided before the visit ({date}): ask the plan for an urgent review, or reschedule.",
    "PA3": "Prior authorization submitted: decision expected by {date}. Follow up if no answer by then.",
    "PA4": "Prior authorization denied: request a peer-to-peer review or appeal, or reschedule.",
    "EST1": "Patient cost is above the estimate threshold: send a cost estimate before the visit.",
}

WINDOWS = {"today": "Today", "tomorrow": "Tomorrow", "this_week": "Next 7 days",
           "next_week": "Week after", "all": "Next 2 weeks"}

STATUS_LABEL = {"ready": "Ready", "waiting": "Waiting", "needs_person": "Needs a person"}

SEEDS = [
    {"id": "A-101", "patient": "Patient A", "day": 0, "time": "09:00", "cpt": "99213", "planId": "PPO_GOLD", "ded": 0},
    {"id": "A-102", "patient": "Patient B", "day": 1, "time": "09:30", "cpt": "73721", "planId": "HMO_SILVER", "ded": 1300},
    {"id": "A-112", "patient": "Patient L", "day": 1, "time": "16:00", "cpt": "99213", "planId": "PPO_GOLD", "ded": 300},
    {"id": "A-103", "patient": "Patient C", "day": 2, "time": "10:00", "cpt": "71046", "planId": "PPO_GOLD", "ded": 200, "ends": 1},
    {"id": "A-104", "patient": "Patient D", "day": 3, "time": "10:30", "cpt": "97110", "planId": "HMO_SILVER", "ded": 0},
    {"id": "A-105", "patient": "Patient E", "day": 4, "time": "11:00", "cpt": "71046", "planId": "HMO_SILVER", "ded": 1300},
    {"id": "A-106", "patient": "Patient F", "day": 5, "time": "13:00", "cpt": "99213", "planId": "PPO_PLATINUM", "ded": 0},
    {"id": "A-107", "patient": "Patient G", "day": 7, "time": "13:30", "cpt": "73721", "planId": "PPO_GOLD", "ded": 500,
     "pa": {"status": "approved", "authNumber": "AUTH-55012", "day": -6}},
    {"id": "A-108", "patient": "Patient H", "day": 8, "time": "14:00", "cpt": "99213", "planId": "HMO_SILVER", "ded": 900},
    {"id": "A-109", "patient": "Patient I", "day": 10, "time": "08:30", "cpt": "29881", "planId": "PPO_GOLD", "ded": 200},
    {"id": "A-110", "patient": "Patient J", "day": 12, "time": "15:00", "cpt": "73721", "planId": "HMO_SILVER", "ded": 0,
     "pa": {"status": "submitted", "day": -2}},
    {"id": "A-111", "patient": "Patient K", "day": 14, "time": "09:00", "cpt": "29881", "planId": "HMO_SILVER", "ded": 1500,
     "pa": {"status": "denied", "day": -9}},
]

ROI_FIELDS = {
    "visitsPerDay": ("Visits a day", 120),
    "workingDaysPerYear": ("Working days a year", 250),
    "minutesPerManualCheck": ("Minutes per manual check", 12),
    "staffCostPerHour": ("Staff cost an hour ($)", 32),
    "denialRatePct": ("Claims denied today (%)", 8),
    "denialsPreventedPct": ("Denials prevented (%)", 40),
    "reworkCostPerDenial": ("Rework cost a denial ($)", 118),
    "annualPlatformCost": ("Platform cost a year ($)", 60000),
}


def fmt(iso: str | None) -> str:
    """A date as 'Fri, Dec 25'."""
    if not iso:
        return ""
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}"


def add_days(iso: str, n: int) -> str:
    return (date.fromisoformat(iso) + timedelta(days=n)).isoformat()


def days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def fresh(today: str | None = None) -> dict:
    """A new demo state: appointments, prior authorization history, sent estimates and settings."""
    today = today or date.today().isoformat()
    appts = [{"id": s["id"], "patient": s["patient"], "date": add_days(today, s["day"]), "time": s["time"],
              "cpt": s["cpt"], "planId": s["planId"], "deductibleRemaining": s["ded"],
              "coverageStart": add_days(today, -365), "coverageEnd": add_days(today, s.get("ends", 365))}
             for s in SEEDS]
    pa = {s["id"]: {"status": s["pa"]["status"], "authNumber": s["pa"].get("authNumber"),
                    "submittedOn": add_days(today, s["pa"]["day"])}
          for s in SEEDS if "pa" in s}
    state = {"today": today, "appts": appts, "pa": pa, "estimates": {},
             "settings": {"highCostThreshold": 300, "simulateOutage": False}, "checks": {}}
    run_clearance(state)
    return state


def in_window(state: dict, appt: dict, window: str) -> bool:
    d = days_between(state["today"], appt["date"])
    return {"today": d == 0, "tomorrow": d == 1, "this_week": 0 <= d <= 6,
            "next_week": 7 <= d <= 13}.get(window, 0 <= d <= HORIZON_DAYS)


def clear(state: dict, appt: dict) -> dict:
    """Apply the clearance rules to one appointment."""
    today = state["today"]
    r = {"visitId": appt["id"], "patient": appt["patient"], "date": appt["date"], "time": appt["time"],
         "planId": appt["planId"], "cpt": appt["cpt"], "service": SERVICES.get(appt["cpt"], appt["cpt"]),
         "status": "ready", "codes": [], "notes": [], "patientCost": None, "basis": "", "priorAuth": None}

    def flag(code: str, when: str = "") -> None:
        r["codes"].append({"code": code, "nextStep": RULES[code].replace("{date}", fmt(when))})

    if state["settings"]["simulateOutage"]:
        flag("COV0")
        r["status"] = "needs_person"
        return r
    plan = PLANS.get(appt["planId"])
    row = benefit_row(appt["planId"], appt["cpt"]) if plan else None
    if not plan or not row:
        flag("COV1")
        r["status"] = "needs_person"
        return r
    if appt["date"] < appt["coverageStart"] or appt["date"] > appt["coverageEnd"]:
        flag("COV2")
    elif not row["covered"]:
        flag("COV3")
    else:
        if row["priorAuthRequired"]:
            pa = state["pa"].get(appt["id"]) or {}
            status = pa.get("status", "not_started")
            t = row["priorAuthTurnaroundDays"]
            info = {"status": status, "turnaroundDays": t, "documents": row["priorAuthDocuments"],
                    "authNumber": pa.get("authNumber"), "submitBy": add_days(appt["date"], -t), "expectedDecision": None}
            if status == "submitted":
                info["expectedDecision"] = add_days(pa["submittedOn"], t)
                if info["expectedDecision"] > appt["date"]:
                    flag("PA2", appt["date"])
                else:
                    flag("PA3", info["expectedDecision"])
            elif status == "denied":
                flag("PA4")
            elif status != "approved":
                if info["submitBy"] < today:
                    flag("PA2", appt["date"])
                else:
                    flag("PA1", info["submitBy"])
            if status == "draft":
                r["notes"].append("Draft request ready to submit.")
            if status == "approved":
                r["notes"].append(f"Authorized: {info['authNumber']}.")
            r["priorAuth"] = info
        cost, basis = patient_cost(plan, row, appt["deductibleRemaining"])
        r["patientCost"], r["basis"] = cost, basis
        if cost > state["settings"]["highCostThreshold"]:
            if appt["id"] in state["estimates"]:
                r["notes"].append(f"Estimate of ${cost:,.2f} sent {fmt(state['estimates'][appt['id']])}.")
            else:
                flag("EST1")
    if r["codes"]:
        r["status"] = "waiting" if all(c["code"] == "PA3" for c in r["codes"]) else "needs_person"
    return r


def run_clearance(state: dict) -> None:
    state["checks"] = {a["id"]: clear(state, a) for a in state["appts"]}


def visits(state: dict, window: str = "all") -> list[dict]:
    """The checks for a window, in date and time order."""
    rows = [a for a in state["appts"] if in_window(state, a, window)]
    rows.sort(key=lambda a: a["date"] + a["time"])
    return [state["checks"][a["id"]] for a in rows]


def summary(state: dict, window: str = "all") -> dict:
    v = visits(state, window)
    count = lambda st: sum(1 for c in v if c["status"] == st)  # noqa: E731
    return {"window": WINDOWS.get(window, WINDOWS["all"]), "visits": len(v), "ready": count("ready"),
            "waiting": count("waiting"), "needsPerson": count("needs_person")}


def get_check(state: dict, visit_id: str) -> dict:
    """One visit's full check, with the deductible the clinic knows."""
    vid = str(visit_id or "").strip().upper()
    c = state["checks"].get(vid)
    if not c:
        raise KeyError(f'No visit "{visit_id}". Ids look like A-101.')
    appt = next(a for a in state["appts"] if a["id"] == vid)
    return {**copy.deepcopy(c), "deductibleRemaining": appt["deductibleRemaining"]}


# ---- Actions (shared by the buttons and the agents) ----
def draft_prior_auth(state: dict, visit_id: str) -> dict:
    vid = str(visit_id).strip().upper()
    c = state["checks"].get(vid)
    if not c or not c["priorAuth"]:
        raise ValueError(f"Visit {visit_id} needs no prior authorization.")
    if c["priorAuth"]["status"] not in ("not_started", "draft"):
        raise ValueError(f"Prior authorization for {vid} is already {c['priorAuth']['status']}.")
    state["pa"][vid] = {"status": "draft", "authNumber": None, "submittedOn": None}
    run_clearance(state)
    return {"visitId": vid, "status": "draft", "service": c["service"], "planId": c["planId"],
            "sendBy": fmt(c["priorAuth"]["submitBy"]), "documentsToAttach": c["priorAuth"]["documents"]}


def submit_prior_auth(state: dict, visit_id: str) -> dict:
    vid = str(visit_id).strip().upper()
    c = state["checks"].get(vid)
    if not c or not c["priorAuth"] or c["priorAuth"]["status"] != "draft":
        raise ValueError(f"Draft the prior authorization for {vid} first.")
    state["pa"][vid] = {"status": "submitted", "authNumber": None, "submittedOn": state["today"]}
    run_clearance(state)
    return state["checks"][vid]


def record_decision(state: dict, visit_id: str, approved: bool) -> dict:
    vid = str(visit_id).strip().upper()
    pa = state["pa"].get(vid)
    if not pa or pa["status"] != "submitted":
        raise ValueError(f"No submitted prior authorization for {vid}.")
    pa.update(status="approved" if approved else "denied",
              authNumber=f"AUTH-{vid[2:]}{len(state['pa']):02d}" if approved else None)
    run_clearance(state)
    return state["checks"][vid]


def send_estimate(state: dict, visit_id: str) -> dict:
    vid = str(visit_id).strip().upper()
    c = state["checks"].get(vid)
    if not c or c["patientCost"] is None:
        raise ValueError(f"No cost estimate for {visit_id}.")
    state["estimates"][vid] = state["today"]
    run_clearance(state)
    return state["checks"][vid]


# ---- ROI ----
def default_roi() -> dict:
    return {k: v for k, (_, v) in ROI_FIELDS.items()}


def auto_cleared_share(state: dict) -> float:
    s = summary(state, "all")
    return s["ready"] / s["visits"] if s["visits"] else 0.0


def roi(inputs: dict, share: float) -> dict:
    """Yearly savings of automated clearance, from the assumptions and the share of visits needing no person."""
    visits_per_year = inputs["visitsPerDay"] * inputs["workingDaysPerYear"]
    hours = visits_per_year * share * inputs["minutesPerManualCheck"] / 60
    staff = hours * inputs["staffCostPerHour"]
    denials = visits_per_year * inputs["denialRatePct"] / 100 * inputs["denialsPreventedPct"] / 100
    rework = denials * inputs["reworkCostPerDenial"]
    total = staff + rework
    cost = inputs["annualPlatformCost"]
    return {"visitsPerYear": round(visits_per_year), "autoClearedPct": round(share * 100),
            "staffHoursSaved": round(hours), "staffSavings": round(staff), "denialsAvoided": round(denials),
            "reworkSavings": round(rework), "totalSavings": round(total), "platformCost": cost,
            "roiMultiple": round(total / cost, 1) if cost > 0 else None,
            "paybackMonths": round(cost / total * 12, 1) if total > 0 else None}
