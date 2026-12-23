"""Write-back to Delta: every appointment, insurance check, work-queue item, prior auth, claim, X12 file and agent
action the app produces is saved in Unity Catalog, and read back when the app opens.

Tables (catalog.schema from VR_CATALOG / VR_SCHEMA, default workspace.visit_ready):
  appointments, eligibility_checks, work_queue_items, prior_auth_requests, claims, x12_files, agent_actions

Writes go through the app's SQL warehouse on a background thread, in batches, so buttons stay fast.
Without a warehouse (local runs, tests) NullStore keeps everything in the browser session only.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import uuid
from datetime import datetime, timezone

# table -> (key column, [(column, SQL type)])
SCHEMA: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "appointments": ("appt_id", [
        ("appt_id", "STRING"), ("patient_id", "STRING"), ("first_name", "STRING"), ("last_name", "STRING"), ("dob", "STRING"),
        ("member_id", "STRING"), ("payer_id", "STRING"), ("cpt", "STRING"), ("service", "STRING"), ("doctor_id", "STRING"),
        ("doctor", "STRING"), ("npi", "STRING"), ("specialty", "STRING"), ("visit_date", "DATE"), ("visit_time", "STRING"),
        ("status", "STRING"), ("insurance_status", "STRING"), ("bucket", "STRING"), ("checked_via", "STRING"), ("trace", "STRING"),
        ("eligibility_json", "STRING"), ("updated_at", "TIMESTAMP")]),
    "eligibility_checks": ("check_id", [
        ("check_id", "STRING"), ("appt_id", "STRING"), ("file_ref", "STRING"), ("via", "STRING"), ("payer_id", "STRING"),
        ("result", "STRING"), ("bucket", "STRING"), ("reject_code", "STRING"), ("copay", "DOUBLE"), ("deductible_remaining", "DOUBLE"),
        ("coinsurance_pct", "DOUBLE"), ("auth_required", "BOOLEAN"), ("checked_at", "TIMESTAMP")]),
    "work_queue_items": ("item_id", [
        ("item_id", "STRING"), ("appt_id", "STRING"), ("patient", "STRING"), ("reason", "STRING"), ("route", "STRING"),
        ("finding", "STRING"), ("action", "STRING"), ("status", "STRING"), ("outcome", "STRING"), ("item_json", "STRING"),
        ("updated_at", "TIMESTAMP")]),
    "prior_auth_requests": ("request_id", [
        ("request_id", "STRING"), ("appt_id", "STRING"), ("patient", "STRING"), ("cpt", "STRING"), ("service", "STRING"),
        ("payer", "STRING"), ("visit_date", "DATE"), ("decision_by", "DATE"), ("status", "STRING"), ("auth_number", "STRING"),
        ("request_json", "STRING"), ("updated_at", "TIMESTAMP")]),
    "claims": ("claim_id", [
        ("claim_id", "STRING"), ("appt_id", "STRING"), ("member_id", "STRING"), ("payer", "STRING"), ("service_date", "DATE"),
        ("icd10_codes", "STRING"), ("cpt_codes", "STRING"), ("total_charge", "DOUBLE"), ("patient_total", "DOUBLE"),
        ("coding_source", "STRING"), ("status", "STRING"), ("auth_number", "STRING"), ("claim_json", "STRING"), ("updated_at", "TIMESTAMP")]),
    "x12_files": ("file_ref", [
        ("file_ref", "STRING"), ("file_type", "STRING"), ("via", "STRING"), ("payer", "STRING"), ("patients", "INT"),
        ("content", "STRING"), ("created_at", "TIMESTAMP")]),
    "agent_actions": ("action_id", [
        ("action_id", "STRING"), ("action_at", "TIMESTAMP"), ("actor", "STRING"), ("action", "STRING"), ("appt_id", "STRING"),
        ("detail", "STRING")]),
}
APP_TABLES = list(SCHEMA)
RESETTABLE = [t for t in APP_TABLES if t != "agent_actions"]  # the audit log is never deleted


def ddl(catalog: str, schema: str) -> list[str]:
    """CREATE TABLE statements, used by the setup notebook."""
    return [f"CREATE TABLE IF NOT EXISTS {catalog}.{schema}.{t} ({', '.join(f'{c} {ty}' for c, ty in cols)})"
            for t, (_, cols) in SCHEMA.items()]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _j(v) -> str:
    return json.dumps(v, default=str)


# ---------------------------------------------------------------- app objects -> rows
def appointment_row(a: dict) -> dict:
    return {"appt_id": a["appt_id"], "patient_id": a["patient_id"], "first_name": a["first"], "last_name": a["last"], "dob": a["dob"],
            "member_id": a["member_id"], "payer_id": a["payer_id"], "cpt": a["cpt"], "service": a["service"], "doctor_id": a["doctor_id"],
            "doctor": a["doctor"], "npi": a["npi"], "specialty": a["specialty"], "visit_date": a["date"], "visit_time": a["time"],
            "status": a["status"], "insurance_status": a["elig_status"], "bucket": a["bucket"], "checked_via": a["checked_via"],
            "trace": a["trace"], "eligibility_json": _j(a["elig"]) if a["elig"] else None, "updated_at": _now()}


def appointment_from_row(r: dict) -> dict:
    elig = json.loads(r["eligibility_json"]) if r.get("eligibility_json") else None
    return {"appt_id": r["appt_id"], "patient_id": r["patient_id"], "first": r["first_name"], "last": r["last_name"], "dob": r["dob"],
            "member_id": r["member_id"], "payer_id": r["payer_id"], "cpt": r["cpt"], "service": r["service"], "doctor_id": r["doctor_id"],
            "doctor": r["doctor"], "npi": r["npi"], "specialty": r["specialty"], "date": str(r["visit_date"])[:10], "time": r["visit_time"],
            "status": r["status"], "elig": elig, "elig_status": r["insurance_status"] or "Not checked", "bucket": r["bucket"] or "",
            "trace": r["trace"] or "", "checked_via": r["checked_via"] or "", "encounter": False}


def check_row(a: dict, file_ref: str) -> dict:
    e = a["elig"] or {}
    return {"check_id": f"{file_ref}-{a['appt_id']}", "appt_id": a["appt_id"], "file_ref": file_ref, "via": a["checked_via"],
            "payer_id": a["payer_id"], "result": a["elig_status"], "bucket": a["bucket"], "reject_code": e.get("reject_code") or None,
            "copay": e.get("copay"), "deductible_remaining": e.get("deductible_remaining"), "coinsurance_pct": e.get("coinsurance_pct"),
            "auth_required": bool(e.get("auth_required")), "checked_at": _now()}


def item_row(i: dict) -> dict:
    return {"item_id": i["id"], "appt_id": i["appt_id"], "patient": i["patient"], "reason": i["reason"], "route": i["route"],
            "finding": i["finding"], "action": i["action"], "status": i["status"], "outcome": i["outcome"], "item_json": _j(i),
            "updated_at": _now()}


def auth_row(x: dict) -> dict:
    return {"request_id": x["id"], "appt_id": x["appt_id"], "patient": x["patient"], "cpt": x["cpt"], "service": x["service"],
            "payer": x["payer"], "visit_date": x["visit_date"], "decision_by": x["decision_by"], "status": x["status"],
            "auth_number": x["auth_number"], "request_json": _j(x), "updated_at": _now()}


def claim_row(c: dict) -> dict:
    return {"claim_id": c["claim_id"], "appt_id": c["appt_id"], "member_id": c["member_id"], "payer": c["payer"],
            "service_date": c["service_date"], "icd10_codes": ",".join(d["code"] for d in c["diagnoses"]),
            "cpt_codes": ",".join(x["cpt"] for x in c["lines"]), "total_charge": c["total_charge"], "patient_total": c["patient_total"],
            "coding_source": c.get("coding", {}).get("source", ""), "status": c["status"], "auth_number": c.get("auth_number", ""),
            "claim_json": _j(c), "updated_at": _now()}


def x12_rows(b: dict) -> list[dict]:
    return [{"file_ref": f"{b['ref']}-{kind}", "file_type": kind, "via": b["via"], "payer": b["payer"], "patients": b["sent"],
             "content": b[f"x{kind}"], "created_at": _now()} for kind in ("270", "271")]


def action_row(actor: str, action: str, appt_id: str = "", detail: str = "") -> dict:
    return {"action_id": uuid.uuid4().hex, "action_at": _now(), "actor": actor, "action": action, "appt_id": appt_id, "detail": detail}


# ---------------------------------------------------------------- SQL
def upsert_sql(fq_table: str, table: str, n_rows: int) -> str:
    """One MERGE for n rows. Values are bound as :r{i}_{column} parameters and cast to the column type."""
    key, cols = SCHEMA[table]
    names = [c for c, _ in cols]
    rows = ", ".join("(" + ", ".join(f"CAST(:r{i}_{c} AS {ty})" for c, ty in cols) + ")" for i in range(n_rows))
    return (f"MERGE INTO {fq_table} AS t USING (SELECT * FROM VALUES {rows} AS s({', '.join(names)})) AS s "
            f"ON t.{key} = s.{key} WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *")


def upsert_params(table: str, rows: list[dict]) -> dict:
    _, cols = SCHEMA[table]
    out = {}
    for i, r in enumerate(rows):
        for c, _ in cols:
            v = r.get(c)
            out[f"r{i}_{c}"] = None if v is None or v == "" and c.endswith(("_date", "_at", "decision_by")) else str(v)
    return out


class NullStore:
    """No warehouse: nothing is saved outside the browser session."""
    enabled = False
    status = "Off: no SQL warehouse attached, so work is kept for this browser session only."
    last_error = ""

    def load_all(self) -> dict | None:
        return None

    def save(self, table: str, rows: list[dict]) -> None:
        pass

    def log(self, actor: str, action: str, appt_id: str = "", detail: str = "") -> None:
        pass

    def reset(self) -> None:
        pass

    def flush(self, timeout: float = 30) -> None:
        pass


class WarehouseStore(NullStore):
    """Reads and writes the app tables through a Databricks SQL warehouse."""
    enabled = True
    MAX_PARAMS = 250  # stay well under per-statement parameter limits

    def __init__(self, catalog: str, schema: str, warehouse_id: str, connect=None):
        self.catalog, self.schema, self.warehouse_id = catalog, schema, warehouse_id
        self._connect_fn = connect or self._default_connect
        self._q: queue.Queue = queue.Queue()
        self._conn = None
        self.last_error = ""
        self.status = f"On: saving to {catalog}.{schema}"
        threading.Thread(target=self._worker, daemon=True).start()

    def fq(self, table: str) -> str:
        return f"{self.catalog}.{self.schema}.{table}"

    def _default_connect(self):
        from databricks import sql
        from databricks.sdk.core import Config

        cfg = Config()
        host = cfg.host.replace("https://", "").rstrip("/")
        return sql.connect(server_hostname=host, http_path=f"/sql/1.0/warehouses/{self.warehouse_id}",
                           credentials_provider=lambda: cfg.authenticate)

    def _execute(self, statement: str, params: dict | None = None, fetch: bool = False):
        for attempt in (1, 2):  # reconnect once if the connection dropped
            try:
                if self._conn is None:
                    self._conn = self._connect_fn()
                with self._conn.cursor() as cur:
                    cur.execute(statement, params or {})
                    if fetch:
                        names = [c[0] for c in cur.description]
                        return [dict(zip(names, row)) for row in cur.fetchall()]
                return None
            except Exception:
                self._conn = None
                if attempt == 2:
                    raise

    def _worker(self) -> None:
        while True:
            job = self._q.get()
            try:
                if job is not None:
                    job()
            except Exception as err:  # noqa: BLE001 - shown in the app, never crashes it
                self.last_error = f"{type(err).__name__}: {str(err)[:300]}"
                self.status = f"Error saving to {self.catalog}.{self.schema}: {self.last_error}"
            finally:
                self._q.task_done()

    def load_all(self) -> dict | None:
        """Every app table as a list of rows, or None if the tables cannot be read."""
        try:
            return {t: self._execute(f"SELECT * FROM {self.fq(t)}", fetch=True) for t in APP_TABLES}
        except Exception as err:  # noqa: BLE001
            self.last_error = f"{type(err).__name__}: {str(err)[:300]}"
            self.status = (f"Off: could not read the app tables in {self.catalog}.{self.schema} ({self.last_error}). "
                           "Run setup_master_data to create them.")
            self.enabled = False
            return None

    def save(self, table: str, rows: list[dict]) -> None:
        if not self.enabled or not rows:
            return
        rows = list(rows)

        per = max(1, self.MAX_PARAMS // len(SCHEMA[table][1]))

        def job():
            for i in range(0, len(rows), per):
                part = rows[i:i + per]
                self._execute(upsert_sql(self.fq(table), table, len(part)), upsert_params(table, part))
        self._q.put(job)

    def log(self, actor: str, action: str, appt_id: str = "", detail: str = "") -> None:
        self.save("agent_actions", [action_row(actor, action, appt_id, detail)])

    def reset(self) -> None:
        if not self.enabled:
            return
        for t in RESETTABLE:
            self._q.put(lambda t=t: self._execute(f"DELETE FROM {self.fq(t)}"))
        self.log("Staff", "Demo reset", detail="Cleared app tables except agent_actions")
        self.flush()

    def flush(self, timeout: float = 30) -> None:
        done = threading.Event()
        self._q.put(done.set)
        done.wait(timeout)


def from_env() -> NullStore:
    warehouse = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
    if not warehouse:
        return NullStore()
    return WarehouseStore(os.environ.get("VR_CATALOG", "workspace"), os.environ.get("VR_SCHEMA", "visit_ready"), warehouse)
