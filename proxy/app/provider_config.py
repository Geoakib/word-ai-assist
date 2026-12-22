from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from .file_security import allow_plaintext_env_key, secure_file
from .keyring_store import delete_api_key as delete_keyring_api_key
from .keyring_store import set_api_key as set_keyring_api_key

KeyStorage = Literal["keyring", "env", "none"]

PROXY_ROOT = Path(__file__).resolve().parent.parent

PROVIDER_ENV_FIELDS: dict[str, str] = {
    "provider": "API_PROVIDER",
    "base_url": "API_BASE_URL",
    "model": "API_MODEL",
    "protocol": "API_PROTOCOL",
    "api_key": "API_KEY",
}
_ENV_TO_FIELD = {env: field for field, env in PROVIDER_ENV_FIELDS.items()}
_FIELD_ORDER = ("provider", "base_url", "model", "protocol", "api_key")
_ENDPOINT_SUFFIXES = ("/chat/completions", "/messages")
_BLOCKED_HOSTNAMES = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "metadata.azure.com",
        "instance-data",
    }
)
_BLOCKED_IPS = frozenset({"100.100.100.200"})
_BLOCKED_NETWORKS = (
    ipaddress.ip_network("fd00:ec2::254/128"),
)


def _truthy_env(name: str) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _allow_private_base_urls() -> bool:
    return _truthy_env("WORD_AI_ASSIST_ALLOW_PRIVATE_BASE_URLS")


def _ip_from_host(hostname: str):  # noqa: ANN202
    normalized = hostname.strip().strip("[]")
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _is_blocked_destination(hostname: str | None) -> bool:
    if not hostname:
        return False
    normalized = hostname.strip().strip("[]").lower().rstrip(".")
    if normalized in _BLOCKED_HOSTNAMES:
        return True
    address = _ip_from_host(normalized)
    if address is None:
        return False
    if str(address) in _BLOCKED_IPS:
        return True
    if any(address in network for network in _BLOCKED_NETWORKS if network.version == address.version):
        return True
    return bool(address.is_link_local or address.is_unspecified or address.is_multicast)


def _is_private_non_loopback(hostname: str | None) -> bool:
    if not hostname:
        return False
    address = _ip_from_host(hostname)
    if address is None:
        return False
    return bool(address.is_private and not address.is_loopback)


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    normalized = host.strip().strip("[]").lower()
    if normalized == "localhost" or normalized.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def is_local_base_url(base_url: str) -> bool:
    try:
        host = urlsplit(base_url.strip()).hostname
    except ValueError:
        return False
    return is_loopback_host(host)


def requires_api_key(base_url: str) -> bool:
    """Remote providers require a key; loopback/local servers may be keyless."""
    if not base_url.strip():
        return True
    return not is_local_base_url(base_url)


def normalize_base_url(raw: str) -> str:
    value = raw.strip()
    if not value:
        raise ValueError("API base URL is required. For example: https://api.openai.com/v1")
    if len(value) > 2048:
        raise ValueError("API base URL is too long (maximum 2048 characters).")
    if any(char.isspace() for char in value):
        raise ValueError("API base URL must not contain spaces.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("API base URL is not a valid URL.") from exc
    _ = port
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("API base URL must start with https:// or http://localhost.")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("API base URL must not contain control characters.")
    if parsed.username or parsed.password:
        raise ValueError("API base URL must not contain a username or password.")
    if parsed.fragment:
        raise ValueError("API base URL must not include a fragment.")
    if len(parsed.query) > 1024:
        raise ValueError("API base URL query string is too long (maximum 1024 characters).")
    if _is_blocked_destination(parsed.hostname):
        raise ValueError(
            "API base URL host is a link-local, metadata, multicast, or unspecified address and is not allowed."
        )
    if _is_private_non_loopback(parsed.hostname) and not _allow_private_base_urls():
        raise ValueError(
            "Private-network API base URLs require explicit opt-in with "
            "WORD_AI_ASSIST_ALLOW_PRIVATE_BASE_URLS=on."
        )
    if parsed.scheme == "http" and not is_loopback_host(parsed.hostname):
        raise ValueError("Remote API base URLs must use https://. Plain http:// is allowed only for localhost, 127.0.0.1, or ::1.")

    path = parsed.path.rstrip("/")
    for suffix in _ENDPOINT_SUFFIXES:
        if path.endswith(suffix):
            path = path[: -len(suffix)].rstrip("/")
            break
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def normalize_base_url_optional(raw: str) -> str:
    return normalize_base_url(raw) if raw.strip() else ""


def normalize_provider_label(raw: str, base_url: str) -> str:
    label = raw.strip()
    if not label:
        label = urlsplit(base_url).hostname or "Custom"
    if len(label) > 80 or any(ord(char) < 32 for char in label):
        raise ValueError("Provider name must be 1-80 printable characters.")
    return label


def normalize_model(raw: str) -> str:
    model = raw.strip()
    if not model:
        raise ValueError("Model ID is required.")
    if len(model) > 200 or any(ord(char) < 32 for char in model):
        raise ValueError("Model ID must be 1-200 printable characters.")
    return model


def normalize_api_key(raw: str) -> str:
    """Validate a non-empty API key for the CLI and key-only updates."""
    key = raw.strip()
    if not key:
        raise ValueError("No API key was entered. Nothing was changed.")
    if len(key) < 8 or len(key) > 512 or any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise ValueError(
            "That does not look like an API key. Expected 8-512 printable ASCII characters "
            "with no spaces. Nothing was changed."
        )
    return key


def normalize_api_key_for_provider(
    raw: str,
    base_url: str,
    *,
    existing_api_key: str = "",
    existing_base_url: str = "",
    keep_existing_key: bool = False,
) -> str:
    key = raw.strip()
    if not key:
        if requires_api_key(base_url):
            can_reuse = bool(
                keep_existing_key
                and existing_api_key
                and existing_base_url
                and base_url == existing_base_url
            )
            if can_reuse:
                return existing_api_key
            if keep_existing_key and existing_api_key and existing_base_url and base_url != existing_base_url:
                raise ValueError(
                    "The API base URL changed, so enter the API key for the new provider. "
                    "The saved key was kept only for the original base URL."
                )
            raise ValueError("An API key is required for a remote provider.")
        return ""
    return normalize_api_key(key)


def normalize_provider_config(
    *,
    provider: str,
    base_url: str,
    model: str,
    protocol: str,
    api_key: str,
    existing_api_key: str = "",
    existing_base_url: str = "",
    keep_existing_key: bool = False,
) -> dict[str, str]:
    normalized_base = normalize_base_url(base_url)
    normalized_protocol = protocol.strip().lower()
    if normalized_protocol not in {"chat", "messages"}:
        raise ValueError("Protocol must be 'chat' (OpenAI-compatible) or 'messages' (Anthropic-compatible).")
    normalized_model = normalize_model(model)
    normalized_label = normalize_provider_label(provider, normalized_base)
    normalized_key = normalize_api_key_for_provider(
        api_key,
        normalized_base,
        existing_api_key=existing_api_key,
        existing_base_url=existing_base_url,
        keep_existing_key=keep_existing_key,
    )
    return {
        "provider": normalized_label,
        "base_url": normalized_base,
        "model": normalized_model,
        "protocol": normalized_protocol,
        "api_key": normalized_key,
    }


def _update_env_file(
    updates: Mapping[str, str],
    *,
    env_path: Path | None = None,
    template_path: Path | None = None,
    remove_fields: set[str] | None = None,
) -> Path:
    target = env_path or (PROXY_ROOT / ".env")
    template = template_path or (PROXY_ROOT / ".env.example")
    remove = remove_fields or set()

    if target.exists():
        lines = target.read_text(encoding="utf-8").splitlines()
    elif template.exists():
        lines = template.read_text(encoding="utf-8").splitlines()
    else:
        lines = []

    updated: list[str] = []
    written: set[str] = set()
    for line in lines:
        stripped = line.lstrip()
        if "=" not in stripped or stripped.startswith("#"):
            updated.append(line)
            continue
        env_name = stripped.split("=", 1)[0].strip()
        field = _ENV_TO_FIELD.get(env_name)
        if field is not None and field in remove:
            written.add(field)
            continue
        if field is not None and field in updates:
            if field not in written:
                updated.append(f"{env_name}={updates[field]}")
                written.add(field)
            continue
        updated.append(line)

    for field in _FIELD_ORDER:
        if field in updates and field not in written:
            updated.append(f"{PROVIDER_ENV_FIELDS[field]}={updates[field]}")

    content = "\n".join(updated).rstrip("\n") + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)
    if not secure_file(target):
        raise OSError(
            "Could not restrict permissions on the provider settings file. "
            "Run the proxy from a normal user profile or check file ownership, then try again."
        )
    return target


def _read_env_value(env_path: Path | None, name: str) -> str:
    env_value = os.environ.get(name, "").strip()
    if env_value:
        return env_value
    target = env_path or (PROXY_ROOT / ".env")
    if target.exists():
        for line in target.read_text(encoding="utf-8").splitlines():
            stripped = line.lstrip()
            if "=" not in stripped or stripped.startswith("#"):
                continue
            env_name, value = stripped.split("=", 1)
            if env_name.strip() == name:
                return value.strip().strip('"').strip("'")
    return ""


def save_provider_config_with_storage(
    config: Mapping[str, str],
    env_path: Path | None = None,
    template_path: Path | None = None,
) -> tuple[Path, KeyStorage]:
    """Save provider settings; store API_KEY in Credential Manager when available.

    Falls back to writing API_KEY into proxy/.env only when the operator explicitly
    sets WORD_AI_ASSIST_ALLOW_ENV_KEY=on. Otherwise a missing keyring fails closed.
    """
    values = {field: config[field] for field in _FIELD_ORDER}
    api_key = values.get("api_key", "").strip()
    base_url = values.get("base_url", "").strip()
    values_without_key = {field: value for field, value in values.items() if field != "api_key"}

    if api_key and base_url and set_keyring_api_key(base_url, api_key):
        target = _update_env_file(
            values_without_key,
            env_path=env_path,
            template_path=template_path,
            remove_fields={"api_key"},
        )
        return target, "keyring"

    if api_key and not allow_plaintext_env_key():
        raise OSError(
            "Secure API key storage (Windows Credential Manager) is unavailable or disabled. "
            "Re-enable keyring, or explicitly set WORD_AI_ASSIST_ALLOW_ENV_KEY=on to allow "
            "plaintext storage in proxy/.env. Nothing was saved."
        )

    if not api_key and base_url and delete_keyring_api_key(base_url):
        target = _update_env_file(
            values_without_key,
            env_path=env_path,
            template_path=template_path,
            remove_fields={"api_key"},
        )
        return target, "none"

    values["api_key"] = api_key
    target = _update_env_file(values, env_path=env_path, template_path=template_path)
    return target, ("env" if api_key else "none")


def save_provider_config(
    config: Mapping[str, str],
    env_path: Path | None = None,
    template_path: Path | None = None,
) -> Path:
    """Persist provider settings and return the updated env file path."""
    target, _ = save_provider_config_with_storage(config, env_path=env_path, template_path=template_path)
    return target


def save_api_key_with_storage(
    key: str,
    env_path: Path | None = None,
    template_path: Path | None = None,
    *,
    base_url: str | None = None,
) -> tuple[Path, KeyStorage]:
    normalized = normalize_api_key(key)
    resolved_base = (base_url or "").strip() or _read_env_value(env_path, "API_BASE_URL")
    if resolved_base and set_keyring_api_key(resolved_base, normalized):
        target = _update_env_file(
            {},
            env_path=env_path,
            template_path=template_path,
            remove_fields={"api_key"},
        )
        return target, "keyring"
    if not allow_plaintext_env_key():
        raise OSError(
            "Secure API key storage (Windows Credential Manager) is unavailable or disabled. "
            "Re-enable keyring, or explicitly set WORD_AI_ASSIST_ALLOW_ENV_KEY=on to allow "
            "plaintext storage in proxy/.env. Nothing was saved."
        )
    target = _update_env_file({"api_key": normalized}, env_path=env_path, template_path=template_path)
    return target, "env"


def save_api_key(
    key: str,
    env_path: Path | None = None,
    template_path: Path | None = None,
) -> Path:
    """Atomically update API_KEY in proxy/.env when keyring is unavailable (CLI fallback)."""
    target, _ = save_api_key_with_storage(key, env_path=env_path, template_path=template_path)
    return target
