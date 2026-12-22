"""Optional Windows Credential Manager storage for the provider API key.

The key is stored per normalized base URL so changing providers requires a new key.
If keyring is not installed, disabled, or has no usable backend, callers fall back
to the existing proxy/.env API_KEY behavior.
"""

from __future__ import annotations

import os
from typing import Any

SERVICE_NAME = "word-ai-assist-proxy"
_ACCOUNT_PREFIX = "api-key:"


def keyring_enabled() -> bool:
    raw = os.environ.get("WORD_AI_ASSIST_KEYRING", "").strip().lower()
    return raw not in {"0", "off", "false", "no", "disabled"}


def _keyring_module() -> Any | None:
    if not keyring_enabled():
        return None
    try:
        import keyring  # type: ignore[import-not-found]
    except Exception:
        return None
    return keyring


def _account(base_url: str) -> str:
    return f"{_ACCOUNT_PREFIX}{base_url.strip()}"


def get_api_key(base_url: str) -> str:
    if not base_url.strip():
        return ""
    keyring = _keyring_module()
    if keyring is None:
        return ""
    try:
        value = keyring.get_password(SERVICE_NAME, _account(base_url))
    except Exception:
        return ""
    return value.strip() if isinstance(value, str) else ""


def set_api_key(base_url: str, api_key: str) -> bool:
    if not base_url.strip() or not api_key.strip():
        return False
    keyring = _keyring_module()
    if keyring is None:
        return False
    try:
        keyring.set_password(SERVICE_NAME, _account(base_url), api_key)
    except Exception:
        return False
    return True


def delete_api_key(base_url: str) -> bool:
    if not base_url.strip():
        return False
    keyring = _keyring_module()
    if keyring is None:
        return False
    try:
        keyring.delete_password(SERVICE_NAME, _account(base_url))
    except Exception as exc:
        # Missing credentials are equivalent to a successful cleanup for our purposes.
        if type(exc).__name__ == "PasswordDeleteError":
            return True
        return False
    return True
