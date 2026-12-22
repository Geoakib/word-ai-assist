from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from helpers import (
    anthropic_sse_chunks,
    completion_response,
    event_names,
    make_payload,
    make_settings,
    openai_sse_chunks,
    parse_sse,
)


class ChunkedStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[str]) -> None:
        self._chunks = [chunk.encode("utf-8") for chunk in chunks]

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def sse_response(chunks: list[str], *, content_type: str = "text/event-stream") -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": content_type},
        stream=ChunkedStream(chunks),
    )


def run_app(settings, handler):
    return TestClient(create_app(settings, transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize(
    ("protocol", "chunks", "expected_text", "expected_path"),
    [
        ("chat", openai_sse_chunks(["Chat ", "response."]), "Chat response.", "/v1/chat/completions"),
        ("messages", anthropic_sse_chunks(["Messages ", "response."]), "Messages response.", "/v1/messages"),
    ],
)
def test_protocol_success_matrix(
    protocol: str,
    chunks: list[str],
    expected_text: str,
    expected_path: str,
) -> None:
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        return sse_response(chunks)

    settings = make_settings(API_PROTOCOL=protocol, API_BASE_URL="https://provider.example.test/v1")
    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
    )
    with run_app(settings, handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert event_names(events)[-1] == "done"
    assert "".join(data["text"] for name, data in events if name == "delta") == expected_text
    assert captured["path"] == expected_path
    if protocol == "chat":
        assert captured["headers"]["authorization"] == "Bearer test-secret-key-123"
        assert "x-api-key" not in captured["headers"]
    else:
        assert captured["headers"]["x-api-key"] == "test-secret-key-123"
        assert captured["headers"]["anthropic-version"] == "2023-06-01"
        assert "authorization" not in captured["headers"]


def test_non_sse_json_fallback_streams_completion_text() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json=completion_response("Fallback completion text."),
        )

    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert event_names(events) == ["meta", "delta", "done"]
    assert events[1][1]["text"] == "Fallback completion text."


def test_mislabeled_buffered_sse_is_still_parsed() -> None:
    chunks = openai_sse_chunks(["Buffered SSE text."])

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            content="".join(chunks).encode("utf-8"),
        )

    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert event_names(events) == ["meta", "delta", "done"]
    assert events[1][1]["text"] == "Buffered SSE text."


@pytest.mark.parametrize(
    ("scenario", "expected_code"),
    [
        ("redirect", "upstream_redirect"),
        ("html", "invalid_upstream_content_type"),
        ("rate_limit", "rate_limit_exceeded"),
        ("server_error", "http_503"),
    ],
)
def test_provider_failure_matrix_returns_actionable_errors(scenario: str, expected_code: str) -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if scenario == "redirect":
            return httpx.Response(302, headers={"location": "https://other.example.test/v2/chat/completions"})
        if scenario == "html":
            return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>login</html>")
        if scenario == "rate_limit":
            return httpx.Response(
                429,
                headers={"retry-after": "0"},
                json={"error": {"message": "Rate limit reached", "code": "rate_limit_exceeded"}},
            )
        return httpx.Response(503, json={"error": {"message": "Service unavailable"}})

    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["meta", "error"]
    error = events[-1][1]
    assert error["code"] == expected_code
    assert error["request_id"]
    assert response.text.count("test-secret-key-123") == 0
    assert calls == 1


def test_rate_limited_stream_retries_once_before_first_token() -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429,
                headers={"retry-after": "0"},
                json={"error": {"message": "Slow down", "code": "rate_limit_exceeded"}},
            )
        return sse_response(openai_sse_chunks(["Recovered after retry."]))

    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
    )
    settings = make_settings(API_MAX_RETRIES="1", API_RETRY_BACKOFF_SECONDS="0")
    with run_app(settings, handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    assert calls == 2
    assert event_names(events)[-1] == "done"
    assert "".join(data["text"] for name, data in events if name == "delta") == "Recovered after retry."


@pytest.mark.parametrize("protocol", ["chat", "messages"])
def test_model_list_endpoint_uses_candidate_credentials_without_saving(protocol: str) -> None:
    secret = "candidate-model-list-secret-123456"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["headers"] = {key.lower(): value for key, value in request.headers.items()}
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "model-b"},
                    {"id": "model-a"},
                    {"id": "model-a"},
                    {"id": ""},
                    {"name": "model-c"},
                    {"id": "Model-D"},
                ]
            },
        )

    settings = make_settings(
        API_BASE_URL="https://saved.example.test/v1",
        API_MODEL="saved-model",
        API_KEY="saved-secret-key-123456",
        API_PROTOCOL="chat",
    )
    body = {
        "provider": "Candidate",
        "base_url": "https://candidate.example.test/v1/",
        "protocol": protocol,
        "api_key": secret,
    }
    headers = {"X-Word-AI-Assist": "1"}
    app = create_app(settings, transport=httpx.MockTransport(handler))

    with TestClient(app) as client:
        missing_header = client.post("/v1/config/models", json=body)
        assert missing_header.status_code == 400
        assert missing_header.json()["detail"]["code"] == "invalid_request"

        response = client.post("/v1/config/models", headers=headers, json=body)
        assert response.status_code == 200
        payload = response.json()
        assert payload["ok"] is True
        assert payload["models"] == ["model-a", "model-b", "model-c", "Model-D"]
        assert payload["count"] == 4
        assert payload["base_url"] == "https://candidate.example.test/v1"
        assert payload["protocol"] == protocol
        assert payload["provider"] == "Candidate"
        assert secret not in response.text

        health = client.get("/health").json()
        assert health["model"] == "saved-model"
        assert health["upstream_base_url"] == "https://saved.example.test/v1"

    assert captured["method"] == "GET"
    assert captured["path"] == "/v1/models"
    if protocol == "chat":
        assert captured["headers"]["authorization"] == f"Bearer {secret}"
        assert "x-api-key" not in captured["headers"]
    else:
        assert captured["headers"]["x-api-key"] == secret
        assert captured["headers"]["anthropic-version"] == "2023-06-01"
        assert "authorization" not in captured["headers"]


def test_model_list_can_reuse_saved_key_for_same_base_url() -> None:
    secret = "saved-model-list-secret-123456"
    captured: dict[str, Any] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["authorization"] = request.headers.get("authorization")
        return httpx.Response(200, json={"data": [{"id": "saved-model"}, {"id": "saved-model-2"}]})

    settings = make_settings(
        API_BASE_URL="https://saved.example.test/v1",
        API_MODEL="saved-model",
        API_KEY=secret,
        API_PROTOCOL="chat",
    )
    headers = {"X-Word-AI-Assist": "1"}
    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app) as client:
        kept = client.post(
            "/v1/config/models",
            headers=headers,
            json={
                "base_url": "https://saved.example.test/v1/",
                "protocol": "chat",
                "api_key": "",
                "keep_existing_key": True,
            },
        )
        assert kept.status_code == 200
        assert kept.json()["models"] == ["saved-model", "saved-model-2"]
        assert secret not in kept.text

        moved = client.post(
            "/v1/config/models",
            headers=headers,
            json={
                "base_url": "https://other.example.test/v1",
                "protocol": "chat",
                "api_key": "",
                "keep_existing_key": True,
            },
        )
        assert moved.status_code == 422
        assert "base URL changed" in moved.json()["detail"]["message"]

        no_key = client.post(
            "/v1/config/models",
            headers=headers,
            json={"base_url": "https://saved.example.test/v1", "protocol": "chat", "api_key": ""},
        )
        assert no_key.status_code == 422
        assert "API key is required" in no_key.json()["detail"]["message"]

    assert captured["authorization"] == f"Bearer {secret}"


@pytest.mark.parametrize(
    ("scenario", "expected_code", "expected_fragment"),
    [
        ("not_found", "models_unavailable", "Enter the Model ID manually"),
        ("bad_shape", "invalid_upstream_response", "unexpected model-list shape"),
        ("server_error", "http_500", "[REDACTED]"),
    ],
)
def test_model_list_failure_matrix_is_actionable_and_redacted(
    scenario: str,
    expected_code: str,
    expected_fragment: str,
) -> None:
    secret = "candidate-failure-secret-123456"

    async def handler(request: httpx.Request) -> httpx.Response:
        if scenario == "not_found":
            return httpx.Response(404, json={"error": {"message": "not found"}})
        if scenario == "bad_shape":
            return httpx.Response(200, json={"unexpected": []})
        return httpx.Response(500, json={"error": {"message": f"upstream failed for {secret}"}})

    headers = {"X-Word-AI-Assist": "1"}
    app = create_app(make_settings(), transport=httpx.MockTransport(handler))
    with TestClient(app) as client:
        response = client.post(
            "/v1/config/models",
            headers=headers,
            json={
                "base_url": "https://candidate.example.test/v1",
                "protocol": "chat",
                "api_key": secret,
            },
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["models"] == []
    assert payload["code"] == expected_code
    assert expected_fragment in payload["message"]
    assert secret not in response.text


def test_model_list_accepts_legacy_models_array_and_invalid_json() -> None:
    calls = 0

    async def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"id": "local-a"}, "local-b", None, 42]})

    with TestClient(create_app(make_settings(), transport=httpx.MockTransport(ok_handler))) as client:
        ok = client.post(
            "/v1/config/models",
            headers={"X-Word-AI-Assist": "1"},
            json={"base_url": "http://localhost:11434/v1", "protocol": "chat", "api_key": ""},
        )
    assert ok.status_code == 200
    assert ok.json()["models"] == ["local-a", "local-b"]

    async def html_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404, headers={"content-type": "text/html"}, content=b"<html>missing</html>")

    with TestClient(create_app(make_settings(), transport=httpx.MockTransport(html_handler))) as client:
        not_found = client.post(
            "/v1/config/models",
            headers={"X-Word-AI-Assist": "1"},
            json={"base_url": "https://provider.example.test/v1", "protocol": "chat", "api_key": "key-12345678"},
        )
    assert not_found.status_code == 200
    assert not_found.json()["ok"] is False
    assert not_found.json()["code"] == "models_unavailable"
    assert calls == 1


def test_finish_reason_length_is_propagated_to_done_event() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return sse_response(openai_sse_chunks(["Partial answer before truncation."], finish="length"))

    payload = make_payload(
        messages=[{"role": "user", "content": "Summarize this."}],
        quick_action=None,
    )
    with run_app(make_settings(), handler) as client:
        response = client.post("/v1/chat", json=payload)

    events = parse_sse(response.text)
    done = next(data for name, data in events if name == "done")
    assert done["finish_reason"] == "length"
    assert events[-1][0] == "done"
    warnings = [data for name, data in events if name == "warning"]
    assert [warning["code"] for warning in warnings] == ["output_truncated"]
