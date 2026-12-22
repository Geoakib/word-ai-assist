from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from .models import ProposalEnvelope, ProposalRecord

DELIMITER_RE = re.compile(r"<<<\s*EDIT[_ -]*PROPOSALS\s*>>>", re.IGNORECASE)
# Longer than the 20-character delimiter, with room for whitespace/casing variants, so a
# marker split across chunks is never emitted as prose.
_MARKER_HOLDOFF = 32


class ProposalFormatError(ValueError):
    """Raised when a model's proposal payload is missing, malformed, or off-schema."""


def _comparable(text: str) -> str:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


class ProposalStreamSplitter:
    """Separates streamed prose from the JSON proposal block.

    Prose is emitted incrementally while holding back a small suffix that could be the
    beginning of a delimiter. Everything after the delimiter is buffered for JSON parsing.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._json_parts: list[str] = []
        self._marker_seen = False
        self._finished = False

    def feed(self, chunk: str) -> list[str]:
        if self._finished or not chunk:
            return []
        if self._marker_seen:
            self._json_parts.append(chunk)
            return []

        self._buffer += chunk
        match = DELIMITER_RE.search(self._buffer)
        if match:
            prose = self._buffer[: match.start()]
            self._json_parts.append(self._buffer[match.end() :])
            self._buffer = ""
            self._marker_seen = True
            return [prose] if prose else []

        if len(self._buffer) > _MARKER_HOLDOFF:
            emit = self._buffer[: -_MARKER_HOLDOFF]
            self._buffer = self._buffer[-_MARKER_HOLDOFF:]
            return [emit]
        return []

    def finish(self) -> tuple[str, str | None]:
        """Return (remaining prose, JSON text or None when no delimiter was seen)."""
        if self._finished:
            return "", None
        self._finished = True
        if self._marker_seen:
            json_text = "".join(self._json_parts)
            self._json_parts = []
            return "", json_text
        remaining = self._buffer
        self._buffer = ""
        return remaining, None


def extract_json_object(text: str) -> str:
    stripped = text.strip().lstrip("\ufeff")
    if not stripped:
        raise ProposalFormatError("No JSON object was found after the proposal delimiter.")
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ProposalFormatError("No complete JSON object was found after the proposal delimiter.")
    return stripped[start : end + 1]


def _format_validation_error(exc: ValidationError) -> str:
    issues: list[str] = []
    for error in exc.errors()[:5]:
        location = ".".join(str(part) for part in error.get("loc", ())) or "(root)"
        issues.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "Schema validation failed: " + "; ".join(issues)


def parse_envelope(text: str) -> ProposalEnvelope:
    candidate = extract_json_object(text)
    try:
        raw: Any = json.loads(candidate)
    except ValueError as exc:
        message = getattr(exc, "msg", "invalid JSON")
        line = getattr(exc, "lineno", None)
        column = getattr(exc, "colno", None)
        location = f" at line {line}, column {column}" if line is not None and column is not None else ""
        raise ProposalFormatError(f"Invalid JSON{location}: {message}.") from exc
    try:
        return ProposalEnvelope.model_validate(raw)
    except ValidationError as exc:
        raise ProposalFormatError(_format_validation_error(exc)) from exc


def finalize_envelope(
    envelope: ProposalEnvelope,
    id_prefix: str,
) -> tuple[list[ProposalRecord], int]:
    """Drop no-ops/duplicates and assign stable per-request ids.

    Returns (records, dropped_count). Stable output order is preserved.
    """
    records: list[ProposalRecord] = []
    seen_targets: set[str] = set()
    dropped = 0
    insertion_scopes = {"insert_before", "insert_after", "insert_at_cursor", "insert_at_end"}

    for proposal in envelope.proposals:
        excerpt_key = _comparable(proposal.original_excerpt)
        proposed_key = _comparable(proposal.proposed_text)
        if proposal.target_scope in insertion_scopes:
            if not proposed_key:
                dropped += 1
                continue
            # Insertions with distinct content are legitimate even when they share an anchor.
            key = f"{proposal.target_scope}:{excerpt_key}:{proposed_key}"
            if key in seen_targets:
                dropped += 1
                continue
            seen_targets.add(key)
        else:
            # A formatting-only suggestion keeps proposed_text equal to original_excerpt.
            if excerpt_key == proposed_key and proposal.formatting is None:
                dropped += 1
                continue
            key = f"{proposal.target_scope}:{excerpt_key}"
            if key in seen_targets:
                dropped += 1
                continue
            seen_targets.add(key)
        records.append(
            ProposalRecord(
                id=f"{id_prefix[:8]}-{len(records) + 1}",
                target_scope=proposal.target_scope,
                original_excerpt=proposal.original_excerpt,
                proposed_text=proposal.proposed_text,
                rationale=proposal.rationale,
                mode_hint=proposal.mode_hint,
                formatting=proposal.formatting,
            )
        )
    return records, dropped
