from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

trace_logger = logging.getLogger("word_assist.trace")


class RequestTrace:
    """Redacted, metadata-only request trace suitable for local JSONL logging."""

    def __init__(
        self,
        *,
        request_id: str,
        kind: str,
        provider: str,
        model: str,
        protocol: str,
        edit_required: bool,
        secrets: tuple[str, ...] = (),
    ) -> None:
        self._started = time.perf_counter()
        self._secrets = tuple(secret for secret in secrets if secret)
        self._emitted = False
        self.record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": request_id,
            "kind": kind,
            "provider": provider,
            "model": model,
            "protocol": protocol,
            "edit_required": edit_required,
            "completed": False,
            "error": None,
        }

    def _clean(self, value: Any) -> Any:
        if isinstance(value, str):
            text = value
            for secret in self._secrets:
                if secret:
                    text = text.replace(secret, "[REDACTED]")
            return text[:500]
        if isinstance(value, list):
            return [self._clean(item) for item in value[:24]]
        if isinstance(value, dict):
            return {str(key): self._clean(item) for key, item in list(value.items())[:32]}
        if isinstance(value, (bool, int, float)) or value is None:
            return value
        return self._clean(str(value))

    def update(self, **fields: Any) -> None:
        for key, value in fields.items():
            self.record[str(key)] = self._clean(value)

    def set_context(self, meta: dict[str, Any]) -> None:
        keys = (
            "scope",
            "fallback",
            "target_kind",
            "included_chars",
            "estimated_tokens",
            "max_context_chars",
            "max_context_tokens",
            "truncated",
            "selection_chars",
            "document_chars",
            "document_paragraphs",
            "chunks_total",
            "chunks_used",
            "outline_entries",
            "surrounding_paragraphs_used",
            "tables_total",
            "tables_used",
            "auxiliary_blocks_total",
            "auxiliary_blocks_used",
            "tokenizer",
        )
        self.record["context"] = {key: self._clean(meta.get(key)) for key in keys if key in meta}

    def set_proposals(self, records: list[Any]) -> None:
        scopes: list[str] = []
        proposed_lengths: list[int] = []
        for record in records:
            scope = getattr(record, "target_scope", None)
            if scope is None and isinstance(record, dict):
                scope = record.get("target_scope")
            proposed = getattr(record, "proposed_text", None)
            if proposed is None and isinstance(record, dict):
                proposed = record.get("proposed_text")
            scopes.append(str(scope or "unknown"))
            proposed_lengths.append(len(proposed or ""))
        self.record["proposal_count"] = len(scopes)
        self.record["proposal_scopes"] = scopes
        self.record["proposal_text_lengths"] = proposed_lengths

    def emit(self) -> None:
        if self._emitted:
            return
        self._emitted = True
        self.record["duration_ms"] = int((time.perf_counter() - self._started) * 1000)
        trace_logger.info(json.dumps(self.record, ensure_ascii=False, default=str))
