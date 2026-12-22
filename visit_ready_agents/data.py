"""Master data for the Visit Ready agents demo. All synthetic: no real patients, members, payers or doctors.

Seven Delta tables in Databricks (created by the setup notebook), read by the app through a SQL warehouse.
If they can't be reached, the app uses the same rows built in here, so the demo always runs.
Coverage dates are relative to "today" so the demo never goes stale.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

TABLES = ["plans", "members", "benefits", "doctors", "cpt_codes", "icd10_codes", "pa_documents"]


def _d(t: date, days: int) -> str:
    return (t + timedelta(days=days)).isoformat()


def seed(today: date | None = None) -> dict[str, list[dict]]:
    t = today or date.today()
    plans = [  # plan_id, payer, payer_id, plan_name, insurance_type (X12 EB04), deductible, copay, coinsurance_pct, pa_turnaround_days
        ("PPO_GOLD", "Cedar Health Plan", "CEDAR01", "Cedar PPO Gold", "PR", 500, 25, 20, 3),
        ("HMO_SILVER", "Maple Care", "MAPLE01", "Maple HMO Silver", "HM", 1500, 40, 30, 5),
        ("BASIC", "Birch Mutual", "BIRCH01", "Birch Basic", "C1", 1000, 30, 25, 4),
    ]
    members = [  # member_id, first_name, last_name, plan_id, coverage_start, coverage_end, deductible_met
        ("M-001", "ASHA", "RAO", "PPO_GOLD", _d(t, -200), _d(t, 165), 500),
        ("M-002", "DANIEL", "OKAFOR", "HMO_SILVER", _d(t, -200), _d(t, 165), 200),
        ("M-003", "LENA", "FISCHER", "PPO_GOLD", _d(t, -200), _d(t, -1), 0),
        ("M-004", "RAVI", "MENON", "HMO_SILVER", _d(t, -200), _d(t, 165), 1500),
        ("M-005", "MARIA", "SANTOS", "PPO_GOLD", _d(t, -30), _d(t, 335), 0),
        ("M-006", "TOM", "BECKER", "BASIC", _d(t, -200), _d(t, 165), 1000),
    ]
    cpt = [  # cpt, description, service_type (X12 EQ01), specialty, bookable, keywords for procedures done in the visit
        ("99213", "Office visit, established patient, low complexity", "98", "Family Medicine", True, ""),
        ("99214", "Office visit, established patient, moderate complexity", "98", "Orthopedics", True, ""),
        ("71046", "Chest X-ray, 2 views", "4", "Radiology", True, ""),
        ("73721", "MRI of knee (lower extremity joint) without contrast", "62", "Radiology", True, ""),
        ("97110", "Physical therapy, therapeutic exercises, each 15 minutes", "PT", "Physical Therapy", True, ""),
        ("20610", "Injection or aspiration, major joint (knee)", "98", "Orthopedics", False, "injection|aspiration"),
    ]
    allowed = {"99213": (110, 95, 100), "99214": (150, 140, 145), "71046": (90, 80, 85),
               "73721": (950, 820, 900), "97110": (60, 0, 65), "20610": (120, 110, 115)}
    benefits = []  # plan_id, cpt, covered, pa_required, allowed_amount, copay_applies
    for code, amounts in allowed.items():
        for plan, amount in zip(("PPO_GOLD", "HMO_SILVER", "BASIC"), amounts):
            covered = not (plan == "HMO_SILVER" and code == "97110")
            benefits.append((plan, code, covered, code == "73721", amount, code in ("99213", "99214")))
    doctors = [  # doctor_id, name, specialty, npi (synthetic), networks, days
        ("D-01", "Dr. Meera Iyer", "Family Medicine", "1000000011", "PPO_GOLD|HMO_SILVER|BASIC", "Mon|Tue|Wed|Thu|Fri"),
        ("D-02", "Dr. Samuel Ortiz", "Orthopedics", "1000000029", "PPO_GOLD|HMO_SILVER", "Mon|Wed|Fri"),
        ("D-03", "Dr. Lina Park", "Radiology", "1000000037", "PPO_GOLD|HMO_SILVER|BASIC", "Mon|Tue|Wed|Thu|Fri"),
        ("D-04", "Dr. Omar Haddad", "Physical Therapy", "1000000045", "PPO_GOLD|BASIC", "Tue|Thu"),
    ]
    icd = [  # code, description, keywords (| separated), replaces (symptom codes this diagnosis makes redundant)
        ("R05.9", "Cough, unspecified", "cough", ""),
        ("J20.9", "Acute bronchitis, unspecified", "bronchitis", "R05.9"),
        ("I10", "Essential (primary) hypertension", "hypertension|high blood pressure", ""),
        ("E11.9", "Type 2 diabetes mellitus without complications", "type 2 diabetes", ""),
        ("M25.561", "Pain in right knee", "right knee pain", ""),
        ("M17.11", "Unilateral primary osteoarthritis, right knee", "osteoarthritis of the right knee|right knee osteoarthritis", "M25.561"),
        ("M54.50", "Low back pain, unspecified", "low back pain", ""),
    ]
    pa_docs = [("73721", "Clinical notes (last 60 days)"), ("73721", "6 weeks of conservative treatment documented"),
               ("73721", "Knee X-ray report")]
    cols = {
        "plans": ["plan_id", "payer", "payer_id", "plan_name", "insurance_type", "deductible", "copay", "coinsurance_pct", "pa_turnaround_days"],
        "members": ["member_id", "first_name", "last_name", "plan_id", "coverage_start", "coverage_end", "deductible_met"],
        "benefits": ["plan_id", "cpt", "covered", "pa_required", "allowed_amount", "copay_applies"],
        "doctors": ["doctor_id", "name", "specialty", "npi", "networks", "days"],
        "cpt_codes": ["cpt", "description", "service_type", "specialty", "bookable", "keywords"],
        "icd10_codes": ["code", "description", "keywords", "replaces"],
        "pa_documents": ["cpt", "document"],
    }
    rows = {"plans": plans, "members": members, "benefits": benefits, "doctors": doctors, "cpt_codes": cpt,
            "icd10_codes": icd, "pa_documents": pa_docs}
    return {k: [dict(zip(cols[k], r)) for r in v] for k, v in rows.items()}


# Requests a patient might phone in, each with the note the doctor writes after the visit.
SCENARIOS = [
    {"name": "Cough, office visit (covered, no prior auth)", "member_id": "M-001", "payer_id": "CEDAR01", "first": "ASHA", "last": "RAO",
     "cpt": "99213", "note": "Established patient seen for cough for 10 days with low-grade fever. Lungs: scattered rhonchi, "
     "no wheeze. Assessment: acute bronchitis. Plan: supportive care and fluids, return if worse. Low complexity visit."},
    {"name": "Knee MRI (needs prior authorization)", "member_id": "M-002", "payer_id": "MAPLE01", "first": "DANIEL", "last": "OKAFOR",
     "cpt": "73721", "note": "MRI of the right knee without contrast performed. Indication: right knee pain for 4 months despite "
     "6 weeks of physical therapy. Impression: findings consistent with osteoarthritis of the right knee, medial compartment."},
    {"name": "Knee follow-up with injection (deductible not met)", "member_id": "M-005", "payer_id": "CEDAR01", "first": "MARIA", "last": "SANTOS",
     "cpt": "99214", "note": "Established patient for right knee osteoarthritis follow-up; pain worse on stairs. Moderate complexity "
     "decision making. Procedure: corticosteroid injection into the right knee under sterile technique. Hypertension, stable on "
     "current medication."},
    {"name": "Coverage ended", "member_id": "M-003", "payer_id": "CEDAR01", "first": "LENA", "last": "FISCHER", "cpt": "99213", "note": ""},
    {"name": "Member not found", "member_id": "M-999", "payer_id": "CEDAR01", "first": "SAM", "last": "PATEL", "cpt": "99213", "note": ""},
    {"name": "Physical therapy not covered by the plan", "member_id": "M-004", "payer_id": "MAPLE01", "first": "RAVI", "last": "MENON", "cpt": "97110", "note": ""},
]


# ---------------------------------------------------------------- loading


def _clean(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        r = {k: (v.isoformat()[:10] if hasattr(v, "isoformat") and not isinstance(v, str) else v) for k, v in r.items()}
        out.append({k: ("" if v is None else v) for k, v in r.items()})
    return out


def load_from_spark(spark, catalog: str, schema: str) -> dict[str, list[dict]]:
    return {t: _clean([r.asDict() for r in spark.table(f"{catalog}.{schema}.{t}").collect()]) for t in TABLES}


def load_from_warehouse(catalog: str, schema: str, warehouse_id: str) -> dict[str, list[dict]]:
    from databricks import sql
    from databricks.sdk.core import Config

    cfg = Config()
    host = cfg.host.replace("https://", "").rstrip("/")
    out = {}
    with sql.connect(server_hostname=host, http_path=f"/sql/1.0/warehouses/{warehouse_id}",
                     credentials_provider=lambda: cfg.authenticate) as conn:
        with conn.cursor() as cur:
            for t in TABLES:
                cur.execute(f"SELECT * FROM {catalog}.{schema}.{t}")
                names = [c[0] for c in cur.description]
                out[t] = _clean([dict(zip(names, row)) for row in cur.fetchall()])
    return out


def load() -> tuple[dict[str, list[dict]], str]:
    catalog = os.environ.get("VR_CATALOG", "workspace")
    schema = os.environ.get("VR_SCHEMA", "visit_ready")
    warehouse = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
    if not warehouse:
        return seed(), "Built-in sample data (no SQL warehouse configured)"
    try:
        return load_from_warehouse(catalog, schema, warehouse), f"Delta tables in {catalog}.{schema}"
    except Exception as err:  # noqa: BLE001 - any failure falls back so the demo still runs
        return seed(), f"Built-in sample data (could not read {catalog}.{schema}: {type(err).__name__})"
