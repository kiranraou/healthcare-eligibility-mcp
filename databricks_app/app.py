"""Ambient Listening POC: record or upload a doctor-patient conversation, turn it into text,
flag words to double-check, and save the transcript to a Delta table.

Runs as a Databricks App. Use synthetic or role-played conversations only, never real patients."""

import difflib
import io
import os
import re
import sys
import types
import uuid
import wave
from datetime import datetime, timezone

# PyAV (pulled in by faster-whisper) crashes on some ARM compute and is not needed here:
# audio is decoded with miniaudio and handed to Whisper as an array.
sys.modules.setdefault("av", types.ModuleType("av"))

import miniaudio  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

SR = 16000
TABLE = os.getenv("AMBIENT_TABLE", "workspace.ambient.app_transcripts")
AUDIO_TABLE = os.getenv("AMBIENT_AUDIO_TABLE", "workspace.ambient.poc_audio")
NOTEBOOK_TABLE = os.getenv("AMBIENT_NOTEBOOK_TABLE", "workspace.ambient.poc_transcript")
VOCAB = ("Doctor patient visit. Lisinopril, metformin, amoxicillin, atorvastatin, hydralazine, "
         "hydroxyzine, A1c, glucose, hypertension, diabetes, pneumonia.")
KNOWN_DRUGS = ["lisinopril", "metformin", "amoxicillin", "atorvastatin", "hydralazine",
               "hydroxyzine", "amlodipine", "losartan", "insulin", "albuterol", "omeprazole"]


# ---------------------------------------------------------------- audio + speech-to-text
def decode(audio_bytes: bytes) -> np.ndarray:
    """WAV, MP3 or FLAC bytes -> mono float32 samples at 16 kHz."""
    d = miniaudio.decode(audio_bytes, output_format=miniaudio.SampleFormat.FLOAT32,
                         nchannels=1, sample_rate=SR)
    return np.asarray(d.samples, dtype=np.float32)


def to_wav(samples: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


@st.cache_resource(show_spinner="Loading the Whisper model (first time only, about 1 minute)...")
def load_model(size: str):
    from faster_whisper import WhisperModel
    return WhisperModel(size, device="cpu", compute_type="int8")


def transcribe(samples: np.ndarray, size: str, language: str | None) -> list[dict]:
    segments, _ = load_model(size).transcribe(
        samples, language=language, vad_filter=True, word_timestamps=True, initial_prompt=VOCAB)
    rows = []
    for s in segments:
        rows.append({
            "start_sec": round(s.start, 2), "end_sec": round(s.end, 2), "text": s.text.strip(),
            "avg_logprob": round(s.avg_logprob, 2),
            "low_confidence_words": ", ".join(w.word.strip() for w in (s.words or []) if w.probability < 0.5),
        })
    return split_sentences(rows)


def split_sentences(rows: list[dict]) -> list[dict]:
    """Whisper groups speech by pauses, so one chunk can hold several speakers. Cut chunks
    into sentences; times are estimated from each sentence's share of the chunk."""
    out = []
    for seg in rows:
        parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+", seg["text"]) if p.strip()]
        merged: list[str] = []
        for p in parts:
            if merged and len(merged[-1].split()) < 3:
                merged[-1] += " " + p
            else:
                merged.append(p)
        total = sum(len(p) for p in merged) or 1
        t = seg["start_sec"]
        low = [w.strip() for w in seg["low_confidence_words"].split(",") if w.strip()]
        for p in merged:
            dur = (seg["end_sec"] - seg["start_sec"]) * len(p) / total
            out.append({"start_sec": round(t, 2), "end_sec": round(t + dur, 2), "text": p,
                        "avg_logprob": seg["avg_logprob"],
                        "low_confidence_words": ", ".join(w for w in low if w in p)})
            t += dur
    return out


# ---------------------------------------------------------------- checks
def drug_flags(rows: list[dict]) -> list[str]:
    """Possible misheard drug names, e.g. 'emoxicilin' -> amoxicillin, 'listen opera' -> lisinopril."""
    flags = []
    for i, r in enumerate(rows, start=1):
        words = re.findall(r"[a-z]+", r["text"].lower())
        seen = set()
        for chunk in words + [" ".join(p) for p in zip(words, words[1:])]:
            if len(chunk) <= 5 or any(w in KNOWN_DRUGS for w in chunk.split()):
                continue
            hit = difflib.get_close_matches(chunk.replace(" ", ""), KNOWN_DRUGS, n=1, cutoff=0.65)
            if hit and hit[0] not in seen:
                seen.add(hit[0])
                flags.append(f"Sentence {i}: “{chunk}” — did they say **{hit[0]}**?")
    return flags


def label_speakers(rows: list[dict], script: list[dict]) -> None:
    """When a script is available (synthetic test audio), label each sentence by the script
    line that contains most of its words; UNKNOWN when nothing matches well."""
    norm = lambda s: " ".join(re.findall(r"[a-z0-9']+", s.lower()))  # noqa: E731
    for r in rows:
        s, best, score = norm(r["text"]), "UNKNOWN", 0.0
        for line in script:
            m = difflib.SequenceMatcher(None, s, norm(line["text"]))
            sc = sum(b.size for b in m.get_matching_blocks()) / max(len(s), 1)
            if sc > score:
                best, score = line["speaker"], sc
        r["speaker"] = best if score >= 0.6 else "UNKNOWN"


# ---------------------------------------------------------------- Databricks SQL
def connect():
    from databricks import sql
    from databricks.sdk.core import Config

    warehouse = os.getenv("DATABRICKS_WAREHOUSE_ID")
    if not warehouse:
        raise RuntimeError("No SQL warehouse is attached to this app. Add the 'sql-warehouse' "
                           "resource in the app's settings (see the README).")
    cfg = Config()
    return sql.connect(server_hostname=cfg.host, http_path=f"/sql/1.0/warehouses/{warehouse}",
                       credentials_provider=lambda: cfg.authenticate)


def query(statement: str, params: dict | None = None) -> pd.DataFrame:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(statement, params or {})
        if cur.description is None:
            return pd.DataFrame()
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def save(visit_id: str, source: str, rows: list[dict]) -> None:
    query(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        visit_id STRING, source STRING, segment INT, speaker STRING, start_sec DOUBLE,
        end_sec DOUBLE, text STRING, avg_logprob DOUBLE, low_confidence_words STRING,
        created_at STRING)""")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    values, params = [], {}
    for i, r in enumerate(rows, start=1):
        values.append(f"(:v, :src, {i}, :sp{i}, :s{i}, :e{i}, :t{i}, :p{i}, :l{i}, :now)")
        params.update({f"sp{i}": r.get("speaker", "UNKNOWN"), f"s{i}": float(r["start_sec"]),
                       f"e{i}": float(r["end_sec"]), f"t{i}": r["text"],
                       f"p{i}": float(r["avg_logprob"]), f"l{i}": r["low_confidence_words"]})
    params.update({"v": visit_id, "src": source, "now": now})
    query(f"INSERT INTO {TABLE} VALUES " + ", ".join(values), params)


# ---------------------------------------------------------------- UI
st.set_page_config(page_title="Ambient Listening POC", page_icon="🩺", layout="wide")
st.title("🩺 Ambient Listening POC")
st.caption("Voice → text for doctor–patient conversations. **Synthetic or role-played audio only — "
           "never real patient recordings.**")

with st.sidebar:
    st.header("Settings")
    size = st.selectbox("Whisper model", ["base", "small", "tiny"], index=0,
                        help="Bigger = more accurate but slower. 'base' is a good start.")
    lang_label = st.selectbox("Language", ["Auto-detect", "English", "Spanish", "Hindi", "French"])
    language = {"Auto-detect": None, "English": "en", "Spanish": "es", "Hindi": "hi",
                "French": "fr"}[lang_label]
    st.divider()
    st.caption(f"Saves to `{TABLE}`")

tab_new, tab_saved = st.tabs(["🎙️ New conversation", "📂 Saved visits"])

with tab_new:
    st.subheader("1. Capture the conversation")
    how = st.radio("Source", ["Record with my microphone", "Upload an audio file"], horizontal=True)
    if how == "Record with my microphone":
        st.info("Role-play a short visit: one person is the doctor, the other the patient. "
                "Mention a medicine and a dose.")
        audio_file = st.audio_input("Press the mic to start, press again to stop")
    else:
        audio_file = st.file_uploader("WAV, MP3 or FLAC", type=["wav", "mp3", "flac"])

    script_text = st.text_area(
        "Optional: the script, one line per turn as `DOCTOR: ...` or `PATIENT: ...` "
        "(used to label speakers and measure accuracy)", height=100)

    if audio_file is not None and st.button("2. Convert voice to text", type="primary"):
        try:
            samples = decode(audio_file.getvalue())
        except Exception as e:  # unsupported or corrupt file
            st.error(f"Could not read this audio: {e}")
            st.stop()
        st.audio(to_wav(samples), format="audio/wav")
        with st.spinner(f"Transcribing {len(samples) / SR:.0f} seconds of audio..."):
            rows = transcribe(samples, size, language)
        script = [{"speaker": m.group(1).upper(), "text": m.group(2)}
                  for m in re.finditer(r"^\s*(DOCTOR|PATIENT|FAMILY|INTERPRETER)\s*:\s*(.+)$",
                                       script_text, re.I | re.M)]
        if script:
            label_speakers(rows, script)
        st.session_state["result"] = {"rows": rows, "script": script,
                                      "source": "microphone" if how.startswith("Record") else audio_file.name}

    result = st.session_state.get("result")
    if result:
        rows = result["rows"]
        st.subheader("3. Transcript")
        if not rows:
            st.warning("No speech was detected. Try speaking closer to the microphone.")
        else:
            df = pd.DataFrame(rows)
            cols = (["speaker"] if "speaker" in df else []) + ["start_sec", "text", "low_confidence_words"]
            st.dataframe(df[cols], width="stretch", hide_index=True)

            c1, c2, c3 = st.columns(3)
            c1.metric("Sentences", len(rows))
            c2.metric("Words to double-check", sum(bool(r["low_confidence_words"]) for r in rows))
            if "speaker" in df:
                c3.metric("UNKNOWN speaker", int((df["speaker"] == "UNKNOWN").sum()))

            flags = drug_flags(rows)
            st.subheader("4. Checks")
            if flags:
                for f in flags:
                    st.warning("💊 Possible misheard drug name — " + f)
            else:
                st.success("No misheard drug names found.")

            if result["script"]:
                said = " ".join(line["text"] for line in result["script"]).lower().split()
                heard = " ".join(r["text"] for r in rows).lower().split()
                ratio = difflib.SequenceMatcher(None, said, heard).ratio()
                st.metric("Word match with the script", f"{ratio:.0%}",
                          help="Numbers count as mismatches when Whisper writes '10' for 'ten'.")

            st.subheader("5. Save")
            visit_id = st.text_input("Visit ID", value=st.session_state.setdefault(
                "visit_id", "APP-" + uuid.uuid4().hex[:6].upper()))
            if st.button("Save transcript to Delta"):
                try:
                    save(visit_id, result["source"], rows)
                    st.success(f"Saved {len(rows)} rows to `{TABLE}` as visit {visit_id}.")
                except Exception as e:
                    st.error(f"Save failed: {e}")

with tab_saved:
    st.subheader("Transcripts saved by this app")
    if st.button("Load saved visits"):
        try:
            st.session_state["saved"] = query(
                f"SELECT visit_id, source, segment, speaker, start_sec, text, low_confidence_words, "
                f"created_at FROM {TABLE} ORDER BY created_at DESC, visit_id, segment LIMIT 500")
        except Exception as e:
            st.error(f"Could not read `{TABLE}`: {e}")
    saved = st.session_state.get("saved")
    if saved is not None:
        if saved.empty:
            st.info("Nothing saved yet.")
        else:
            pick = st.selectbox("Visit", saved["visit_id"].unique())
            st.dataframe(saved[saved["visit_id"] == pick], width="stretch", hide_index=True)

    st.divider()
    st.subheader("Audio and transcript from the notebook POC")
    if st.button("Load notebook POC (POC001)"):
        try:
            audio = query(f"SELECT audio_wav FROM {AUDIO_TABLE} WHERE visit_id = :v", {"v": "POC001"})
            if not audio.empty:
                st.audio(bytes(audio.iloc[0]["audio_wav"]), format="audio/wav")
            st.dataframe(query(f"SELECT segment, speaker, start_sec, text, low_confidence_words "
                               f"FROM {NOTEBOOK_TABLE} ORDER BY segment"),
                         width="stretch", hide_index=True)
        except Exception as e:
            st.error(f"Could not read the notebook tables: {e}")
