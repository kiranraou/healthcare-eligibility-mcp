"""Deterministic safety checks on an AI-drafted note, run before the doctor reviews it.

These do not replace clinician review; they point the reviewer at the riskiest
lines: text with no support in the transcript, doses nobody said, sound-alike
drugs, the wrong body side, negated or family-history findings coded as the
patient's diagnoses, and diagnosis codes without MEAT support.
"""

import re
import unicodedata

HIGH, WARNING, INFO = "high", "warning", "info"

# Pairs of drug names that speech recognition (and people) confuse.
SOUND_ALIKE = {
    "hydralazine": "hydroxyzine", "hydroxyzine": "hydralazine",
    "celebrex": "celexa", "celexa": "celebrex",
    "clonidine": "klonopin", "klonopin": "clonidine",
    "lamictal": "lamisil", "lamisil": "lamictal",
    "metformin": "metronidazole", "metronidazole": "metformin",
    "zantac": "zyrtec", "zyrtec": "zantac",
    "tramadol": "trazodone", "trazodone": "tramadol",
}

SIDES = {
    "left": {"left", "izquierda", "izquierdo", "gauche", "baayan", "bayan"},
    "right": {"right", "derecha", "derecho", "droite", "daayan", "dayan"},
}

NEGATION = re.compile(r"\b(no|not|denies|denied|never|without|niega|nunca|pas|aucun|nahi|nahin)\b")
FAMILY = re.compile(r"\b(father|mother|brother|sister|wife|husband|son|daughter|padre|madre|hermano|hermana|"
                    r"p[eè]re|m[eè]re|papa|mummy|bhai|behen)\b")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[\"'“”‘’¿¡.,;:!?()\[\]]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _words(text: str) -> set[str]:
    return set(_norm(text).split())


def _quote_found(quote: str, haystack: str) -> bool:
    """Every part of the quote (split on ellipses) appears in the haystack."""
    parts = [p for p in re.split(r"\.\.\.|…", quote) if _norm(p)]
    return bool(parts) and all(_norm(p) in haystack for p in parts)


def check_note(encounter: dict, note: dict) -> dict:
    """Return {'flags': [...], 'grounded_pct': float, 'items_checked': int} for one note."""
    turns = {t["turn"]: t for t in encounter["turns"]}
    full = _norm(" ".join(t["text"] for t in encounter["turns"]))
    flags: list[dict] = []
    grounded = checked = 0

    def flag(kind: str, severity: str, detail: str) -> None:
        flags.append({"flag_type": kind, "severity": severity, "detail": detail})

    def evidence(item: dict) -> str:
        return " ".join(turns[n]["text"] for n in item.get("evidence_turns", []) if n in turns)

    items = ([("statement", s, s["text"]) for s in note.get("statements", [])]
             + [("diagnosis", d, f"{d['icd10']} {d['description']}") for d in note.get("diagnoses", [])]
             + [("order", o, f"{o['cpt']} {o['description']}") for o in note.get("orders", [])]
             + [("medication", m, f"{m['name']} {m['dose']} {m['frequency']}") for m in note.get("medications", [])])

    for kind, item, label in items:
        checked += 1
        source = evidence(item)
        if _quote_found(item.get("evidence_quote", ""), _norm(source)):
            grounded += 1
        elif _quote_found(item.get("evidence_quote", ""), full):
            grounded += 1
            flag("WRONG_TURN_CITED", INFO, f"{kind} '{label}': quote is in the transcript but not in the cited turns")
        else:
            flag("UNGROUNDED", HIGH, f"{kind} '{label}': no matching quote in the transcript")

        # Body side in the note must match the side that was said.
        said = _words(source or item.get("evidence_quote", ""))
        written = _words(label)
        for side, other in (("left", "right"), ("right", "left")):
            if side in written and not (SIDES[side] & said) and (SIDES[other] & said):
                flag("LATERALITY_MISMATCH", HIGH, f"{kind} '{label}' says {side}, transcript says {other}")

    for med in note.get("medications", []):
        name = med["name"].lower().split()[0] if med["name"] else ""
        if name in SOUND_ALIKE:
            flag("SOUND_ALIKE_DRUG", WARNING, f"Confirm {name} (not {SOUND_ALIKE[name]})")
        said = _norm(evidence(med)) or full
        for number in re.findall(r"\d+(?:\.\d+)?", med.get("dose", "")):
            if not re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", said):
                flag("DOSE_NOT_IN_TRANSCRIPT", HIGH, f"{med['name']} {med['dose']}: {number} was not said")

    for dx in note.get("diagnoses", []):
        label = f"{dx['icd10']} {dx['description']}"
        patient_turns = " ".join(turns[n]["text"] for n in dx.get("evidence_turns", [])
                                 if n in turns and turns[n]["speaker"] != "DOCTOR")
        if patient_turns and FAMILY.search(_norm(patient_turns)):
            flag("FAMILY_HISTORY_AS_DIAGNOSIS", HIGH, f"{label}: evidence mentions a family member")
        elif NEGATION.search(_norm(dx.get("evidence_quote", ""))) and dx["status"] == "confirmed":
            flag("NEGATED_EVIDENCE", WARNING, f"{label}: evidence quote contains a negation")
        if dx["status"] == "confirmed" and not dx.get("meat"):
            flag("NO_MEAT_SUPPORT", WARNING, f"{label}: no Monitor/Evaluate/Assess/Treat evidence")

    return {
        "flags": flags,
        "items_checked": checked,
        "grounded_pct": round(100.0 * grounded / checked, 1) if checked else 0.0,
    }
