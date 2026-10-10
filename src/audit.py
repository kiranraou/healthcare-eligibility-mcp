"""Audit trail of access to patient data (HIPAA-style: who, what, when, which patient, outcome).

Entries are appended as JSON lines and never contain PHI: patients are referred
to by their internal patient_id only.
"""

import getpass
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from src.config import PROJECT_ROOT

_actor: str | None = None


def set_actor(actor: str) -> None:
    """Name the channel or user making requests in this process (e.g. 'streamlit', 'mcp')."""
    global _actor
    _actor = actor


def log_path() -> Path:
    return Path(os.getenv("AUDIT_LOG_PATH", PROJECT_ROOT / "data" / "audit.log"))


def record(action: str, *, patient_id: str | None = None, outcome: str = "success", **detail) -> None:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "actor": _actor or os.getenv("AUDIT_ACTOR") or getpass.getuser(),
        "action": action,
        "patient_id": patient_id,
        "outcome": outcome,
        **detail,
    }
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def read(limit: int = 200) -> list[dict]:
    path = log_path()
    if not path.exists():
        return []
    lines = path.read_text().splitlines()[-limit:]
    return [json.loads(line) for line in reversed(lines)]
