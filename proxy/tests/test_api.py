from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from helpers import (
    anthropic_sse_chunks,
    completion_response,
    event_names,
    make_outline,
    make_payload,
    make_settings,
    openai_sse_chunks,
    parse_sse,
    sample_envelope,
)

SECRET = "test-secret-key-123"


class ChunkedStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[str]) -> None:
        self._chunks = [chunk.encode("utf-8") for chunk in chunks]

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def sse_response(chunks: list[str]) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream", "cache-control": "no-cache"},
        stream=ChunkedStream(chunks),
    )


def run_app(settings, handler):
    transport = httpx.MockTransport(handler)
    app = create_app(settings, transport=transport)
    return TestClient(app)


def test_health_reports_configuration_without_leaking_key() -> None:
    settings = make_settings()
    with run_app(settings, lambda request: httpx.Response(500)) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "word-ai-assist-proxy"
    assert body["provider"] == "Test Provider"
    assert body["provider_configured"] is True
    assert body["api_key_configured"] is True
    assert body["requires_api_key"] is True
    assert body["model"] == "test-model"
    assert body["protocol"] == "chat"
    assert body["upstream_base_url"] == "https://llm.example.test/v1"
    assert body["max_context_chars"] == 120000
    assert SECRET not in response.text
    assert "api_key" not in {key for key in body if key != "api_key_configured"}


def test_health_reports_tokenizer_encoding() -> None:
    settings = make_settings(TOKENIZER_ENCODING="cl100k_base")
    with run_app(settings, lambda request: httpx.Response(500)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["tokenizer_encoding"] == "cl100k_base"


def test_edit_streams_validated_proposal_with_openai_compatible_contract() -> None:
    captured: dict[str, Any] = {}
    prose = "Here is a tighter version."
    payload_text = prose + "\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(sample_envelope())
    content_parts = [payload_text[:18], payload_text[18:43], payload_text[43:81], payload_text[81:]]

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        captured["body"] = json.loads((await request.aread()).decode("utf-8"))
        return sse_response(
            openai_sse_chunks(content_parts, usage={"prompt_tokens": 12, "completion_tokens": 34})
        )

    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"].startswith("no-cache")
    assert response.headers["x-accel-buffering"] == "no"
    assert SECRET not in response.text

    events = parse_sse(response.text)
    names = event_names(events)
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert "error" not in names

    meta = events[0][1]
    assert meta["provider"] == "Test Provider"
    assert meta["protocol"] == "chat"
    assert meta["model"] == "test-model"
    assert meta["context"]["scope"] == "selection"
    assert meta["context"]["target_kind"] == "selection"
    assert meta["context"]["included_chars"] <= meta["context"]["max_context_chars"]

    deltas = "".join(data["text"] for name, data in events if name == "delta")
    assert deltas.strip() == prose

    proposal = next(data for name, data in events if name == "proposal")
    assert proposal["id"].endswith("-1")
    assert proposal["target_scope"] == "selection"
    assert proposal["original_excerpt"] == "The system is very fast and it is also quick."
    assert proposal["proposed_text"] == "The system is fast and responsive."
    assert proposal["rationale"]
    assert proposal["mode_hint"] == "track_changes"

    done = events[-1][1]
    assert done["finish_reason"] == "stop"
    assert done["summary"] == "Tightened one sentence."
    assert done["proposals_count"] == 1
    assert done["repaired"] is False
    assert done["usage"] == {"input_tokens": 12, "output_tokens": 34}

    assert captured["path"] == "/v1/chat/completions"
    headers = captured["headers"]
    assert headers["authorization"] == f"Bearer {SECRET}"
    assert "x-api-key" not in headers
    assert headers["session-id"] == "session-001"
    sent = captured["body"]
    assert sent["model"] == "test-model"
    assert sent["stream"] is True
    assert sent["max_tokens"] == 2048
    assert "temperature" not in sent
    assert sent["messages"][0]["role"] == "system"
    assert "TARGETING RULES" in sent["messages"][0]["content"]
    assert sent["messages"][-1]["role"] == "user"
    assert "<document_context" in sent["messages"][-1]["content"]
    assert '<editable_target kind="selection">' in sent["messages"][-1]["content"]
    assert "Tighten this sentence." in sent["messages"][-1]["content"]


def test_chat_routes_anthropic_protocol_to_messages_and_streams_events() -> None:
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        captured["body"] = json.loads((await request.aread()).decode("utf-8"))
        return sse_response(anthropic_sse_chunks(["Hello ", "from Claude."]))

    payload = make_payload(messages=[{"role": "user", "content": "What does this mean?"}], quick_action=None)
    with run_app(make_settings(API_MODEL="claude-sonnet-4-6", API_PROTOCOL="messages"), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    names = event_names(events)
    meta = events[0][1]
    assert meta["protocol"] == "messages"
    assert meta["model"] == "claude-sonnet-4-6"
    assert 1 <= names.count("delta") <= 2
    assert "".join(data["text"] for name, data in events if name == "delta") == "Hello from Claude."
    assert "proposal" not in names
    assert "warning" not in names
    assert names[-1] == "done"
    done = events[-1][1]
    assert done["finish_reason"] == "end_turn"
    assert done["proposals_count"] == 0
    assert done["usage"] == {"input_tokens": 21, "output_tokens": 34}

    assert captured["path"] == "/v1/messages"
    headers = captured["headers"]
    assert headers["x-api-key"] == SECRET
    assert "authorization" not in headers
    assert headers["session-id"] == "session-001"
    assert headers["anthropic-version"] == "2023-06-01"
    sent = captured["body"]
    assert sent["model"] == "claude-sonnet-4-6"
    assert sent["max_tokens"] == 2048
    assert sent["stream"] is True
    assert isinstance(sent["system"], str) and "RESPONSE PROTOCOL" in sent["system"]
    assert all(message["role"] in {"user", "assistant"} for message in sent["messages"])
    assert sent["messages"][-1]["role"] == "user"
    assert "THIS REQUEST MAY BE A CONVERSATION TURN OR A DOCUMENT COMMAND" in sent["system"]


def test_reasoning_length_truncated_stream_retries_with_larger_output_budget() -> None:
    bodies: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        bodies.append(body)
        if body.get("stream") is True and len(bodies) == 1:
            return sse_response(
                openai_sse_chunks([], finish="length", usage={"prompt_tokens": 12, "completion_tokens": 2048})
            )
        payload_text = "Here is a tighter version.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(sample_envelope())
        return sse_response(openai_sse_chunks([payload_text]))

    with run_app(make_settings(API_MAX_TOKENS="2048"), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    assert response.status_code == 200
    events = parse_sse(response.text)
    names = event_names(events)
    assert "status" in names
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert len(bodies) == 2
    assert bodies[0]["stream"] is True
    assert bodies[0]["max_tokens"] == 2048
    assert bodies[1]["stream"] is True
    assert bodies[1]["max_tokens"] == 16384
    assert events[-1][1]["proposals_count"] == 1


def test_repeated_length_truncation_emits_clear_output_truncated_warning() -> None:
    bodies: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        bodies.append(body)
        if body.get("stream") is True:
            return sse_response(
                openai_sse_chunks([], finish="length", usage={"prompt_tokens": 12, "completion_tokens": 16384})
            )
        return httpx.Response(200, json=completion_response(""))

    with run_app(make_settings(API_MAX_TOKENS="2048"), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    events = parse_sse(response.text)
    warnings = [data for name, data in events if name == "warning"]
    assert any(item["code"] == "output_truncated" for item in warnings)
    assert any("API_MAX_TOKENS" in item["message"] for item in warnings)
    assert len(bodies) == 3
    assert bodies[2].get("stream", False) is False
    assert bodies[2]["max_tokens"] == 16384


def test_output_truncated_warning_is_emitted_for_truncated_prose_without_proposals() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        if body.get("stream") is True:
            return sse_response(
                openai_sse_chunks(["Partial analysis only."], finish="length", usage={"prompt_tokens": 30, "completion_tokens": 2048})
            )
        return httpx.Response(200, json=completion_response(""))

    payload = make_payload(messages=[{"role": "user", "content": "Review this paragraph for clarity."}], quick_action=None)
    with run_app(make_settings(API_MAX_TOKENS="2048"), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    warnings = [data for name, data in events if name == "warning"]
    assert any(item["code"] == "output_truncated" for item in warnings)
    assert "".join(data["text"] for name, data in events if name == "delta") == "Partial analysis only."


def test_edit_repairs_malformed_proposal_payload() -> None:
    captured_bodies: list[dict[str, Any]] = []
    broken_payload = (
        "Here is a revision.\n\n<<<EDIT_PROPOSALS>>>\n"
        + json.dumps(
            {
                "summary": "Broken",
                "proposals": [
                    {
                        "target_scope": "selection",
                        "original_excerpt": "The system is very fast and it is also quick.",
                        "proposed_text": "The system is fast and responsive.",
                    }
                ],
            }
        )
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        captured_bodies.append(body)
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks([broken_payload]))
        return httpx.Response(200, json=completion_response(json.dumps(sample_envelope())))

    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    events = parse_sse(response.text)
    names = event_names(events)
    assert names[0] == "meta"
    assert "status" in names
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert names[-1] == "done"
    assert "".join(data["text"] for name, data in events if name == "delta").strip() == "Here is a revision."
    assert events[-1][1]["repaired"] is True
    assert events[-1][1]["proposals_count"] == 1

    assert len(captured_bodies) == 2
    assert captured_bodies[0]["stream"] is True
    repair_body = captured_bodies[1]
    assert repair_body["model"] == "test-model"
    assert repair_body.get("stream", False) is False
    repair_system = repair_body["messages"][0]["content"]
    assert "Return ONLY one valid JSON object" in repair_system
    repair_user = repair_body["messages"][-1]["content"]
    assert "Validation error:" in repair_user
    assert "rationale" in repair_user
    assert "Here is a revision." in repair_user


def test_edit_without_delimiter_is_structured_by_repair_call() -> None:
    calls: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks(["I would tighten this sentence."]))
        return httpx.Response(200, json=completion_response(json.dumps(sample_envelope())))

    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    events = parse_sse(response.text)
    names = event_names(events)
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert events[-1][1]["repaired"] is True
    assert "".join(data["text"] for name, data in events if name == "delta").strip() == "I would tighten this sentence."
    assert len(calls) == 2
    assert "did not include the required" in calls[1]["messages"][-1]["content"]


def test_failed_repair_warns_once_and_returns_done() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks(["Here is my advice.\n<<<EDIT_PROPOSALS>>>\n{not json"]))
        return httpx.Response(200, json=completion_response("still not json"))

    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=make_payload(messages=[{"role": "user", "content": "Hello from the test."}], quick_action=None))

    events = parse_sse(response.text)
    names = event_names(events)
    warnings = [data for name, data in events if name == "warning"]
    assert len(warnings) == 1
    assert warnings[0]["code"] == "invalid_proposal"
    assert "proposal" not in names
    assert names[-1] == "done"
    done = events[-1][1]
    assert done["repaired"] is False
    assert done["proposals_count"] == 0
    assert "".join(data["text"] for name, data in events if name == "delta").strip() == "Here is my advice."


def test_retries_retryable_status_then_streams_success() -> None:
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(
                503,
                json={"error": {"message": "Upstream overloaded", "type": "server_error", "code": "upstream_unavailable"}},
            )
        return sse_response(openai_sse_chunks(["Recovered after retry."]))

    settings = make_settings(API_MAX_RETRIES="1", API_RETRY_BACKOFF_SECONDS="0")
    with run_app(settings, handler) as client:
        response = client.post("/v1/chat", json=make_payload(messages=[{"role": "user", "content": "Hello from the test."}], quick_action=None))

    events = parse_sse(response.text)
    assert event_names(events)[-1] == "done"
    assert "error" not in event_names(events)
    assert "".join(data["text"] for name, data in events if name == "delta") == "Recovered after retry."
    assert len(calls) == 2


def test_retry_exhaustion_emits_error_event_and_redacts_key() -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            429,
            json={"error": {"message": f"Rate limited for {SECRET}", "type": "rate_limit_error", "code": "rate_limit_error"}},
        )

    settings = make_settings(API_MAX_RETRIES="1", API_RETRY_BACKOFF_SECONDS="0")
    with run_app(settings, handler) as client:
        response = client.post("/v1/chat", json=make_payload(messages=[{"role": "user", "content": "Hello from the test."}], quick_action=None))

    assert response.status_code == 200
    assert SECRET not in response.text
    assert "[REDACTED]" in response.text
    events = parse_sse(response.text)
    names = event_names(events)
    assert names == ["meta", "error"]
    error = events[1][1]
    assert error["code"] == "rate_limit_error"
    assert error["retryable"] is True
    assert error["upstream_status"] == 429
    assert calls == 2


def test_authentication_failure_is_not_retried_and_hides_upstream_detail() -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, json={"error": {"message": f"bad key {SECRET}", "type": "authentication_error"}})

    settings = make_settings(API_MAX_RETRIES="2", API_RETRY_BACKOFF_SECONDS="0")
    with run_app(settings, handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    assert SECRET not in response.text
    events = parse_sse(response.text)
    error = [data for name, data in events if name == "error"][0]
    assert error["code"] == "authentication_error"
    assert "AI provider rejected the API key" in error["message"]
    assert "Connect API" in error["message"]
    assert error["retryable"] is False
    assert calls == 1


def test_unconfigured_provider_returns_503_json_before_streaming() -> None:
    settings = make_settings(API_BASE_URL="", API_MODEL="", API_KEY="")
    with run_app(settings, lambda request: httpx.Response(500)) as client:
        health = client.get("/health")
        response = client.post("/v1/edit", json=make_payload())

    health_body = health.json()
    assert health_body["provider_configured"] is False
    assert health_body["api_key_configured"] is False
    assert health_body["requires_api_key"] is True
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "not_configured"
    assert "Connect API" in response.json()["detail"]["message"]


def test_cors_is_restricted_to_configured_add_in_origin() -> None:
    settings = make_settings()
    with run_app(settings, lambda request: httpx.Response(500)) as client:
        allowed = client.options(
            "/v1/chat",
            headers={
                "Origin": "https://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, x-word-ai-assist",
            },
        )
        disallowed = client.options(
            "/v1/chat",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        simple = client.get("/health", headers={"Origin": "https://evil.example"})

    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "https://localhost:3000"
    assert "x-word-ai-assist" in allowed.headers.get("access-control-allow-headers", "").lower()
    assert "access-control-allow-origin" not in disallowed.headers
    assert "access-control-allow-origin" not in simple.headers


def test_request_validation_rejects_non_user_last_turn_extra_fields_and_bad_session_id() -> None:
    settings = make_settings()
    with run_app(settings, lambda request: httpx.Response(500)) as client:
        last_assistant = make_payload(messages=[{"role": "assistant", "content": "hi"}])
        bad_session = make_payload(session_id="line\nbreak")
        extra_context = make_payload()
        extra_context["context"]["surprise"] = True

        for payload in (last_assistant, bad_session, extra_context):
            response = client.post("/v1/chat", json=payload)
            assert response.status_code == 422, response.text


def test_settings_reject_wildcard_origins() -> None:
    with pytest.raises(ValueError):
        make_settings(ALLOWED_ORIGINS="*")


def test_full_document_context_meta_is_reported_in_meta_event() -> None:
    from helpers import make_chunk

    context = {
        "scope": "full_document",
        "document_title": "Large Report",
        "selection": "",
        "selection_chars": 0,
        "context_fallback": "full_document",
        "cursor_paragraph": "",
        "preceding_paragraphs": [],
        "following_paragraphs": [],
        "total_paragraphs": 200,
        "total_chars": 100000,
        "outline": [entry.model_dump(mode="json") for entry in make_outline(3)],
        "chunks": [
            make_chunk(i, f"Report section {i}. " + ("General background material. " * 30)).model_dump(mode="json")
            for i in range(40)
        ],
        "truncated": False,
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        return sse_response(openai_sse_chunks(["Summary complete."]))

    settings = make_settings(MAX_CONTEXT_CHARS="7000")
    with run_app(settings, handler) as client:
        response = client.post(
            "/v1/chat",
            json=make_payload(
                messages=[{"role": "user", "content": "Summarize the report."}],
                context=context,
                quick_action=None,
            ),
        )

    events = parse_sse(response.text)
    meta = events[0][1]
    assert meta["context"]["scope"] == "full_document"
    assert meta["context"]["chunks_total"] == 40
    assert 0 < meta["context"]["chunks_used"] < 40
    assert meta["context"]["truncated"] is True
    assert meta["context"]["included_chars"] <= 7000
    assert event_names(events)[-1] == "done"


def _provider_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "provider": "Example AI",
        "base_url": "https://api.example.test/v1",
        "model": "provider-model",
        "protocol": "chat",
        "api_key": "provider-secret-key-123456",
    }
    base.update(overrides)
    return base


def _clear_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("API_PROVIDER", "API_BASE_URL", "API_MODEL", "API_PROTOCOL", "API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_provider_config_saves_hot_swaps_and_never_echoes_key(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_provider_env(monkeypatch)
    secret = "provider-secret-key-123456"
    env_file = tmp_path / ".env"
    env_file.write_text("API_MAX_TOKENS=1024\nCUSTOM_SETTING=keep-me\n", encoding="utf-8")
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        captured["body"] = json.loads((await request.aread()).decode("utf-8"))
        return sse_response(openai_sse_chunks(["Configured and responding."]))

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""),
        transport=httpx.MockTransport(handler),
        env_path=env_file,
    )
    headers = {"X-Word-AI-Assist": "1"}

    with TestClient(app) as client:
        health_before = client.get("/health").json()
        assert health_before["provider_configured"] is False
        assert health_before["api_key_configured"] is False

        without_header = client.post("/v1/config/provider", json=_provider_payload())
        assert without_header.status_code == 400
        assert without_header.json()["detail"]["code"] == "invalid_request"
        assert secret not in without_header.text

        remote_http = client.post(
            "/v1/config/provider",
            headers=headers,
            json=_provider_payload(base_url="http://api.example.test/v1"),
        )
        assert remote_http.status_code == 422
        assert remote_http.json()["detail"]["code"] == "invalid_provider_config"
        assert "https://" in remote_http.json()["detail"]["message"]
        assert secret not in remote_http.text

        invalid_key = client.post(
            "/v1/config/provider",
            headers=headers,
            json=_provider_payload(api_key="zzz"),
        )
        assert invalid_key.status_code == 422
        assert invalid_key.json()["detail"]["code"] == "invalid_provider_config"
        assert "zzz" not in invalid_key.text
        assert client.get("/health").json()["provider_configured"] is False
        assert "API_KEY=" not in env_file.read_text(encoding="utf-8")

        saved = client.post(
            "/v1/config/provider",
            headers=headers,
            json=_provider_payload(base_url="https://api.example.test/v1/"),
        )
        assert saved.status_code == 200
        saved_body = saved.json()
        assert saved_body["provider_configured"] is True
        assert saved_body["api_key_configured"] is True
        assert saved_body["requires_api_key"] is True
        assert saved_body["provider"] == "Example AI"
        assert saved_body["protocol"] == "chat"
        assert saved_body["model"] == "provider-model"
        assert saved_body["base_url"] == "https://api.example.test/v1"
        assert saved_body["key_storage"] == "env"
        assert "plaintext proxy/.env" in saved_body["warning"]
        assert secret not in saved.text

        env_content = env_file.read_text(encoding="utf-8")
        assert "API_PROVIDER=Example AI" in env_content
        assert "API_BASE_URL=https://api.example.test/v1" in env_content
        assert "API_MODEL=provider-model" in env_content
        assert "API_PROTOCOL=chat" in env_content
        assert f"API_KEY={secret}" in env_content
        assert "API_MAX_TOKENS=1024" in env_content
        assert "CUSTOM_SETTING=keep-me" in env_content

        health_after = client.get("/health").json()
        assert health_after["provider_configured"] is True
        assert health_after["api_key_configured"] is True
        assert health_after["requires_api_key"] is True
        assert health_after["provider"] == "Example AI"
        assert health_after["model"] == "provider-model"
        assert health_after["protocol"] == "chat"
        assert health_after["upstream_base_url"] == "https://api.example.test/v1"
        assert secret not in json.dumps(health_after)

        chat = client.post("/v1/chat", json=make_payload(messages=[{"role": "user", "content": "Hello from the test."}], quick_action=None))
        assert chat.status_code == 200
        events = parse_sse(chat.text)
        assert event_names(events)[-1] == "done"
        assert "".join(data["text"] for name, data in events if name == "delta") == "Configured and responding."
        assert secret not in chat.text

    assert captured["path"] == "/v1/chat/completions"
    assert captured["headers"]["authorization"] == f"Bearer {secret}"
    assert "x-api-key" not in captured["headers"]
    assert captured["headers"]["session-id"] == "session-001"
    assert captured["body"]["model"] == "provider-model"


def test_trace_logger_records_redacted_metadata_and_error_request_ids() -> None:
    import logging

    class ListHandler(logging.Handler):
        def __init__(self) -> None:
            super().__init__()
            self.messages: list[str] = []

        def emit(self, record: logging.LogRecord) -> None:
            self.messages.append(record.getMessage())

    trace_logger = logging.getLogger("word_assist.trace")
    handler = ListHandler()
    previous_level = trace_logger.level
    previous_propagate = trace_logger.propagate
    trace_logger.addHandler(handler)
    trace_logger.setLevel(logging.INFO)
    trace_logger.propagate = False

    envelope = sample_envelope()
    calls = {"count": 0}

    async def success_handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return sse_response(
            openai_sse_chunks(
                ["Tighter version.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(envelope)]
            )
        )

    async def failure_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    try:
        with TestClient(create_app(make_settings(), transport=httpx.MockTransport(success_handler))) as client:
            response = client.post("/v1/edit", json=make_payload())
        events = parse_sse(response.text)
        request_id = events[0][1]["request_id"]
        assert "proposal" in event_names(events)

        with TestClient(create_app(make_settings(), transport=httpx.MockTransport(failure_handler))) as client:
            failed = client.post("/v1/edit", json=make_payload())
        failed_events = parse_sse(failed.text)
        assert failed_events[-1][0] == "error"
        failed_request_id = failed_events[-1][1]["request_id"]
        assert failed_request_id and failed_request_id != request_id
    finally:
        trace_logger.removeHandler(handler)
        trace_logger.setLevel(previous_level)
        trace_logger.propagate = previous_propagate

    assert len(handler.messages) == 2
    success = json.loads(handler.messages[0])
    failure = json.loads(handler.messages[1])

    assert success["request_id"] == request_id
    assert success["kind"] == "edit"
    assert success["completed"] is True
    assert success["proposal_count"] == 1
    assert success["proposal_scopes"] == ["selection"]
    assert success["error"] is None
    assert "proposal_text_lengths" in success
    serialized_success = json.dumps(success, ensure_ascii=False)
    assert SECRET not in serialized_success
    assert envelope["proposals"][0]["proposed_text"] not in serialized_success
    assert envelope["proposals"][0]["original_excerpt"] not in serialized_success

    assert failure["request_id"] == failed_request_id
    assert failure["completed"] is False
    assert failure["error"]["code"] == "authentication_error"
    assert failure["error"]["status"] == 401
    assert SECRET not in json.dumps(failure, ensure_ascii=False)
    assert calls["count"] == 1


def test_provider_context_length_error_is_actionable() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "This model's maximum context length is 8192 tokens, but the messages resulted in 9000 tokens.",
                    "code": "context_length_exceeded",
                }
            },
        )

    settings = make_settings()
    with TestClient(create_app(settings, transport=httpx.MockTransport(handler))) as client:
        response = client.post("/v1/edit", json=make_payload())
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["meta", "error"]
    error = events[-1][1]
    assert error["code"] == "context_length_exceeded"
    assert "context window" in error["message"].lower()
    assert "API_CONTEXT_WINDOW_TOKENS" in error["message"]
    assert "maximum context length is 8192" in error["message"]
    assert SECRET not in response.text


def test_context_window_token_budget_trims_prepared_context() -> None:
    long_selection = "background context word " * 800
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        captured["messages"] = body["messages"]
        return sse_response(openai_sse_chunks(["Short summary."]))

    context = {
        "scope": "selection",
        "document_title": "Long draft",
        "selection": long_selection,
        "selection_chars": len(long_selection),
        "context_fallback": "none",
        "cursor_paragraph": long_selection,
        "preceding_paragraphs": [],
        "following_paragraphs": [],
        "total_paragraphs": 1,
        "total_chars": len(long_selection),
        "outline": [],
        "chunks": [],
        "truncated": False,
    }
    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
        context=context,
    )
    settings = make_settings(API_CONTEXT_WINDOW_TOKENS="400")
    with TestClient(create_app(settings, transport=httpx.MockTransport(handler))) as client:
        response = client.post("/v1/chat", json=payload)
    events = parse_sse(response.text)
    meta = events[0][1]
    assert meta["context"]["truncated"] is True
    assert meta["context"]["estimated_tokens"] <= 400
    assert meta["context"]["max_context_tokens"] == 400
    assert "background context word" in captured["messages"][-1]["content"]
    assert len(captured["messages"][-1]["content"]) < len(long_selection)


def test_provider_base_url_query_string_is_preserved_on_requests() -> None:
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return sse_response(openai_sse_chunks(["Azure-style response."]))

    settings = make_settings(
        API_BASE_URL="https://example.openai.azure.com/openai/deployments/demo?api-version=2024-10-21",
        API_MODEL="demo-model",
        API_KEY="azure-test-key-123456",
        API_PROTOCOL="chat",
    )
    with TestClient(create_app(settings, transport=httpx.MockTransport(handler))) as client:
        response = client.post(
            "/v1/edit",
            json=make_payload(messages=[{"role": "user", "content": "Tighten this."}]),
        )
    events = parse_sse(response.text)
    assert event_names(events)[-1] == "done"
    assert captured["url"] == (
        "https://example.openai.azure.com/openai/deployments/demo/chat/completions"
        "?api-version=2024-10-21"
    )


def test_provider_redirect_and_non_sse_responses_are_actionable() -> None:
    headers = {"X-Word-AI-Assist": "1"}
    secret = "redirect-test-secret-123456"
    settings = make_settings(API_BASE_URL="https://provider.example.test/v1", API_MODEL="test-model", API_KEY=secret)

    async def redirect_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(307, headers={"location": "https://other.example.test/v2/chat/completions"})

    with TestClient(create_app(settings, transport=httpx.MockTransport(redirect_handler))) as client:
        response = client.post("/v1/edit", json=make_payload())
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["meta", "error"]
    error = events[-1][1]
    assert error["code"] == "upstream_redirect"
    assert "redirect" in error["message"].lower()
    assert "credentials" in error["message"].lower()
    assert "done" not in event_names(events)

    async def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>login</html>")

    with TestClient(create_app(settings, transport=httpx.MockTransport(html_handler))) as client:
        response = client.post("/v1/edit", json=make_payload())
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["meta", "error"]
    error = events[-1][1]
    assert error["code"] == "invalid_upstream_content_type"
    assert "text/html" in error["message"]
    assert "event stream" in error["message"]

    calls: list[dict[str, Any]] = []
    envelope = sample_envelope()
    full_non_sse_response = (
        "Tighter version.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(envelope)
    )

    async def json_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        return httpx.Response(200, json=completion_response(full_non_sse_response))

    with TestClient(create_app(settings, transport=httpx.MockTransport(json_handler))) as client:
        response = client.post("/v1/edit", json=make_payload())
    events = parse_sse(response.text)
    names = event_names(events)
    assert len(calls) == 1
    assert "delta" in names
    assert "proposal" in names
    assert "warning" not in names
    assert names[-1] == "done"
    assert events[-1][1]["repaired"] is False
    assert secret not in response.text


def test_provider_connection_test_endpoint_reports_success_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_provider_env(monkeypatch)
    secret = "connection-test-secret-123456"
    captured: dict[str, Any] = {}
    mode = {"fail": False}

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        captured["body"] = body
        if mode["fail"]:
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        return httpx.Response(200, json=completion_response("OK"))

    settings = make_settings(
        API_BASE_URL="https://provider.example.test/v1",
        API_MODEL="test-model",
        API_KEY=secret,
        API_PROTOCOL="chat",
    )
    headers = {"X-Word-AI-Assist": "1"}
    with TestClient(create_app(settings, transport=httpx.MockTransport(handler))) as client:
        missing_header = client.post("/v1/config/test")
        assert missing_header.status_code == 400
        assert missing_header.json()["detail"]["code"] == "invalid_request"

        ok = client.post("/v1/config/test", headers=headers)
        assert ok.status_code == 200
        payload = ok.json()
        assert payload["ok"] is True
        assert payload["provider"] == "Test Provider"
        assert payload["model"] == "test-model"
        assert "success" in payload["message"].lower()
        assert secret not in ok.text
        assert isinstance(payload["latency_ms"], int)

        assert captured["body"]["stream"] is False
        assert captured["body"]["max_tokens"] == 32
        assert captured["headers"]["authorization"] == f"Bearer {secret}"
        assert captured["headers"]["session-id"].startswith("connection-test-")

        mode["fail"] = True
        failed = client.post("/v1/config/test", headers=headers)
        assert failed.status_code == 200
        failed_payload = failed.json()
        assert failed_payload["ok"] is False
        assert failed_payload["code"] == "authentication_error"
        assert failed_payload["upstream_status"] == 401
        assert "rejected the API key" in failed_payload["message"]
        assert secret not in failed.text

    unconfigured = create_app(make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""), transport=httpx.MockTransport(handler))
    with TestClient(unconfigured) as client:
        response = client.post("/v1/config/test", headers=headers)
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "not_configured"


def test_provider_config_keeps_existing_key_for_same_remote_base_url(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_provider_env(monkeypatch)
    secret = "existing-provider-key-123456"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads((await request.aread()).decode("utf-8"))
        return sse_response(openai_sse_chunks(["Kept key works."]))

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""),
        transport=httpx.MockTransport(handler),
        env_path=tmp_path / ".env",
    )
    headers = {"X-Word-AI-Assist": "1"}
    first = _provider_payload(api_key=secret)
    same_base_blank_key = _provider_payload(
        model="provider-model-v2",
        api_key="",
        keep_existing_key=True,
    )
    different_base_blank_key = _provider_payload(
        base_url="https://other.example.test/v1",
        api_key="",
        keep_existing_key=True,
    )
    same_base_without_flag = _provider_payload(api_key="")

    with TestClient(app) as client:
        saved = client.post("/v1/config/provider", headers=headers, json=first)
        assert saved.status_code == 200
        assert secret not in saved.text

        missing_flag = client.post("/v1/config/provider", headers=headers, json=same_base_without_flag)
        assert missing_flag.status_code == 422
        assert "API key is required" in missing_flag.json()["detail"]["message"]

        moved = client.post("/v1/config/provider", headers=headers, json=different_base_blank_key)
        assert moved.status_code == 422
        assert "base URL changed" in moved.json()["detail"]["message"]

        kept = client.post("/v1/config/provider", headers=headers, json=same_base_blank_key)
        assert kept.status_code == 200
        assert kept.json()["api_key_configured"] is True
        assert kept.json()["model"] == "provider-model-v2"
        assert secret not in kept.text

        health = client.get("/health").json()
        assert health["provider_configured"] is True
        assert health["api_key_configured"] is True
        assert health["model"] == "provider-model-v2"

        chat = client.post(
            "/v1/chat",
            json=make_payload(messages=[{"role": "user", "content": "Hello again."}], quick_action=None),
        )
        assert chat.status_code == 200
        assert "done" in event_names(parse_sse(chat.text))

    assert captured["authorization"] == f"Bearer {secret}"
    assert captured["body"]["model"] == "provider-model-v2"
    env_content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert f"API_KEY={secret}" in env_content
    assert "API_MODEL=provider-model-v2" in env_content


def test_provider_config_accepts_local_keyless_server(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_provider_env(monkeypatch)
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        captured["body"] = json.loads((await request.aread()).decode("utf-8"))
        return sse_response(openai_sse_chunks(["Local response."]))

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""),
        transport=httpx.MockTransport(handler),
        env_path=tmp_path / ".env",
    )
    config = {
        "provider": "Ollama (local)",
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.2",
        "protocol": "chat",
        "api_key": "",
    }
    with TestClient(app) as client:
        saved = client.post("/v1/config/provider", headers={"X-Word-AI-Assist": "1"}, json=config)
        assert saved.status_code == 200
        assert saved.json()["provider_configured"] is True
        assert saved.json()["api_key_configured"] is False
        assert saved.json()["requires_api_key"] is False
        assert saved.json()["base_url"] == "http://localhost:11434/v1"

        health = client.get("/health").json()
        assert health["provider_configured"] is True
        assert health["api_key_configured"] is False
        assert health["requires_api_key"] is False

        chat = client.post("/v1/chat", json=make_payload(messages=[{"role": "user", "content": "Hello from the test."}], quick_action=None))
        assert chat.status_code == 200
        assert event_names(parse_sse(chat.text))[-1] == "done"

    assert "authorization" not in captured["headers"]
    assert "x-api-key" not in captured["headers"]
    assert captured["body"]["model"] == "llama3.2"


def test_provider_config_supports_anthropic_compatible_messages(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_provider_env(monkeypatch)
    secret = "anthropic-secret-key-123456"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        captured["body"] = json.loads((await request.aread()).decode("utf-8"))
        return sse_response(anthropic_sse_chunks(["Hello from Messages."]))

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""),
        transport=httpx.MockTransport(handler),
        env_path=tmp_path / ".env",
    )
    config = _provider_payload(
        provider="Anthropic-compatible",
        base_url="https://anthropic.example.test/v1/messages/",
        model="claude-test-model",
        protocol="messages",
        api_key=secret,
    )
    with TestClient(app) as client:
        saved = client.post("/v1/config/provider", headers={"X-Word-AI-Assist": "1"}, json=config)
        assert saved.status_code == 200
        assert saved.json()["protocol"] == "messages"
        assert saved.json()["base_url"] == "https://anthropic.example.test/v1"

        chat = client.post("/v1/chat", json=make_payload(messages=[{"role": "user", "content": "Hello from the test."}], quick_action=None))
        assert chat.status_code == 200
        assert "".join(data["text"] for name, data in parse_sse(chat.text) if name == "delta") == "Hello from Messages."

    assert captured["path"] == "/v1/messages"
    assert captured["headers"]["x-api-key"] == secret
    assert "authorization" not in captured["headers"]
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert captured["body"]["model"] == "claude-test-model"


def test_provider_config_warns_when_os_env_override_is_present(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("API_KEY", "existing-os-key-12345")
    secret = "provider-ui-saved-key-123456"

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY="existing-os-key-12345"),
        transport=httpx.MockTransport(handler),
        env_path=tmp_path / ".env",
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/config/provider",
            headers={"X-Word-AI-Assist": "1"},
            json=_provider_payload(api_key=secret),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["provider_configured"] is True
    assert body["api_key_configured"] is True
    assert "take precedence" in body["warning"]
    assert secret not in response.text
    assert "existing-os-key-12345" not in response.text


def test_provider_config_save_failure_keeps_provider_unconfigured(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_provider_env(monkeypatch)
    secret = "provider-failed-save-key-123456"
    unwritable_target = tmp_path / "env-is-a-directory"
    unwritable_target.mkdir()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""),
        transport=httpx.MockTransport(handler),
        env_path=unwritable_target,
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/config/provider",
            headers={"X-Word-AI-Assist": "1"},
            json=_provider_payload(api_key=secret),
        )
        health = client.get("/health").json()

    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "provider_save_failed"
    assert secret not in response.text
    assert health["provider_configured"] is False
    assert health["api_key_configured"] is False


def test_provider_config_fails_closed_without_keyring_or_explicit_env_opt_in(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_provider_env(monkeypatch)
    monkeypatch.delenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", raising=False)
    secret = "provider-fail-closed-key-123456"
    env_file = tmp_path / ".env"

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    app = create_app(
        make_settings(API_BASE_URL="", API_MODEL="", API_KEY=""),
        transport=httpx.MockTransport(handler),
        env_path=env_file,
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/config/provider",
            headers={"X-Word-AI-Assist": "1"},
            json=_provider_payload(api_key=secret),
        )
        health = client.get("/health").json()

    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "provider_save_failed"
    assert "WORD_AI_ASSIST_ALLOW_ENV_KEY" in response.json()["detail"]["message"]
    assert secret not in response.text
    assert not env_file.exists() or "API_KEY=" not in env_file.read_text(encoding="utf-8")
    assert health["provider_configured"] is False


def test_freeform_edit_command_forces_proposal_through_repair() -> None:
    calls: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks(["Here is a more formal version."]))
        return httpx.Response(200, json=completion_response(json.dumps(sample_envelope())))

    payload = make_payload(
        messages=[{"role": "user", "content": "Rewrite this sentence to be more formal."}],
        quick_action=None,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    names = event_names(events)
    assert events[0][1]["edit_required"] is True
    assert "status" in names
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert names[-1] == "done"
    assert events[-1][1]["repaired"] is True
    assert "".join(data["text"] for name, data in events if name == "delta").strip() == "Here is a more formal version."
    assert len(calls) == 2
    assert calls[0]["stream"] is True
    assert "THIS REQUEST IS AN EDIT REQUEST" in calls[0]["messages"][0]["content"]
    assert calls[1].get("stream", False) is False
    assert "did not include the required" in calls[1]["messages"][-1]["content"]


def test_freeform_question_stays_conversational_without_repair() -> None:
    calls: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        return sse_response(openai_sse_chunks(["It explains the calibration method."]))

    payload = make_payload(
        messages=[{"role": "user", "content": "What does this paragraph mean?"}],
        quick_action=None,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    names = event_names(events)
    assert events[0][1]["edit_required"] is False
    assert names.count("proposal") == 0
    assert "status" not in names
    assert "warning" not in names
    assert names[-1] == "done"
    assert len(calls) == 1
    assert "THIS REQUEST MAY BE A CONVERSATION TURN OR A DOCUMENT COMMAND" in calls[0]["messages"][0]["content"]


def test_grounding_failure_triggers_repair_then_emits_exact_proposal() -> None:
    calls: list[dict[str, Any]] = []
    bad_envelope = {
        "summary": "Tightened.",
        "proposals": [
            {
                "target_scope": "selection",
                "original_excerpt": "The system is fast.",
                "proposed_text": "The system is quick.",
                "rationale": "Tighter.",
                "mode_hint": "track_changes",
            }
        ],
    }
    first_text = (
        "Here is a tighter version.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(bad_envelope)
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks([first_text]))
        return httpx.Response(200, json=completion_response(json.dumps(sample_envelope())))

    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    events = parse_sse(response.text)
    names = event_names(events)
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert events[-1][1]["repaired"] is True
    proposal = next(data for name, data in events if name == "proposal")
    assert proposal["original_excerpt"] == "The system is very fast and it is also quick."
    assert len(calls) == 2
    repair_prompt = calls[1]["messages"][-1]["content"]
    assert "Grounding validation failed" in repair_prompt
    assert "must match the selected text exactly" in repair_prompt


def test_grounding_failure_after_repair_warns_and_emits_no_proposal() -> None:
    bad_envelope = {
        "summary": "Tightened.",
        "proposals": [
            {
                "target_scope": "selection",
                "original_excerpt": "The system is fast.",
                "proposed_text": "The system is quick.",
                "rationale": "Tighter.",
                "mode_hint": "track_changes",
            }
        ],
    }
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads((await request.aread()).decode("utf-8"))
        if body.get("stream") is True:
            return sse_response(
                openai_sse_chunks(["Tighter version.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(bad_envelope)])
            )
        return httpx.Response(200, json=completion_response(json.dumps(bad_envelope)))

    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    events = parse_sse(response.text)
    names = event_names(events)
    warnings = [data for name, data in events if name == "warning"]
    assert warnings and warnings[0]["code"] == "invalid_proposal"
    assert "proposal" not in names
    assert names[-1] == "done"
    assert events[-1][1]["proposals_count"] == 0
    assert calls == 2


def test_freeform_write_request_on_empty_document_creates_insertion_proposal() -> None:
    calls: list[dict[str, Any]] = []
    draft = (
        "Dear [Manager Name],\n\n"
        "I am writing to request two days of annual leave on [Start Date] and [End Date].\n\n"
        "Sincerely,\n[Your Name]"
    )
    insert_envelope = {
        "summary": "Drafted a leave request letter.",
        "proposals": [
            {
                "target_scope": "insert_at_end",
                "original_excerpt": "",
                "proposed_text": draft,
                "rationale": "Creates the requested letter in the empty document with placeholders for unknown details.",
                "mode_hint": "track_changes",
            }
        ],
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks(["Here is a complete draft you can use."]))
        return httpx.Response(200, json=completion_response(json.dumps(insert_envelope)))

    empty_context = {
        "scope": "full_document",
        "document_title": "Document1",
        "selection": "",
        "selection_chars": 0,
        "context_fallback": "full_document",
        "cursor_paragraph": "",
        "preceding_paragraphs": [],
        "following_paragraphs": [],
        "total_paragraphs": 1,
        "total_chars": 0,
        "outline": [],
        "chunks": [],
        "truncated": False,
    }
    payload = make_payload(
        messages=[{"role": "user", "content": "Write a short leave letter for two days."}],
        quick_action=None,
        context=empty_context,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    names = event_names(events)
    assert events[0][1]["edit_required"] is True
    assert "status" in names
    assert names.count("proposal") == 1
    assert "warning" not in names
    assert names[-1] == "done"
    assert events[-1][1]["repaired"] is True

    proposal = next(data for name, data in events if name == "proposal")
    assert proposal["target_scope"] == "insert_at_end"
    assert proposal["original_excerpt"] == ""
    assert proposal["proposed_text"] == draft
    assert proposal["mode_hint"] == "track_changes"

    assert len(calls) == 2
    assert "THIS REQUEST IS AN EDIT REQUEST" in calls[0]["messages"][0]["content"]
    assert "insert_at_end" in calls[0]["messages"][0]["content"]
    assert "did not include the required" in calls[1]["messages"][-1]["content"]
    assert "insert_at_end" in calls[1]["messages"][0]["content"]


def test_add_at_selection_repairs_misplaced_insert_at_end_to_grounded_insert_after() -> None:
    calls: list[dict[str, Any]] = []
    selection = "The results were good."
    bad_envelope = {
        "summary": "Added a sentence.",
        "proposals": [
            {
                "target_scope": "insert_at_end",
                "original_excerpt": "",
                "proposed_text": " The improvement was consistent across all trials.",
                "rationale": "Adds the requested sentence.",
                "mode_hint": "track_changes",
            }
        ],
    }
    good_envelope = {
        "summary": "Added a sentence after the selection.",
        "proposals": [
            {
                "target_scope": "insert_after",
                "original_excerpt": selection,
                "proposed_text": " The improvement was consistent across all trials.",
                "rationale": "Places the new sentence immediately after the selected sentence.",
                "mode_hint": "track_changes",
            }
        ],
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        if body.get("stream") is True:
            return sse_response(
                openai_sse_chunks(["I added a sentence after the selection.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(bad_envelope)])
            )
        return httpx.Response(200, json=completion_response(json.dumps(good_envelope)))

    context = {
        "scope": "selection",
        "document_title": "Draft",
        "selection": selection,
        "selection_chars": len(selection),
        "context_fallback": "none",
        "cursor_paragraph": selection,
        "preceding_paragraphs": [],
        "following_paragraphs": [],
        "total_paragraphs": 2,
        "total_chars": 120,
        "outline": [],
        "chunks": [],
        "truncated": False,
    }
    payload = make_payload(
        messages=[{"role": "user", "content": "Add generated text at the selection."}],
        quick_action=None,
        context=context,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    names = event_names(events)
    assert events[0][1]["edit_required"] is True
    assert "warning" not in names
    assert names.count("proposal") == 1
    assert names[-1] == "done"
    assert events[-1][1]["repaired"] is True

    proposal = next(data for name, data in events if name == "proposal")
    assert proposal["target_scope"] == "insert_after"
    assert proposal["original_excerpt"] == selection
    assert proposal["proposed_text"] == " The improvement was consistent across all trials."

    assert len(calls) == 2
    repair_user = calls[1]["messages"][-1]["content"]
    assert "<user_request>" in repair_user
    assert "Add generated text at the selection." in repair_user
    assert "insert_at_end" in repair_user
    assert "insert_after" in calls[0]["messages"][0]["content"]
    assert "<original_proposals>" in repair_user
    assert "insert_at_end" in repair_user


def test_repair_receives_original_json_payload_including_valid_proposed_text() -> None:
    calls: list[dict[str, Any]] = []
    text = "The results were good."
    bad_envelope = {
        "summary": "Added a sentence.",
        "proposals": [
            {
                "target_scope": "insert_after",
                "original_excerpt": "UNIQUE_WRONG_ANCHOR_TEXT",
                "proposed_text": "UNIQUE_PROPOSED_SENTENCE",
                "rationale": "Adds the requested sentence.",
                "mode_hint": "track_changes",
            }
        ],
    }
    good_envelope = {
        "summary": "Added a sentence.",
        "proposals": [
            {
                "target_scope": "insert_after",
                "original_excerpt": text,
                "proposed_text": " UNIQUE_PROPOSED_SENTENCE",
                "rationale": "Adds the requested sentence.",
                "mode_hint": "track_changes",
            }
        ],
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        calls.append(body)
        if body.get("stream") is True:
            return sse_response(
                openai_sse_chunks(["I added it.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(bad_envelope)])
            )
        return httpx.Response(200, json=completion_response(json.dumps(good_envelope)))

    context = {
        "scope": "selection",
        "document_title": "Draft",
        "selection": text,
        "selection_chars": len(text),
        "context_fallback": "none",
        "cursor_paragraph": text,
        "preceding_paragraphs": [],
        "following_paragraphs": [],
        "total_paragraphs": 2,
        "total_chars": 120,
        "outline": [],
        "chunks": [],
        "truncated": False,
    }
    payload = make_payload(
        messages=[{"role": "user", "content": "Add a sentence after the selection."}],
        quick_action=None,
        context=context,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert "proposal" in event_names(events)
    assert len(calls) == 2
    repair_body = calls[1]["messages"][-1]["content"]
    assert "<original_proposals>" in repair_body
    assert "UNIQUE_WRONG_ANCHOR_TEXT" in repair_body
    assert "UNIQUE_PROPOSED_SENTENCE" in repair_body
    assert "proposals[0].original_excerpt" in repair_body


@pytest.mark.parametrize(
    ("protocol", "response_body", "expected_finish"),
    [
        (
            "chat",
            {"choices": [{"message": {"role": "assistant", "content": "Partial answer."}, "finish_reason": "length"}]},
            "length",
        ),
        (
            "messages",
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "text", "text": "Partial answer."}],
                "stop_reason": "max_tokens",
            },
            "max_tokens",
        ),
    ],
)
def test_non_sse_json_finish_reasons_are_propagated_and_warn(
    protocol: str, response_body: dict[str, Any], expected_finish: str
) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/json"}, json=response_body)

    payload = make_payload(messages=[{"role": "user", "content": "Summarize this."}], quick_action=None)
    with run_app(make_settings(API_PROTOCOL=protocol), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    done = next(data for name, data in events if name == "done")
    assert done["finish_reason"] == expected_finish
    assert any(
        name == "warning" and data["code"] == "output_truncated"
        for name, data in events
    )


def test_incomplete_sse_stream_returns_error_instead_of_done() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return sse_response(
            [
                'data: {"choices":[{"index":0,"delta":{"content":"Partial answer."}}]}\n\n',
            ]
        )

    payload = make_payload(messages=[{"role": "user", "content": "Summarize this."}], quick_action=None)
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    names = event_names(events)
    assert names[-1] == "error"
    assert "done" not in names
    error = events[-1][1]
    assert error["code"] == "incomplete_upstream_stream"
    assert "incomplete" in error["message"].lower()


def test_buffered_sse_without_terminal_marker_returns_error() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            content=b'data: {"choices":[{"index":0,"delta":{"content":"Partial answer."}}]}\n\n',
        )

    payload = make_payload(messages=[{"role": "user", "content": "Summarize this."}], quick_action=None)
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert event_names(events)[-1] == "error"
    assert events[-1][1]["code"] == "incomplete_upstream_stream"
    assert "done" not in event_names(events)


def test_anthropic_sse_max_tokens_truncation_emits_warning_and_done_reason() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return sse_response(
            [
                'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":2048}}\n\n',
                'event: message_stop\ndata: {"type":"message_stop"}\n\n',
            ]
        )

    payload = make_payload(messages=[{"role": "user", "content": "Summarize this."}], quick_action=None)
    with run_app(make_settings(API_PROTOCOL="messages"), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    done = next(data for name, data in events if name == "done")
    assert done["finish_reason"] == "max_tokens"
    assert any(
        name == "warning" and data["code"] == "output_truncated"
        for name, data in events
    )


def test_repair_call_retries_with_larger_budget_when_it_hits_output_limit() -> None:
    bodies: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads((await request.aread()).decode("utf-8"))
        bodies.append(body)
        if body.get("stream") is True:
            return sse_response(openai_sse_chunks(["I will fix it."]))
        if body.get("max_tokens") != 16384:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"role": "assistant", "content": ""}, "finish_reason": "length"}
                    ]
                },
            )
        return httpx.Response(200, json=completion_response(json.dumps(sample_envelope())))

    with run_app(make_settings(API_MAX_TOKENS="2048"), handler) as client:
        response = client.post("/v1/edit", json=make_payload())

    events = parse_sse(response.text)
    names = event_names(events)
    assert names[-1] == "done"
    assert names.count("proposal") == 1
    assert events[-1][1]["repaired"] is True
    assert [body.get("stream") for body in bodies] == [True, False, False]
    assert [body["max_tokens"] for body in bodies] == [2048, 2048, 16384]
    assert "warning" not in names
