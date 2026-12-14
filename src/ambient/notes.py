"""Claude turns a diarized visit transcript into a structured clinical note.

The note is returned as JSON (structured outputs), so every statement, code and
order carries the transcript turns and verbatim quote it came from. That makes
the safety checks in src.ambient.safety possible.
"""

import json

import anthropic

from src import audit
from src.config import get_settings
from src.llm import FALLBACK_BETA, LLMRefusalError, _text, make_client
from src.phi import PhiVault

SECTIONS = ["CHIEF_COMPLAINT", "HPI", "ROS", "HISTORY", "EXAM", "ASSESSMENT", "PLAN"]

_EVIDENCE = {
    "evidence_turns": {"type": "array", "items": {"type": "integer"}},
    "evidence_quote": {"type": "string"},
}


def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


NOTE_SCHEMA = _object({
    "spoken_languages": {"type": "array", "items": {"type": "string"}},
    "statements": {"type": "array", "items": _object({
        "section": {"type": "string", "enum": SECTIONS},
        "text": {"type": "string"},
        **_EVIDENCE,
    })},
    "diagnoses": {"type": "array", "items": _object({
        "icd10": {"type": "string"},
        "description": {"type": "string"},
        "status": {"type": "string", "enum": ["confirmed", "suspected"]},
        "meat": {"type": "array", "items": {"type": "string", "enum": ["MONITOR", "EVALUATE", "ASSESS", "TREAT"]}},
        **_EVIDENCE,
    })},
    "orders": {"type": "array", "items": _object({
        "cpt": {"type": "string"},
        "description": {"type": "string"},
        **_EVIDENCE,
    })},
    "medications": {"type": "array", "items": _object({
        "name": {"type": "string"},
        "dose": {"type": "string"},
        "frequency": {"type": "string"},
        "action": {"type": "string", "enum": ["START", "CONTINUE", "CHANGE", "STOP"]},
        **_EVIDENCE,
    })},
    "patient_summary": _object({
        "language": {"type": "string"},
        "text": {"type": "string"},
    }),
})

NOTE_SYSTEM = """You are an ambient clinical documentation assistant. You receive a diarized transcript of a
doctor-patient visit (speech-to-text output, numbered turns, speakers DOCTOR / PATIENT / INTERPRETER / FAMILY)
and write the clinical note the doctor will review and sign.

Rules:
- Write the note in English, whatever language was spoken. Write patient_summary in the patient's own
  language, in plain words at about a 6th-grade reading level.
- Document only what was said. Never add exam findings, results, history or plans that are not in the transcript.
- Every statement, diagnosis, order and medication must cite evidence_turns and an evidence_quote copied
  verbatim from one of those turns, in the original language (do not translate the quote).
- Negated findings are documented as negatives ("Denies chest pain"), never as positives.
- Family history is HISTORY, never the patient's diagnosis. Past habits are past ("former smoker").
- Diagnoses the doctor called possible or likely are "suspected"; code them only to the certainty stated.
- meat lists which of Monitor / Evaluate / Assess / Treat the transcript supports for that diagnosis.
- Use the CPT code for each ordered test or referral, and the ICD-10-CM code for each diagnosis.
- When an interpreter relays the patient's words, attribute the content to the patient once, not twice.
- Patient identifiers appear as PHI-XXXXXXXXXX tokens to protect patient privacy; use them exactly as given."""


def _transcript_text(encounter: dict) -> str:
    return "\n".join(f"[{t['turn']}] {t['speaker']}: {t['text']}" for t in encounter["turns"])


def generate_note(encounter: dict, client: anthropic.Anthropic | None = None) -> dict:
    """Generate a structured note for one encounter (see src.ambient.encounters.get_encounter).

    Claude only sees tokenized identifiers; the returned note has the real values restored.
    """
    client = client or make_client()
    model = get_settings().anthropic_model
    vault = PhiVault()
    transcript = vault.tokenize(_transcript_text(encounter))
    message = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": NOTE_SCHEMA}},
        system=NOTE_SYSTEM,
        messages=[{
            "role": "user",
            "content": f"Specialty: {encounter['specialty']}\nVisit date: {encounter['visit_date']}\n\n"
                       f"Transcript:\n{transcript}",
        }],
    )
    patient_id = encounter["patient_id"]
    if message.stop_reason == "refusal":
        audit.record("ambient_note", patient_id=patient_id, outcome="refused", phi_sent=False,
                     encounter_id=encounter["encounter_id"])
        raise LLMRefusalError("Claude declined to write a note for this encounter.")
    if message.stop_reason == "max_tokens":
        raise RuntimeError("The note was cut off (max_tokens); it was not saved.")
    audit.record("ambient_note", patient_id=patient_id, phi_sent=False, encounter_id=encounter["encounter_id"])
    note = vault.detokenize(json.loads(_text(message)))
    note["model"] = message.model
    return note
