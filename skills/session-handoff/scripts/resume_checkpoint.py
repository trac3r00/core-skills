"""The opt-in resume checkpoint of session_handoff.py: its file format and rendering.

The checkpoint is a JSON file the user or agent writes on purpose. It is accepted
whole or rejected; nothing is mined from session logs, clipped or repaired.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

LIST_FIELDS = ("last_verified_evidence", "open_items", "uncertain_effects")
FIELDS = ("cwd", "last_verified_evidence", "open_items", "next_action", "uncertain_effects")
MAX_BYTES = 64 * 1024
MAX_ITEMS = 20
MAX_CHARS = 500
CREDENTIAL = re.compile(
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{20}|\bgithub_pat_\w{20}|\bsk-[\w-]{20}|\bxox[baprs]-[\w-]{10}"
    r"|\bAIza[\w-]{35}|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\."
    r"|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|://[^\s:/@]+:[^\s/@]+@"
    r"|(?i:\bbearer\s+[\w.~+/=-]{20})"
    r"|(?i:(?:password|passwd|secret|token|api[_-]?key|access[_-]?key)"
    r"(?:[_-](?:access[_-])?key)?[\"']?\s*[:=]\s*[\"']?"
    r"(?=[^\s\"']*\d)[^\s\"']{8})")


class CheckpointError(ValueError):
    pass


def _text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise CheckpointError(f"{field} must be a string")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value):
        raise CheckpointError(f"{field} must be a single line without control characters")
    text = value.strip()
    if not text:
        raise CheckpointError(f"{field} is empty")
    if len(text) > MAX_CHARS:
        raise CheckpointError(f"{field} is longer than {MAX_CHARS} characters")
    if CREDENTIAL.search(text):
        raise CheckpointError(f"{field} looks like it contains a credential; remove it")
    return text


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise CheckpointError("duplicate field")
    return fields


def _parse(source: str) -> object:
    try:
        if not Path(source).is_file():
            raise CheckpointError(f"{source!r} is not a file")
        with open(source, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise CheckpointError(f"cannot read {source!r}: {exc.strerror}") from exc
    if len(raw) > MAX_BYTES:
        raise CheckpointError(f"file is larger than {MAX_BYTES} bytes")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)
    except UnicodeDecodeError as exc:
        raise CheckpointError("file is not UTF-8") from exc
    except CheckpointError:
        raise
    except (ValueError, RecursionError) as exc:
        raise CheckpointError("file is not valid JSON") from exc


def _same_wording(text: str) -> str:
    return " ".join(text.split()).casefold()


def load(source: str) -> dict:
    data = _parse(source)
    if not isinstance(data, dict):
        raise CheckpointError("top level must be a JSON object")
    missing = [f for f in FIELDS if f not in data]
    unknown = sorted(ascii(f)[:40] for f in data.keys() - set(FIELDS))
    if missing:
        raise CheckpointError(f"missing field(s): {', '.join(missing)}")
    if unknown:
        raise CheckpointError(f"unknown field(s): {', '.join(unknown)}")
    checkpoint = {}
    for field in FIELDS:
        value = data[field]
        if field not in LIST_FIELDS:
            checkpoint[field] = _text(value, field)
            continue
        if not isinstance(value, list):
            raise CheckpointError(f"{field} must be a list")
        if len(value) > MAX_ITEMS:
            raise CheckpointError(f"{field} has more than {MAX_ITEMS} items")
        checkpoint[field] = [_text(item, f"{field}[{i}]") for i, item in enumerate(value)]
    if not Path(checkpoint["cwd"]).is_absolute():
        raise CheckpointError("cwd must be an absolute path")
    if _same_wording(checkpoint["next_action"]) in map(_same_wording,
                                                       checkpoint["uncertain_effects"]):
        raise CheckpointError("next_action repeats an uncertain effect; confirm its outcome first")
    return checkpoint


def render(checkpoint: dict) -> list[str]:
    def block(title: str, items: list[str]) -> list[str]:
        return [f"- {title}:", *(f"  - {item}" for item in items)] if items else [f"- {title}: none"]

    return ["## Resume checkpoint",
            "Supplied explicitly, not read from session logs or re-verified by this tool.", "",
            f"- project: `{checkpoint['cwd']}`",
            *block("last verified evidence", checkpoint["last_verified_evidence"]),
            *block("open items", checkpoint["open_items"]),
            f"- next action: {checkpoint['next_action']}",
            *block("uncertain effects (do not replay until the outcome is confirmed)",
                   checkpoint["uncertain_effects"]),
            ""]
