"""PHI/PII safeguards: reversible tokenization of patient identifiers.

Anything leaving the trust boundary (an LLM, an MCP client) gets patient
names, dates of birth, member IDs and addresses replaced with tokens such as
PHI-3F9A1C7B2E. Tools receiving a token swap the real value back in, so the
workflow keeps working while the model never sees the identifier.

Tokens are an HMAC of the value, so every process sharing PHI_TOKEN_KEY
produces the same token for the same value and can reverse it. Without a key,
each process gets a random one and tokens are only valid in that process.
"""

import hashlib
import hmac
import os
import re
import secrets
from typing import Any

from src import db

TOKEN_PATTERN = re.compile(r"PHI-[0-9A-F]{10}")
_PROCESS_KEY = secrets.token_hex(32)


def token_key() -> str:
    """The key shared with child processes (e.g. the MCP server the agent starts)."""
    return os.getenv("PHI_TOKEN_KEY") or _PROCESS_KEY


def known_identifiers() -> set[str]:
    """Every direct identifier in the provider and payer records, in each casing it may appear."""
    values: set[str] = set()
    with db.connect() as conn:
        for row in conn.execute("SELECT first_name, last_name, dob, address FROM patients"):
            values.update([row["first_name"], row["last_name"], row["dob"], row["address"]])
        for row in conn.execute("SELECT member_id FROM coverages"):
            values.add(row["member_id"])
        for row in conn.execute(
            "SELECT first_name, last_name, dob, member_id, other_payer_member_id FROM payer_enrollments"
        ):
            values.update([row["first_name"], row["last_name"], row["dob"], row["member_id"],
                           row["other_payer_member_id"]])
    expanded: set[str] = set()
    for value in values:
        if not value or len(value) < 2:
            continue
        expanded.update({value, value.upper(), value.lower(), value.title()})
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            expanded.add(value.replace("-", ""))  # X12 D8 format
    return expanded


class PhiVault:
    """Tokenizes identifiers on the way out and restores them on the way in."""

    def __init__(self, key: str | None = None):
        self._key = (key or token_key()).encode()
        self._reverse: dict[str, str] = {}

    def token(self, value: str) -> str:
        digest = hmac.new(self._key, value.encode(), hashlib.sha256).hexdigest()
        return "PHI-" + digest[:10].upper()

    def _pattern(self) -> re.Pattern | None:
        identifiers = known_identifiers()
        for value in identifiers:
            self._reverse.setdefault(self.token(value), value)
        if not identifiers:
            return None
        alternatives = "|".join(re.escape(v) for v in sorted(identifiers, key=len, reverse=True))
        return re.compile(rf"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])", re.IGNORECASE)

    def tokenize(self, obj: Any) -> Any:
        """Replace identifiers in every string inside obj (dicts, lists, strings)."""
        pattern = self._pattern()
        if pattern is None:
            return obj

        def replace(match: re.Match) -> str:
            value = match.group(0)
            tok = self.token(value)
            self._reverse[tok] = value
            return tok

        return _map_strings(obj, lambda s: pattern.sub(replace, s))

    def detokenize(self, obj: Any) -> Any:
        """Restore real values for every token inside obj."""
        if not self._reverse:
            self._pattern()
        return _map_strings(obj, lambda s: TOKEN_PATTERN.sub(lambda m: self._reverse.get(m.group(0), m.group(0)), s))


def _map_strings(obj: Any, fn) -> Any:
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, dict):
        return {k: _map_strings(v, fn) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(_map_strings(v, fn) for v in obj)
    return obj


def contains_phi(obj: Any) -> bool:
    """True if any known identifier appears in obj (used by tests and safety checks)."""
    vault = PhiVault()
    pattern = vault._pattern()
    found = False

    def check(s: str) -> str:
        nonlocal found
        if pattern and pattern.search(s):
            found = True
        return s

    _map_strings(obj, check)
    return found
