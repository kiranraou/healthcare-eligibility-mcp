"""Master data for CareFlow AI. All synthetic: no real patients, members, payers or doctors.

Eight Delta tables in Databricks (created by the setup notebook), read by the app through a SQL warehouse.
If they can't be reached, the app builds the same rows in memory, so the demo always runs.

Two views of a person, as in real life:
  members   the health plan's roster (what the payer checks a 270 against), incl. the plan-assigned PCP for HMO members
  patients  the clinic's registration record (name, birth date, member ID from the insurance card, PCP the patient named)
Appointments are typed by the help desk, so they can carry typos that the payer rejects.
Dates are relative to today so the demo never goes stale.
"""

from __future__ import annotations

import os
import random
from datetime import date, timedelta

TABLES = ["plans", "members", "patients", "benefits", "doctors", "cpt_codes", "icd10_codes", "pa_documents"]

FIRST = ["Aarav", "Olivia", "Noah", "Emma", "Liam", "Ava", "Mateo", "Sofia", "Ethan", "Mia", "Lucas", "Isabella", "Arjun",
         "Chloe", "Omar", "Grace", "Hiro", "Zara", "Diego", "Nina", "Kwame", "Leah", "Ivan", "Ananya", "Samuel", "Fatima"]
LAST = ["Patel", "Johnson", "Kim", "Garcia", "Nguyen", "Brown", "Haddad", "Silva", "Kowalski", "Mensah", "Lopez", "Ito",
        "Reddy", "Martin", "Novak", "Ahmed", "Clarke", "Moreau", "Singh", "Walker", "Costa", "Ibrahim", "Larsen", "Das"]

# What the doctor's note or the ambient-listening transcript might say for each service (synthetic).
VISIT_NOTES = {
    "99213": "Established patient seen for cough for 10 days with low-grade fever. Lungs: scattered rhonchi, no wheeze. "
             "Assessment: acute bronchitis. Plan: supportive care and fluids, return if worse. Low complexity visit.",
    "99214": "Established patient for right knee osteoarthritis follow-up; pain worse on stairs. Moderate complexity decision "
             "making. Procedure: corticosteroid injection into the right knee under sterile technique. Hypertension, stable on "
             "current medication.",
    "71046": "Chest X-ray, 2 views. Indication: cough for 3 weeks. Impression: no acute cardiopulmonary disease.",
    "73721": "MRI of the right knee without contrast performed. Indication: right knee pain for 4 months despite 6 weeks of "
             "physical therapy. Impression: findings consistent with osteoarthritis of the right knee, medial compartment.",
    "97110": "Physical therapy session: therapeutic exercises for low back pain, core strengthening and stretching. Tolerated well.",
}


def _d(t: date, days: int) -> str:
    return (t + timedelta(days=days)).isoformat()


def seed(today: date | None = None, extra_people: int = 40, rng_seed: int = 7) -> dict[str, list[dict]]:
    t = today or date.today()
    rng = random.Random(rng_seed)
    plans = [  # plan_id, payer, payer_id, plan_name, insurance_type (X12 EB04), deductible, copay, coinsurance_pct, pa_turnaround_days
        ("PPO_GOLD", "Cedar Health Plan", "CEDAR01", "Cedar PPO Gold", "PR", 500, 25, 20, 3),
        ("HMO_SILVER", "Maple Care", "MAPLE01", "Maple HMO Silver", "HM", 1500, 40, 30, 5),
        ("BASIC", "Birch Mutual", "BIRCH01", "Birch Basic", "C1", 1000, 30, 25, 4),
    ]
    payer_of = {p[0]: p[2] for p in plans}
    # Named demo people: patient_id, first, last, dob, member_id, plan_id, coverage (start, end offsets), deductible_met, on payer roster
    named = [
        ("P-001", "ASHA", "RAO", "1984-03-12", "M-001", "PPO_GOLD", (-200, 165), 500, True),
        ("P-002", "DANIEL", "OKAFOR", "1971-07-30", "M-002", "HMO_SILVER", (-200, 165), 200, True),
        ("P-003", "LENA", "FISCHER", "1990-11-02", "M-003", "PPO_GOLD", (-200, -1), 0, True),
        ("P-004", "RAVI", "MENON", "1966-01-19", "M-004", "HMO_SILVER", (-200, 165), 1500, True),
        ("P-005", "MARIA", "SANTOS", "1979-05-25", "M-005", "PPO_GOLD", (-30, 335), 0, True),
        ("P-006", "TOM", "BECKER", "1958-09-08", "M-006", "BASIC", (-200, 165), 1000, True),
        ("P-007", "PRIYA", "NAIR", "1988-02-14", "M-007", "PPO_GOLD", (-200, 165), 300, True),
        ("P-008", "JAMES", "CARTER", "1975-12-03", "M-008", "BASIC", (-200, 165), 400, True),
        ("P-009", "KENJI", "SATO", "1993-06-21", "M-009", "HMO_SILVER", (-200, 165), 1500, True),
        ("P-010", "ELENA", "ROSSI", "1982-08-17", "M-310", "PPO_GOLD", (-200, 165), 0, False),  # changed plans: payer has no record
        ("P-011", "SOFIA", "KHAN", "1986-04-09", "M-011", "HMO_SILVER", (-200, 165), 600, True),  # registration still has her old PCP
    ]
    # PCP the patient gave at registration, and the PCP the HMO assigned (PPO and BASIC plans assign none)
    reg_pcp = {"P-005": "D-05", "P-006": "D-05", "P-008": "D-05", "P-011": "D-05"}
    doc_npi = {"D-01": "1000000011", "D-05": "1000000052"}
    members, patients = [], []
    for pid, first, last, dob, mid, plan, (a, b), met, on_roster in named:
        patients.append({"patient_id": pid, "first_name": first, "last_name": last, "dob": dob, "member_id": mid,
                         "payer_id": payer_of[plan], "phone": f"555-01{pid[-2:]}", "pcp_doctor_id": reg_pcp.get(pid, "D-01")})
        if on_roster:
            members.append({"member_id": mid, "first_name": first, "last_name": last, "dob": dob, "plan_id": plan,
                            "coverage_start": _d(t, a), "coverage_end": _d(t, b), "deductible_met": met,
                            "pcp_npi": doc_npi["D-01"] if plan == "HMO_SILVER" else ""})
    for i in range(extra_people):
        pid, mid = f"P-{100 + i:03d}", f"M-{100 + i:03d}"
        first, last = rng.choice(FIRST).upper(), rng.choice(LAST).upper()
        dob = date(rng.randint(1950, 2005), rng.randint(1, 12), rng.randint(1, 28)).isoformat()
        plan = rng.choice(["PPO_GOLD", "PPO_GOLD", "HMO_SILVER", "BASIC"])
        ended = rng.random() < 0.06
        deductible = {"PPO_GOLD": 500, "HMO_SILVER": 1500, "BASIC": 1000}[plan]
        pcp = "D-01" if plan == "HMO_SILVER" or i % 3 else "D-05"
        patients.append({"patient_id": pid, "first_name": first, "last_name": last, "dob": dob, "member_id": mid,
                         "payer_id": payer_of[plan], "phone": f"555-02{i:02d}", "pcp_doctor_id": pcp})
        members.append({"member_id": mid, "first_name": first, "last_name": last, "dob": dob, "plan_id": plan,
                        "coverage_start": _d(t, -300), "coverage_end": _d(t, -rng.randint(1, 20) if ended else 200),
                        "deductible_met": rng.choice([0, deductible // 2, deductible]),
                        "pcp_npi": doc_npi[pcp] if plan == "HMO_SILVER" else ""})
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
    benefits = []
    for code, amounts in allowed.items():
        for plan, amount in zip(("PPO_GOLD", "HMO_SILVER", "BASIC"), amounts):
            benefits.append((plan, code, not (plan == "HMO_SILVER" and code == "97110"), code == "73721", amount,
                             code in ("99213", "99214")))
    doctors = [  # doctor_id, name, specialty, npi (synthetic), networks (the payers' network directories), days
        ("D-01", "Dr. Meera Iyer", "Family Medicine", "1000000011", "PPO_GOLD|HMO_SILVER|BASIC", "Mon|Tue|Wed|Thu|Fri"),
        ("D-05", "Dr. Paul Mendes", "Family Medicine", "1000000052", "PPO_GOLD|BASIC", "Mon|Tue|Wed|Thu|Fri"),
        ("D-02", "Dr. Samuel Ortiz", "Orthopedics", "1000000029", "PPO_GOLD|HMO_SILVER", "Mon|Wed|Fri"),
        ("D-03", "Dr. Lina Park", "Radiology", "1000000037", "PPO_GOLD|HMO_SILVER|BASIC", "Mon|Tue|Wed|Thu|Fri"),
        ("D-04", "Dr. Omar Haddad", "Physical Therapy", "1000000045", "PPO_GOLD|HMO_SILVER|BASIC", "Tue|Thu"),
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
        "benefits": ["plan_id", "cpt", "covered", "pa_required", "allowed_amount", "copay_applies"],
        "doctors": ["doctor_id", "name", "specialty", "npi", "networks", "days"],
        "cpt_codes": ["cpt", "description", "service_type", "specialty", "bookable", "keywords"],
        "icd10_codes": ["code", "description", "keywords", "replaces"],
        "pa_documents": ["cpt", "document"],
    }
    rows = {"plans": plans, "benefits": benefits, "doctors": doctors, "cpt_codes": cpt, "icd10_codes": icd, "pa_documents": pa_docs}
    out = {k: [dict(zip(cols[k], r)) for r in v] for k, v in rows.items()}
    out["members"], out["patients"] = members, patients
    return out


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
