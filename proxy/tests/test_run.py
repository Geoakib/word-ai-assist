from __future__ import annotations

import os
from pathlib import Path

import pytest

import run


def test_save_api_key_creates_env_from_template_when_missing(tmp_path: Path) -> None:
    template = tmp_path / ".env.example"
    template.write_text(
        "# header\nAPI_KEY=\nAPI_MODEL=example-model\nOTHER=keep-me\n",
        encoding="utf-8",
    )
    target = tmp_path / ".env"

    saved = run.save_api_key("provider_test_key_12345", env_path=target, template_path=template)

    assert saved == target
    content = target.read_text(encoding="utf-8")
    assert "API_KEY=provider_test_key_12345" in content
    assert "API_KEY=\n" not in content
    assert "API_MODEL=example-model" in content
    assert "OTHER=keep-me" in content
    assert "# header" in content
    assert not (tmp_path / f".{target.name}.{os.getpid()}.tmp").exists()


def test_save_api_key_replaces_existing_value_and_preserves_other_lines(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text(
        "API_KEY=old-key-value\nAPI_BASE_URL=https://api.example.test/v1\nALLOWED_ORIGINS=https://localhost:3000\n",
        encoding="utf-8",
    )

    run.save_api_key("new-key-value-67890", env_path=target, template_path=tmp_path / "unused")

    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "API_KEY=new-key-value-67890",
        "API_BASE_URL=https://api.example.test/v1",
        "ALLOWED_ORIGINS=https://localhost:3000",
    ]


def test_save_api_key_appends_when_variable_is_missing(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("API_MODEL=example-model\n", encoding="utf-8")

    run.save_api_key("appended-key-12345", env_path=target, template_path=tmp_path / "unused")

    assert target.read_text(encoding="utf-8") == (
        "API_MODEL=example-model\nAPI_KEY=appended-key-12345\n"
    )


def test_save_provider_config_writes_all_fields_and_preserves_unrelated_settings(tmp_path: Path) -> None:
    from app.provider_config import save_provider_config

    target = tmp_path / ".env"
    target.write_text(
        "API_MAX_TOKENS=1024\nAPI_PROVIDER=Old\nAPI_KEY=old-key-value\nOTHER=keep\n",
        encoding="utf-8",
    )
    config = {
        "provider": "Example AI",
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "protocol": "messages",
        "api_key": "new-provider-key-12345",
    }

    save_provider_config(config, env_path=target, template_path=tmp_path / "unused")

    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "API_MAX_TOKENS=1024",
        "API_PROVIDER=Example AI",
        "API_KEY=new-provider-key-12345",
        "OTHER=keep",
        "API_BASE_URL=https://api.example.test/v1",
        "API_MODEL=example-model",
        "API_PROTOCOL=messages",
    ]


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "short", "has spaces inside-key", "line\nbreak-key-123", "tab\tkey-12345", "x" * 513],
)
def test_normalize_api_key_rejects_empty_short_or_non_ascii_whitespace(raw: str) -> None:
    with pytest.raises(SystemExit):
        run.normalize_api_key(raw)


def test_normalize_api_key_trims_surrounding_whitespace() -> None:
    assert run.normalize_api_key("  provider_valid_key_12345  \n") == "provider_valid_key_12345"
