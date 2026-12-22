from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from helpers import make_settings


def _mock_app(settings=None):
    return create_app(
        settings or make_settings(),
        transport=httpx.MockTransport(lambda request: httpx.Response(500)),
    )


def test_untrusted_host_header_is_rejected_before_routes() -> None:
    with TestClient(_mock_app()) as client:
        evil = client.get("/health", headers={"Host": "evil.example"})
        assert evil.status_code == 400
        assert evil.json()["detail"]["code"] == "invalid_host"

        local = client.get("/health", headers={"Host": "localhost:8787"})
        assert local.status_code == 200
        assert local.json()["status"] == "ok"

        ipv4 = client.get("/health", headers={"Host": "127.0.0.1:8787"})
        assert ipv4.status_code == 200

        ipv6 = client.get("/health", headers={"Host": "[::1]:8787"})
        assert ipv6.status_code == 200


def test_declared_oversized_request_body_returns_413() -> None:
    settings = make_settings(MAX_REQUEST_BODY_BYTES="1024")
    with TestClient(_mock_app(settings)) as client:
        response = client.post(
            "/v1/chat",
            content=b"x" * 2048,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 413
        assert response.json()["detail"]["code"] == "request_too_large"

        small = client.post(
            "/v1/chat",
            content=b"{}",
            headers={"Content-Type": "application/json"},
        )
        assert small.status_code == 422


def test_streamed_oversized_request_body_without_content_length_returns_413() -> None:
    settings = make_settings(MAX_REQUEST_BODY_BYTES="1024")

    def chunks():
        yield b"x" * 700
        yield b"x" * 700

    with TestClient(_mock_app(settings)) as client:
        response = client.post(
            "/v1/chat",
            content=chunks(),
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 413
        assert response.json()["detail"]["code"] == "request_too_large"


def test_non_loopback_bind_requires_explicit_opt_in() -> None:
    with pytest.raises(ValueError, match="loopback"):
        Settings.from_mapping({"PROXY_HOST": "0.0.0.0"})
    with pytest.raises(ValueError, match="loopback"):
        Settings.from_mapping({"PROXY_HOST": "192.168.1.50"})

    settings = Settings.from_mapping(
        {
            "PROXY_HOST": "0.0.0.0",
            "WORD_AI_ASSIST_ALLOW_REMOTE": "on",
            "MAX_REQUEST_BODY_BYTES": "2048",
        }
    )
    assert settings.host == "0.0.0.0"
    assert settings.allow_remote_bind is True
    assert settings.max_request_body_bytes == 2048


def test_request_body_limit_setting_is_range_checked() -> None:
    with pytest.raises(ValueError, match="MAX_REQUEST_BODY_BYTES"):
        Settings.from_mapping({"MAX_REQUEST_BODY_BYTES": "100"})
    with pytest.raises(ValueError, match="MAX_REQUEST_BODY_BYTES"):
        Settings.from_mapping({"MAX_REQUEST_BODY_BYTES": "not-a-number"})


def test_security_headers_and_csp_apply_to_pages_api_and_errors(tmp_path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "taskpane.html").write_text("<!doctype html><title>Word AI Assist</title>", encoding="utf-8")
    app = create_app(
        make_settings(),
        transport=httpx.MockTransport(lambda request: httpx.Response(500)),
        addin_dist_dir=dist,
    )
    with TestClient(app) as client:
        page = client.get("/taskpane.html")
        health = client.get("/health")
        bad_host = client.get("/health", headers={"Host": "evil.example"})

    for response in (page, health, bad_host):
        assert response.headers["content-security-policy"] == (
            "default-src 'self'; script-src 'self' https://appsforoffice.microsoft.com; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'"
        )
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert page.status_code == 200
    assert health.status_code == 200
    assert bad_host.status_code == 400
