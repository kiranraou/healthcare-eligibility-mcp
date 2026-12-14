"""Payer checks on what the doctor ordered during the visit.

Every order captured from the conversation is checked against the patient's live
eligibility (the same 270/271 workflow as the rest of the project) and a demo
prior-authorization list, so the care team knows before the patient leaves.
"""

from datetime import date

from src import service

# Demo list of services that commonly need prior authorization (real lists are per payer and plan).
PRIOR_AUTH_CPT = {
    "70551": "MRI brain", "70553": "MRI brain with and without contrast",
    "72148": "MRI lumbar spine", "72141": "MRI cervical spine",
    "73721": "MRI joint of lower extremity", "73221": "MRI joint of upper extremity",
    "74177": "CT abdomen and pelvis with contrast",
    "93306": "Echocardiogram, complete", "93350": "Stress echocardiogram",
    "78452": "Nuclear stress test (SPECT)",
}

BLOCKING = {"REJECTED", "INELIGIBLE", "PAYER_UNAVAILABLE"}


def review_orders(patient_id: str, visit_date: str, orders: list[dict]) -> dict:
    """Return the eligibility status and one payer decision per order."""
    result = service.check_eligibility(patient_id, date.fromisoformat(visit_date), save=False)
    status = result["status"]
    category = result["denial_analysis"]["category"]
    referral = any(f["rule"] == "REFERRAL_REQUIRED" for f in result["findings"])

    reviewed = []
    for order in orders:
        cpt = order.get("cpt", "").strip()
        pa_required = cpt in PRIOR_AUTH_CPT
        reasons = []
        if pa_required:
            reasons.append(f"{PRIOR_AUTH_CPT[cpt]} requires prior authorization")
        if referral:
            reasons.append("HMO plan: referral required for specialist services")
        if status in BLOCKING:
            action = f"Resolve eligibility first ({status}, {category}) before scheduling"
        elif pa_required:
            action = "Submit prior authorization with the visit note attached"
        elif referral:
            action = "Obtain PCP referral before scheduling"
        else:
            action = "No payer action needed; schedule"
        reviewed.append({
            "cpt": cpt, "description": order.get("description", ""),
            "pa_required": pa_required, "referral_required": referral,
            "pa_reason": "; ".join(reasons) or None, "next_action": action,
        })
    return {"eligibility_status": status, "denial_category": category, "orders": reviewed}
