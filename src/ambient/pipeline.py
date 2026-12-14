"""Ambient listening Bronze -> Silver -> Gold pipeline (SQLite locally, Delta tables on Databricks).

Bronze: raw diarized visit transcripts, append-only, one row per encounter.
Silver: the AI-drafted note per encounter, its safety flags, and its orders
        checked against eligibility and prior authorization.
Gold:   note quality by specialty, flag summary, and the payer worklist
        (orders that need prior auth, a referral, or an eligibility fix).

Run with: python -m src.ambient.pipeline [--backend sqlite|databricks]
"""

import argparse
import json
from collections.abc import Callable
from datetime import datetime, timezone

import anthropic

from src import audit
from src.ambient import encounters, notes, prior_auth, safety
from src.config import Settings, get_settings
from src.pipeline.sinks import Sink, get_sink
from src.seed import ensure_seeded

BRONZE = "bronze_ambient_transcripts"
SILVER_NOTES = "silver_ambient_notes"
SILVER_FLAGS = "silver_ambient_flags"
SILVER_ORDERS = "silver_ambient_orders"
GOLD_TABLES = ("gold_ambient_quality", "gold_ambient_flag_summary", "gold_ambient_payer_worklist")

COLUMNS = {
    BRONZE: {
        "encounter_id": "STR", "patient_id": "STR", "specialty": "STR", "visit_date": "STR",
        "scenario": "STR", "transcript": "STR", "ingested_at": "STR",
    },
    SILVER_NOTES: {
        "encounter_id": "STR", "patient_id": "STR", "specialty": "STR", "visit_date": "STR",
        "spoken_languages": "STR", "note_json": "STR", "statements": "INT", "diagnoses": "INT",
        "orders": "INT", "medications": "INT", "grounded_pct": "DBL", "high_flags": "INT",
        "warning_flags": "INT", "eligibility_status": "STR", "denial_category": "STR", "model": "STR",
        "generated_at": "STR",
    },
    SILVER_FLAGS: {"encounter_id": "STR", "flag_type": "STR", "severity": "STR", "detail": "STR"},
    SILVER_ORDERS: {
        "encounter_id": "STR", "patient_id": "STR", "cpt": "STR", "description": "STR",
        "pa_required": "BOOL", "referral_required": "BOOL", "pa_reason": "STR", "next_action": "STR",
        "eligibility_status": "STR",
    },
}

NoteGenerator = Callable[[dict], dict]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _create(sink: Sink, name: str) -> str:
    table = sink.table(name)
    cols = ",\n    ".join(f"{c} {{{t}}}" for c, t in COLUMNS[name].items())
    sink.execute(f"CREATE TABLE IF NOT EXISTS {table} (\n    {cols}\n)")
    return table


def _insert(sink: Sink, name: str, rows: list[dict]) -> None:
    cols = list(COLUMNS[name])
    sink.executemany(
        f"INSERT INTO {sink.table(name)} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})", rows
    )


def _ids(sink: Sink, table: str) -> set[str]:
    return {r["encounter_id"] for r in sink.query(f"SELECT encounter_id FROM {table}")}


def load_bronze(sink: Sink) -> int:
    """Append transcripts not yet in Bronze."""
    table = _create(sink, BRONZE)
    seen = _ids(sink, table)
    ingested_at = _now()
    rows = []
    for summary in encounters.list_encounters():
        if summary["encounter_id"] in seen:
            continue
        enc = encounters.get_encounter(summary["encounter_id"])
        rows.append({**summary, "transcript": json.dumps(enc["turns"], ensure_ascii=False),
                     "ingested_at": ingested_at})
    _insert(sink, BRONZE, rows)
    return len(rows)


def process_encounter(encounter: dict, generate: NoteGenerator) -> dict:
    """Draft the note, run the safety checks and the payer checks for one encounter."""
    note = generate(encounter)
    checks = safety.check_note(encounter, note)
    payer = prior_auth.review_orders(encounter["patient_id"], encounter["visit_date"], note.get("orders", []))
    return {"note": note, "checks": checks, "payer": payer}


def bronze_to_silver(sink: Sink, generate: NoteGenerator) -> dict:
    """Draft notes for Bronze transcripts that have no Silver note yet."""
    bronze = sink.table(BRONZE)
    for name in (SILVER_NOTES, SILVER_FLAGS, SILVER_ORDERS):
        _create(sink, name)
    done = _ids(sink, sink.table(SILVER_NOTES))
    pending = [r for r in sink.query(f"SELECT * FROM {bronze} ORDER BY encounter_id") if r["encounter_id"] not in done]

    added, failed = [], {}
    for row in pending:
        enc = {**row, "turns": json.loads(row["transcript"])}
        try:
            result = process_encounter(enc, generate)
        except Exception as exc:  # one bad note must not stop the batch
            failed[row["encounter_id"]] = str(exc)
            continue
        note, checks, payer = result["note"], result["checks"], result["payer"]
        flags = checks["flags"]
        eid = row["encounter_id"]
        _insert(sink, SILVER_FLAGS, [{"encounter_id": eid, **f} for f in flags])
        _insert(sink, SILVER_ORDERS, [
            {"encounter_id": eid, "patient_id": row["patient_id"],
             "eligibility_status": payer["eligibility_status"], **o} for o in payer["orders"]
        ])
        # The note row goes last: it marks the encounter as done for the next incremental run.
        _insert(sink, SILVER_NOTES, [{
            "encounter_id": eid, "patient_id": row["patient_id"], "specialty": row["specialty"],
            "visit_date": row["visit_date"], "spoken_languages": ", ".join(note.get("spoken_languages", [])),
            "note_json": json.dumps(note, ensure_ascii=False),
            "statements": len(note.get("statements", [])), "diagnoses": len(note.get("diagnoses", [])),
            "orders": len(note.get("orders", [])), "medications": len(note.get("medications", [])),
            "grounded_pct": checks["grounded_pct"],
            "high_flags": sum(f["severity"] == safety.HIGH for f in flags),
            "warning_flags": sum(f["severity"] == safety.WARNING for f in flags),
            "eligibility_status": payer["eligibility_status"], "denial_category": payer["denial_category"],
            "model": note.get("model"), "generated_at": _now(),
        }])
        added.append(eid)
    return {"notes_added": added, "failed": failed}


def _gold_sql(sink: Sink) -> dict[str, str]:
    notes_t, flags_t, orders_t = (sink.table(t) for t in (SILVER_NOTES, SILVER_FLAGS, SILVER_ORDERS))
    return {
        "gold_ambient_quality": f"""
            SELECT specialty,
                   COUNT(*) AS encounters,
                   ROUND(AVG(grounded_pct), 1) AS avg_grounded_pct,
                   SUM(high_flags) AS high_flags,
                   SUM(warning_flags) AS warning_flags,
                   SUM(CASE WHEN high_flags > 0 THEN 1 ELSE 0 END) AS notes_needing_close_review
            FROM {notes_t}
            GROUP BY specialty
        """,
        "gold_ambient_flag_summary": f"""
            SELECT flag_type, severity, COUNT(*) AS occurrences, COUNT(DISTINCT encounter_id) AS encounters
            FROM {flags_t}
            GROUP BY flag_type, severity
        """,
        "gold_ambient_payer_worklist": f"""
            SELECT o.encounter_id, o.patient_id, n.specialty, n.visit_date, o.cpt, o.description,
                   o.eligibility_status, n.denial_category, o.pa_required, o.referral_required, o.next_action
            FROM {orders_t} o JOIN {notes_t} n ON o.encounter_id = n.encounter_id
            WHERE o.next_action NOT LIKE 'No payer action%'
        """,
    }


def silver_to_gold(sink: Sink) -> list[str]:
    for name, select in _gold_sql(sink).items():
        table = sink.table(name)
        sink.execute(f"DROP TABLE IF EXISTS {table}")
        sink.execute(f"CREATE TABLE {table} AS {select}")
    return list(GOLD_TABLES)


def run(backend: str | None = None, settings: Settings | None = None,
        generate: NoteGenerator | None = None, client: anthropic.Anthropic | None = None,
        sink: Sink | None = None) -> dict:
    """Run Bronze -> Silver -> Gold. generate defaults to Claude (notes.generate_note).

    Pass sink to write somewhere other than the backend, e.g. a SparkSink inside a Databricks notebook.
    """
    generate = generate or (lambda enc: notes.generate_note(enc, client))
    ensure_seeded()  # payer checks read the patients' coverage
    sink = sink or get_sink(settings or get_settings(), backend)
    try:
        bronze_rows = load_bronze(sink)
        silver = bronze_to_silver(sink, generate)
        gold = silver_to_gold(sink)
        audit.record("ambient_pipeline", backend=sink.name, bronze_rows=bronze_rows,
                     notes_added=len(silver["notes_added"]), failed=len(silver["failed"]))
        return {
            "backend": sink.name,
            "bronze_rows_added": bronze_rows,
            "notes_added": silver["notes_added"],
            "failed": silver["failed"],
            "gold_tables": [sink.table(t) for t in gold],
        }
    finally:
        sink.close()


def read_gold(backend: str | None = None, settings: Settings | None = None,
              sink: Sink | None = None) -> dict[str, list[dict]]:
    """Return every ambient Gold table (empty lists if the pipeline has not run)."""
    sink = sink or get_sink(settings or get_settings(), backend)
    try:
        result = {}
        for name in GOLD_TABLES:
            try:
                result[name] = sink.query(f"SELECT * FROM {sink.table(name)}")
            except Exception:
                result[name] = []
        return result
    finally:
        sink.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", choices=["sqlite", "databricks"], default=None,
                        help="Default: Databricks if configured in .env, else SQLite.")
    args = parser.parse_args()
    print(json.dumps(run(args.backend), indent=2))


if __name__ == "__main__":
    main()
