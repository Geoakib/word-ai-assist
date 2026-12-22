from __future__ import annotations

import pytest

from app.provider_config import (
    is_local_base_url,
    normalize_base_url,
    normalize_provider_config,
    requires_api_key,
)


def test_normalize_base_url_accepts_https_and_trims_trailing_slash() -> None:
    assert normalize_base_url("  https://api.example.test/v1/  ") == "https://api.example.test/v1"
    assert normalize_base_url("https://api.example.test") == "https://api.example.test"


def test_normalize_base_url_strips_full_endpoint_suffixes() -> None:
    assert normalize_base_url("https://api.example.test/v1/chat/completions") == "https://api.example.test/v1"
    assert normalize_base_url("https://api.example.test/v1/messages/") == "https://api.example.test/v1"


def test_normalize_base_url_preserves_provider_query_strings() -> None:
    azure = "https://example.openai.azure.com/openai/deployments/demo?api-version=2024-10-21"
    assert normalize_base_url(azure) == azure
    assert (
        normalize_base_url("https://api.example.test/v1/chat/completions?api-version=2024-10-21")
        == "https://api.example.test/v1?api-version=2024-10-21"
    )
    local = "http://localhost:11434/v1?tenant=local"
    assert normalize_base_url(local) == local


def test_normalize_base_url_allows_http_only_for_loopback() -> None:
    assert normalize_base_url("http://localhost:11434/v1") == "http://localhost:11434/v1"
    assert normalize_base_url("http://127.0.0.1:1234/v1") == "http://127.0.0.1:1234/v1"
    assert normalize_base_url("http://[::1]:8080/v1") == "http://[::1]:8080/v1"
    with pytest.raises(ValueError, match="https://"):
        normalize_base_url("http://api.example.test/v1")


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "ftp://api.example.test/v1",
        "https://",
        "https://user:pass@api.example.test/v1",
        "https://api.example.test/v1#frag",
        "https://api.example.test/v 1",
        "https://api.example.test/v1?api-version=2024 1",
        "https://api.example.test/v1?x=\x00",
    ],
)
def test_normalize_base_url_rejects_invalid_forms(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_base_url(raw)


def test_loopback_and_api_key_requirement_detection() -> None:
    assert is_local_base_url("http://localhost:11434/v1") is True
    assert is_local_base_url("http://127.0.0.1:1234/v1") is True
    assert is_local_base_url("https://api.example.test/v1") is False
    assert requires_api_key("https://api.example.test/v1") is True
    assert requires_api_key("http://localhost:11434/v1") is False
    assert requires_api_key("https://localhost:8443/v1") is False


def test_provider_config_requires_key_for_remote_but_not_local() -> None:
    remote = normalize_provider_config(
        provider="Example AI",
        base_url="https://api.example.test/v1/",
        model=" example-model ",
        protocol="chat",
        api_key=" provider-key-123456 ",
    )
    assert remote == {
        "provider": "Example AI",
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "protocol": "chat",
        "api_key": "provider-key-123456",
    }

    local = normalize_provider_config(
        provider="",
        base_url="http://localhost:11434/v1",
        model="llama3.2",
        protocol="chat",
        api_key="",
    )
    assert local["provider"] == "localhost"
    assert local["api_key"] == ""

    with pytest.raises(ValueError, match="API key is required"):
        normalize_provider_config(
            provider="Example AI",
            base_url="https://api.example.test/v1",
            model="model",
            protocol="chat",
            api_key="",
        )
    with pytest.raises(ValueError, match="Protocol"):
        normalize_provider_config(
            provider="Example AI",
            base_url="https://api.example.test/v1",
            model="model",
            protocol="responses",
            api_key="provider-key-123456",
        )
    with pytest.raises(ValueError, match="Model ID is required"):
        normalize_provider_config(
            provider="Example AI",
            base_url="https://api.example.test/v1",
            model=" ",
            protocol="chat",
            api_key="provider-key-123456",
        )
