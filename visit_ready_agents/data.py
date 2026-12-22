"""Master data for the Visit Ready agents demo.

Seven small tables. They live as Delta tables in Databricks (created by the setup notebook) and the app
reads them through a SQL warehouse. If the tables can't be reached, the app uses the same rows built in
here, so the demo always works. All data is synthetic: no real patients, members or payers.

Dates are relative to "today" so the demo never goes stale: re-run the setup notebook to refresh the
Delta copy.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

TABLES = ["plans", "benefits", "members", "pa_documents", "prior_auths", "appointments"]

# plan_id, payer, plan_name, deductible, copay, coinsurance_pct, pa_turnaround_days
PLANS = [
    ("PPO_GOLD", "Cedar Health Plan", "Cedar PPO Gold", 500, 25, 20, 3),
    ("HMO_SILVER", "Maple Care", "Maple HMO Silver", 1500, 40, 30, 5),
    ("BASIC", "Birch Mutual", "Birch Basic", 1000, 30, 25, 4),
]

SERVICES = {"99213": "Office visit", "71046": "Chest X-ray", "73721": "Knee MRI", "97110": "Physical therapy"}

# plan_id, cpt, covered, pa_required, allowed_amount, copay_applies
BENEFITS = [
    ("PPO_GOLD", "99213", True, False, 110, True), ("PPO_GOLD", "71046", True, False, 90, False),
    ("PPO_GOLD", "73721", True, True, 950, False), ("PPO_GOLD", "97110", True, False, 60, False),
    ("HMO_SILVER", "99213", True, False, 95, True), ("HMO_SILVER", "71046", True, False, 80, False),
    ("HMO_SILVER", "73721", True, True, 820, False), ("HMO_SILVER", "97110", False, False, 0, False),
    ("BASIC", "99213", True, False, 100, True), ("BASIC", "71046", True, False, 85, False),
    ("BASIC", "73721", True, True, 900, False), ("BASIC", "97110", True, False, 65, False),
]

# cpt, document the plan needs for a prior authorization
PA_DOCUMENTS = [
    ("73721", "Clinical notes (last 60 days)"),
    ("73721", "6 weeks of conservative treatment documented"),
    ("73721", "Knee X-ray report"),
]


def _d(today: date, days: int) -> str:
    return (today + timedelta(days=days)).isoformat()


def seed(today: date | None = None) -> dict[str, list[dict]]:
    """The built-in master data, as lists of row dicts, with dates relative to `today`."""
    t = today or date.today()
    members = [  # member_id, plan_id, coverage_start, coverage_end, deductible_met
        ("M-001", "PPO_GOLD", _d(t, -200), _d(t, 165), 500),
        ("M-002", "HMO_SILVER", _d(t, -200), _d(t, 165), 200),
        ("M-003", "PPO_GOLD", _d(t, -200), _d(t, -1), 0),      # coverage ended yesterday
        ("M-004", "HMO_SILVER", _d(t, -200), _d(t, 165), 1500),
        ("M-005", "PPO_GOLD", _d(t, -30), _d(t, 335), 0),       # new member, deductible not met
        ("M-006", "BASIC", _d(t, -200), _d(t, 165), 1000),
        ("M-007", "BASIC", _d(t, -200), _d(t, 165), 300),
    ]
    prior_auths = [("PA-55012", "M-002", "73721", "approved", _d(t, 60))]
    all_docs = "|".join(d for c, d in PA_DOCUMENTS if c == "73721")
    appointments = [  # appt_id, patient_label, day offset, time, member_id, cpt, auth_number, docs_attached
        ("A-101", "Patient A", 0, "09:00", "M-001", "99213", "", ""),
        ("A-102", "Patient B", 1, "09:30", "M-002", "73721", "", "Clinical notes (last 60 days)"),
        ("A-103", "Patient C", 2, "10:00", "M-003", "99213", "", ""),
        ("A-104", "Patient D", 3, "10:30", "M-004", "97110", "", ""),
        ("A-105", "Patient E", 4, "11:00", "M-999", "99213", "", ""),
        ("A-106", "Patient B", 5, "14:00", "M-002", "73721", "PA-55012", ""),
        ("A-107", "Patient F", 6, "15:00", "M-004", "99213", "", ""),
        ("A-108", "Patient G", 8, "09:00", "M-001", "73721", "", all_docs),
        ("A-109", "Patient H", 9, "13:00", "M-005", "73721", "", all_docs),
        ("A-110", "Patient I", 10, "11:30", "M-006", "71046", "", ""),
        ("A-111", "Patient J", 12, "10:00", "M-007", "73721", "", "Knee X-ray report"),
        ("A-112", "Patient K", 13, "16:00", "M-001", "97110", "", ""),
    ]
    return {
        "plans": [dict(zip(["plan_id", "payer", "plan_name", "deductible", "copay", "coinsurance_pct",
                            "pa_turnaround_days"], r)) for r in PLANS],
        "benefits": [dict(zip(["plan_id", "cpt", "covered", "pa_required", "allowed_amount", "copay_applies"], r))
                     for r in BENEFITS],
        "members": [dict(zip(["member_id", "plan_id", "coverage_start", "coverage_end", "deductible_met"], r))
                    for r in members],
        "pa_documents": [dict(zip(["cpt", "document"], r)) for r in PA_DOCUMENTS],
        "prior_auths": [dict(zip(["auth_number", "member_id", "cpt", "status", "valid_to"], r)) for r in prior_auths],
        "appointments": [{"appt_id": a, "patient_label": p, "visit_date": _d(t, off), "visit_time": tm,
                          "member_id": m, "cpt": c, "service_name": SERVICES[c], "auth_number": au,
                          "docs_attached": docs} for a, p, off, tm, m, c, au, docs in appointments],
    }


# ---------------------------------------------------------------- loading


def _clean(rows: list[dict]) -> list[dict]:
    """Make rows from Delta look like the seed rows (dates as ISO text, no None for text columns)."""
    out = []
    for r in rows:
        r = dict(r)
        for k, v in r.items():
            if hasattr(v, "isoformat") and not isinstance(v, str):
                r[k] = v.isoformat()[:10]
            elif v is None and k in ("auth_number", "docs_attached"):
                r[k] = ""
        out.append(r)
    return out


def load_from_spark(spark, catalog: str, schema: str) -> dict[str, list[dict]]:
    """Read the master tables in a Databricks notebook."""
    return {t: _clean([r.asDict() for r in spark.table(f"{catalog}.{schema}.{t}").collect()]) for t in TABLES}


def load_from_warehouse(catalog: str, schema: str, warehouse_id: str) -> dict[str, list[dict]]:
    """Read the master tables from a Databricks App through a SQL warehouse, as the app's service principal."""
    from databricks import sql
    from databricks.sdk.core import Config

    cfg = Config()
    host = cfg.host.replace("https://", "").rstrip("/")
    data = {}
    with sql.connect(server_hostname=host, http_path=f"/sql/1.0/warehouses/{warehouse_id}",
                     credentials_provider=lambda: cfg.authenticate) as conn:
        with conn.cursor() as cur:
            for t in TABLES:
                cur.execute(f"SELECT * FROM {catalog}.{schema}.{t}")
                cols = [c[0] for c in cur.description]
                data[t] = _clean([dict(zip(cols, row)) for row in cur.fetchall()])
    return data


def load() -> tuple[dict[str, list[dict]], str]:
    """Master data plus a line saying where it came from. Falls back to the built-in rows on any problem."""
    catalog = os.environ.get("VR_CATALOG", "workspace")
    schema = os.environ.get("VR_SCHEMA", "visit_ready")
    warehouse = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
    if not warehouse:
        return seed(), "Built-in sample data (no SQL warehouse configured)"
    try:
        return load_from_warehouse(catalog, schema, warehouse), f"Delta tables in {catalog}.{schema}"
    except Exception as err:  # noqa: BLE001 - any failure falls back so the demo still runs
        return seed(), f"Built-in sample data (could not read {catalog}.{schema}: {type(err).__name__})"
