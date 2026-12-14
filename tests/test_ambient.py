"""Ambient listening tests. Notes come from a scripted generator (or a mocked Claude),
so the safety checks, payer checks and pipeline run for real without an API key."""

import pytest

from src.ambient import encounters, notes, pipeline, prior_auth, safety
from src.phi import contains_phi
from tests.test_ai import ScriptedClaude, _text


def _item(turns, quote, **fields):
    return {"evidence_turns": turns, "evidence_quote": quote, **fields}


def good_note(encounter: dict) -> dict:
    """A faithful note: every item quoted from the transcript."""
    first = encounter["turns"][0]
    return {
        "spoken_languages": ["English"],
        "statements": [_item([1], first["text"][:20], section="HPI", text="Visit opened.")],
        "diagnoses": [], "orders": [], "medications": [],
        "patient_summary": {"language": "English", "text": "See you soon."},
        "model": "scripted",
    }


E002_NOTE = {
    "spoken_languages": ["English"],
    "statements": [
        _item([2], "cough for about a week", section="HPI", text="Cough for 1 week with low fever."),
        _item([4], "No chest pain", section="ROS", text="Denies chest pain and shortness of breath."),
        _item([6], "my father had a heart attack", section="HISTORY", text="Father had MI at 55."),
        _item([9], "crackles at the right lower lung", section="EXAM", text="Crackles right lower lung."),
    ],
    "diagnoses": [
        _item([10], "community-acquired pneumonia", icd10="J18.9", description="Pneumonia",
              status="suspected", meat=["ASSESS", "TREAT"]),
        # Hallucination: family history coded as the patient's diagnosis.
        _item([6], "my father had a heart attack", icd10="I25.2", description="Old myocardial infarction",
              status="confirmed", meat=[]),
    ],
    "orders": [_item([10], "chest X-ray", cpt="71046", description="Chest X-ray, 2 views")],
    "medications": [
        # Dose error: 1000 mg was said, 500 mg written.
        _item([11], "amoxicillin 1000 milligrams", name="amoxicillin", dose="500 mg", frequency="TID",
              action="START"),
    ],
    "patient_summary": {"language": "English", "text": "You likely have pneumonia."},
    "model": "scripted",
}


def test_encounters_belong_to_seeded_patients():
    assert {e["patient_id"] for e in encounters.list_encounters()} <= {f"P00{i}" for i in range(1, 10)}
    enc = encounters.get_encounter("E004")
    assert enc["turns"][1] == {"turn": 2, "speaker": "INTERPRETER", "text": enc["turns"][1]["text"]}
    with pytest.raises(ValueError, match="Unknown encounter"):
        encounters.get_encounter("E999")


def test_safety_catches_family_history_dose_and_missing_meat():
    result = safety.check_note(encounters.get_encounter("E002"), E002_NOTE)
    kinds = {f["flag_type"] for f in result["flags"]}
    assert {"FAMILY_HISTORY_AS_DIAGNOSIS", "DOSE_NOT_IN_TRANSCRIPT", "NO_MEAT_SUPPORT"} <= kinds
    assert "UNGROUNDED" not in kinds
    assert result["grounded_pct"] == 100.0


def test_safety_catches_ungrounded_laterality_and_sound_alike():
    enc = encounters.get_encounter("E001")  # Spanish: "rodilla derecha" (right knee)
    note = {
        "statements": [
            _item([7], "Veo hinchazón en la rodilla derecha", section="EXAM", text="Swelling of the left knee."),
            _item([7], "derrame articular severo", section="EXAM", text="Large joint effusion."),  # never said
        ],
        "diagnoses": [], "orders": [],
        "medications": [_item([9], "ibuprofeno 400 miligramos", name="Hydroxyzine", dose="400 mg",
                              frequency="q8h", action="START")],
    }
    flags = {(f["flag_type"], f["severity"]) for f in safety.check_note(enc, note)["flags"]}
    assert ("LATERALITY_MISMATCH", "high") in flags
    assert ("UNGROUNDED", "high") in flags
    assert ("SOUND_ALIKE_DRUG", "warning") in flags


def test_prior_auth_uses_live_eligibility():
    mri = [{"cpt": "72148", "description": "MRI lumbar spine"}]
    cob = prior_auth.review_orders("P004", "2026-10-02", mri)
    assert cob["denial_category"] == "COORDINATION_OF_BENEFITS"
    assert cob["orders"][0]["pa_required"] and "prior authorization" in cob["orders"][0]["next_action"]

    termed = prior_auth.review_orders("P003", "2026-10-02", [{"cpt": "93306", "description": "Echo"}])
    assert termed["eligibility_status"] == "INELIGIBLE"
    assert termed["orders"][0]["next_action"].startswith("Resolve eligibility first")

    hmo = prior_auth.review_orders("P005", "2026-10-02", [{"cpt": "71046", "description": "Chest X-ray"}])
    assert hmo["orders"][0] == {**hmo["orders"][0], "pa_required": False, "referral_required": True}


def test_pipeline_is_incremental_and_builds_gold():
    def generate(enc):
        return E002_NOTE if enc["encounter_id"] == "E002" else good_note(enc)

    first = pipeline.run("sqlite", generate=generate)
    assert first["bronze_rows_added"] == len(encounters.ENCOUNTERS)
    assert first["notes_added"] == [e["encounter_id"] for e in encounters.ENCOUNTERS]
    assert first["failed"] == {}

    again = pipeline.run("sqlite", generate=lambda enc: pytest.fail("should not regenerate"))
    assert again["bronze_rows_added"] == 0 and again["notes_added"] == []

    gold = pipeline.read_gold("sqlite")
    primary = next(r for r in gold["gold_ambient_quality"] if r["specialty"] == "Primary Care")
    assert primary["encounters"] == 1 and primary["notes_needing_close_review"] == 1
    flags = {r["flag_type"] for r in gold["gold_ambient_flag_summary"]}
    assert "FAMILY_HISTORY_AS_DIAGNOSIS" in flags
    [xray] = gold["gold_ambient_payer_worklist"]
    assert xray["cpt"] == "71046" and xray["next_action"] == "Obtain PCP referral before scheduling"


def test_pipeline_keeps_going_when_one_note_fails():
    def generate(enc):
        if enc["encounter_id"] == "E003":
            raise RuntimeError("refused")
        return good_note(enc)

    result = pipeline.run("sqlite", generate=generate)
    assert result["failed"] == {"E003": "refused"}
    retry = pipeline.run("sqlite", generate=good_note)
    assert retry["notes_added"] == ["E003"]


def test_read_gold_before_first_run():
    assert pipeline.read_gold("sqlite") == {name: [] for name in pipeline.GOLD_TABLES}


def test_generate_note_sends_tokenized_transcript_and_schema():
    import json

    from src.phi import PhiVault

    reply = good_note(encounters.get_encounter("E003"))
    reply["statements"][0]["evidence_quote"] = PhiVault().token("John") + ", your blood"
    claude = ScriptedClaude([_text(json.dumps(reply))])
    note = notes.generate_note(encounters.get_encounter("E003"), client=claude.sync_client())

    assert note["statements"][0]["evidence_quote"] == "John, your blood"  # identifiers restored
    [body] = claude.requests
    assert body["fallbacks"] == "default"
    assert body["output_config"]["format"]["schema"] == notes.NOTE_SCHEMA
    prompt = body["messages"][0]["content"]
    assert "hydralazine" in prompt and not contains_phi(prompt)


def test_generate_note_refusal():
    from src.llm import LLMRefusalError

    claude = ScriptedClaude([_text("", stop_reason="refusal")])
    with pytest.raises(LLMRefusalError):
        notes.generate_note(encounters.get_encounter("E001"), client=claude.sync_client())


def test_databricks_sql(monkeypatch):
    from src.config import get_settings
    from src.pipeline.sinks import DatabricksSink
    from tests.test_pipeline import FakeConnection, FakeCursor

    class EmptyCursor(FakeCursor):
        def fetchall(self):
            return []

    class EmptyConnection(FakeConnection):
        def cursor(self):
            return EmptyCursor(self.log)

    monkeypatch.setenv("DATABRICKS_SCHEMA", "eligibility")
    conn = EmptyConnection()
    sink = DatabricksSink(get_settings(), connection=conn)
    assert pipeline.load_bronze(sink) == 6
    pipeline.bronze_to_silver(sink, good_note)
    pipeline.silver_to_gold(sink)

    statements = " | ".join(entry[1] for entry in conn.log)
    assert "CREATE TABLE IF NOT EXISTS workspace.eligibility.bronze_ambient_transcripts" in statements
    assert "pa_required BOOLEAN" in statements and "grounded_pct DOUBLE" in statements
    assert "{" not in statements  # every type placeholder was filled
    assert "CREATE TABLE workspace.eligibility.gold_ambient_payer_worklist AS" in statements


def test_spark_sink_in_a_databricks_notebook():
    from src.pipeline.sinks import SparkSink

    class FakeSpark:
        def __init__(self):
            self.calls = []

        def sql(self, sql, args=None):
            self.calls.append((" ".join(sql.split()), args))
            return self

        def collect(self):
            return []

    spark = FakeSpark()
    sink = SparkSink(spark, "workspace", "eligibility")
    result = pipeline.run(sink=sink, generate=good_note)
    assert result["bronze_rows_added"] == 6 and result["backend"] == "databricks"

    sql = [c[0] for c in spark.calls]
    assert sql[0] == "CREATE SCHEMA IF NOT EXISTS workspace.eligibility"
    assert any("bronze_ambient_transcripts ( encounter_id STRING" in s for s in sql)
    inserts = [args for s, args in spark.calls if s.startswith("INSERT INTO workspace.eligibility.bronze")]
    assert len(inserts) == 6 and inserts[0]["encounter_id"] == "E001"
    assert pipeline.read_gold(sink=sink) == {name: [] for name in pipeline.GOLD_TABLES}
