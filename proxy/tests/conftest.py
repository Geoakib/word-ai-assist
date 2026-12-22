from __future__ import annotations

import os

import pytest

_PROVIDER_ENV_NAMES = ("API_PROVIDER", "API_BASE_URL", "API_MODEL", "API_PROTOCOL", "API_KEY")


@pytest.fixture(autouse=True)
def isolate_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests isolated from real provider env vars and Windows Credential Manager."""
    for name in _PROVIDER_ENV_NAMES:
        os.environ.pop(name, None)
    monkeypatch.setenv("WORD_AI_ASSIST_KEYRING", "off")
    # Tests explicitly opt into the plaintext fallback; dedicated tests clear this
    # variable to verify the fail-closed default.
    monkeypatch.setenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", "on")
    yield
    for name in _PROVIDER_ENV_NAMES:
        os.environ.pop(name, None)
