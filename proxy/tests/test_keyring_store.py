from __future__ import annotations

import os
from pathlib import Path

import pytest

from app import keyring_store
from app.config import Settings
from app.provider_config import (
    save_api_key_with_storage,
    save_provider_config_with_storage,
)


class FakeKeyring:
    def __init__(self) -> None:
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.entries[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.entries:
            error_type = type("PasswordDeleteError", (Exception,), {})
            raise error_type("not found")
        del self.entries[(service, username)]


@pytest.fixture
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> FakeKeyring:
    fake = FakeKeyring()
    monkeypatch.setenv("WORD_AI_ASSIST_KEYRING", "on")
    monkeypatch.setattr(keyring_store, "_keyring_module", lambda: fake)
    return fake


def test_save_provider_config_stores_key_in_keyring_and_removes_env_key(tmp_path, fake_keyring) -> None:
    target = tmp_path / ".env"
    target.write_text(
        "API_KEY=old-key-value\nAPI_MAX_TOKENS=1024\nCUSTOM=keep\n",
        encoding="utf-8",
    )
    config = {
        "provider": "Example AI",
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "protocol": "chat",
        "api_key": "provider-key-123456",
    }

    saved_path, storage = save_provider_config_with_storage(config, env_path=target, template_path=tmp_path / "missing")

    assert saved_path == target
    assert storage == "keyring"
    content = target.read_text(encoding="utf-8")
    assert "API_KEY" not in content
    assert "API_MAX_TOKENS=1024" in content
    assert "API_BASE_URL=https://api.example.test/v1" in content
    assert "CUSTOM=keep" in content
    assert fake_keyring.entries == {
        (keyring_store.SERVICE_NAME, "api-key:https://api.example.test/v1"): "provider-key-123456"
    }


def test_save_api_key_uses_keyring_when_base_url_is_known(tmp_path, fake_keyring) -> None:
    target = tmp_path / ".env"
    target.write_text(
        "API_KEY=old-key-value\nAPI_BASE_URL=https://api.example.test/v1\n",
        encoding="utf-8",
    )

    saved, storage = save_api_key_with_storage("new-key-value-67890", env_path=target, template_path=tmp_path / "missing")

    assert saved == target
    assert storage == "keyring"
    assert "API_KEY" not in target.read_text(encoding="utf-8")
    assert fake_keyring.entries[(keyring_store.SERVICE_NAME, "api-key:https://api.example.test/v1")] == "new-key-value-67890"


def test_settings_prefers_keyring_over_env_file(monkeypatch, fake_keyring) -> None:
    monkeypatch.setattr("app.config.load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("API_BASE_URL", "https://api.example.test/v1")
    monkeypatch.setenv("API_MODEL", "example-model")
    monkeypatch.setenv("API_PROTOCOL", "chat")
    fake_keyring.set_password(
        keyring_store.SERVICE_NAME,
        "api-key:https://api.example.test/v1",
        "keyring-secret-12345",
    )

    settings = Settings.from_env()

    assert settings.api_key == "keyring-secret-12345"


def test_process_environment_key_still_wins_over_keyring(monkeypatch, fake_keyring) -> None:
    monkeypatch.setattr("app.config.load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("API_BASE_URL", "https://api.example.test/v1")
    monkeypatch.setenv("API_MODEL", "example-model")
    monkeypatch.setenv("API_PROTOCOL", "chat")
    monkeypatch.setenv("API_KEY", "process-secret-12345")
    fake_keyring.set_password(
        keyring_store.SERVICE_NAME,
        "api-key:https://api.example.test/v1",
        "keyring-secret-12345",
    )

    settings = Settings.from_env()

    assert settings.api_key == "process-secret-12345"


def test_keyring_failure_falls_back_to_env_file_when_explicitly_allowed(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORD_AI_ASSIST_KEYRING", "on")
    monkeypatch.setenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", "on")
    monkeypatch.setattr(keyring_store, "_keyring_module", lambda: None)
    target = tmp_path / ".env"
    target.write_text("API_KEY=old\n", encoding="utf-8")
    config = {
        "provider": "Example AI",
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "protocol": "chat",
        "api_key": "fallback-key-123456",
    }

    saved_path, storage = save_provider_config_with_storage(config, env_path=target, template_path=tmp_path / "missing")

    assert saved_path == target
    assert storage == "env"
    content = target.read_text(encoding="utf-8")
    assert "API_KEY=fallback-key-123456" in content
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_keyring_failure_refuses_plaintext_fallback_without_explicit_opt_in(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORD_AI_ASSIST_KEYRING", "on")
    monkeypatch.delenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", raising=False)
    monkeypatch.setattr(keyring_store, "_keyring_module", lambda: None)
    target = tmp_path / ".env"
    target.write_text("API_KEY=old-key-value\n", encoding="utf-8")
    config = {
        "provider": "Example AI",
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "protocol": "chat",
        "api_key": "plaintext-must-not-be-written-123456",
    }

    with pytest.raises(OSError, match="WORD_AI_ASSIST_ALLOW_ENV_KEY"):
        save_provider_config_with_storage(config, env_path=target, template_path=tmp_path / "missing")

    assert target.read_text(encoding="utf-8") == "API_KEY=old-key-value\n"
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_save_api_key_refuses_plaintext_fallback_without_opt_in(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WORD_AI_ASSIST_KEYRING", "on")
    monkeypatch.delenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", raising=False)
    monkeypatch.setattr(keyring_store, "_keyring_module", lambda: None)
    target = tmp_path / ".env"
    target.write_text("API_BASE_URL=https://api.example.test/v1\n", encoding="utf-8")

    with pytest.raises(OSError, match="WORD_AI_ASSIST_ALLOW_ENV_KEY"):
        save_api_key_with_storage("cli-plaintext-key-123456", env_path=target, template_path=tmp_path / "missing")

    assert "API_KEY=" not in target.read_text(encoding="utf-8")
