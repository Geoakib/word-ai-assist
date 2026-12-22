from __future__ import annotations

import json
from typing import Any

from app.models import ContextPayload, DocumentChunk, OutlineEntry


def make_context(**overrides: Any) -> ContextPayload:
    base: dict[str, Any] = {
        "scope": "selection",
        "document_title": "Grant Proposal",
        "selection": "The system is very fast and it is also quick.",
        "selection_chars": 46,
        "context_fallback": "none",
        "cursor_paragraph": "The system is very fast and it is also quick.",
        "preceding_paragraphs": [],
        "following_paragraphs": [],
        "total_paragraphs": 3,
        "total_chars": 120,
        "outline": [],
        "chunks": [],
        "truncated": False,
    }
    base.update(overrides)
    return ContextPayload.model_validate(base)


def make_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "session_id": "session-001",
        "messages": [{"role": "user", "content": "Tighten this sentence."}],
        "context": make_context().model_dump(mode="json"),
        "quick_action": "Tighten",
    }
    base.update(overrides)
    return base


def make_settings(**overrides: Any):
    from app.config import Settings

    env = {
        "API_PROVIDER": "Test Provider",
        "API_KEY": "test-secret-key-123",
        "API_BASE_URL": "https://llm.example.test/v1",
        "API_MODEL": "test-model",
        "API_PROTOCOL": "chat",
        "API_MAX_TOKENS": "2048",
        "API_TIMEOUT_SECONDS": "5",
        "API_CONNECT_TIMEOUT_SECONDS": "1",
        "API_MAX_RETRIES": "0",
        "API_RETRY_BACKOFF_SECONDS": "0",
        "ALLOWED_ORIGINS": "https://localhost:3000",
        "MAX_CONTEXT_CHARS": "120000",
        "MAX_HISTORY_CHARS": "24000",
    }
    env.update(overrides)
    return Settings.from_mapping(env)


def openai_sse_chunks(text_parts: list[str], *, usage: dict[str, int] | None = None, finish: str = "stop") -> list[str]:
    chunks: list[str] = []
    for part in text_parts:
        obj = {"choices": [{"index": 0, "delta": {"content": part}, "finish_reason": None}]}
        chunks.append(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n")
    final = {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}
    chunks.append(f"data: {json.dumps(final)}\n\n")
    if usage:
        chunks.append(f"data: {json.dumps({'choices': [], 'usage': usage})}\n\n")
    chunks.append("data: [DONE]\n\n")
    return chunks


def anthropic_sse_chunks(text_parts: list[str], *, input_tokens: int = 21, output_tokens: int = 34) -> list[str]:
    events: list[str] = []

    def event(name: str, payload: dict[str, Any]) -> None:
        events.append(f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n")

    event(
        "message_start",
        {"type": "message_start", "message": {"id": "msg_1", "usage": {"input_tokens": input_tokens, "output_tokens": 0}}},
    )
    event("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
    for part in text_parts:
        event("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": part}})
    event("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": output_tokens}})
    event("message_stop", {"type": "message_stop"})
    return events


def completion_response(text: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-test",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20},
    }


def sample_envelope(**overrides: Any) -> dict[str, Any]:
    proposal = {
        "target_scope": "selection",
        "original_excerpt": "The system is very fast and it is also quick.",
        "proposed_text": "The system is fast and responsive.",
        "rationale": "Removes the redundant intensifier and repeated adjective.",
        "mode_hint": "track_changes",
    }
    base: dict[str, Any] = {"summary": "Tightened one sentence.", "proposals": [proposal]}
    base.update(overrides)
    return base


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    parsed: list[tuple[str, dict[str, Any]]] = []
    for block in normalized.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                value = line[5:]
                data_lines.append(value[1:] if value.startswith(" ") else value)
        if data_lines:
            parsed.append((event_name, json.loads("\n".join(data_lines))))
    return parsed


def event_names(events: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [name for name, _ in events]


def make_chunk(index: int, text: str, paragraph_start: int | None = None, paragraph_end: int | None = None) -> DocumentChunk:
    start = index * 2 if paragraph_start is None else paragraph_start
    return DocumentChunk(
        id=f"chunk-{index}",
        text=text,
        paragraph_start=start,
        paragraph_end=start + 1 if paragraph_end is None else paragraph_end,
        char_count=len(text),
    )


def make_outline(count: int = 2) -> list[OutlineEntry]:
    return [OutlineEntry(index=i * 5 + 1, level=(i % 3) + 1, text=f"Section heading number {i + 1}") for i in range(count)]
