from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from dotenv import load_dotenv

from .keyring_store import get_api_key as get_keyring_api_key
from .provider_config import is_loopback_host, normalize_base_url_optional

PROXY_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ALLOWED_ORIGINS = ("https://localhost:3000", "https://localhost:8787")
DEFAULT_MAX_REQUEST_BODY_BYTES = 16 * 1024 * 1024


def _truthy(raw: object) -> bool:
    if raw is None:
        return False
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _split_csv(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    provider_name: str
    api_key: str
    api_base_url: str
    model: str
    protocol: str
    max_tokens: int
    temperature: float | None
    timeout_seconds: float
    connect_timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float
    host: str
    port: int
    proxy_tls: str
    ssl_certfile: str
    ssl_keyfile: str
    allowed_origins: tuple[str, ...]
    max_context_chars: int
    context_window_tokens: int
    max_history_chars: int
    tokenizer_encoding: str
    log_level: str
    allow_remote_bind: bool = False
    max_request_body_bytes: int = DEFAULT_MAX_REQUEST_BODY_BYTES

    @classmethod
    def from_env(cls) -> "Settings":
        process_api_key = os.environ.get("API_KEY", "").strip()
        load_dotenv(PROXY_ROOT / ".env", override=False)
        settings = cls.from_mapping(os.environ)
        # Process environment wins; otherwise Credential Manager wins over proxy/.env.
        if not process_api_key and settings.api_base_url:
            stored_key = get_keyring_api_key(settings.api_base_url)
            if stored_key:
                settings = replace(settings, api_key=stored_key)
        return settings

    @classmethod
    def from_mapping(cls, env: Mapping[str, str]) -> "Settings":
        def value(name: str, default: str) -> str:
            raw = env.get(name)
            if raw is None:
                return default
            raw = raw.strip()
            return raw if raw else default

        api_base_url = normalize_base_url_optional(env.get("API_BASE_URL", ""))
        protocol = value("API_PROTOCOL", "auto").lower()
        if protocol not in {"auto", "chat", "messages"}:
            raise ValueError("API_PROTOCOL must be auto, chat, or messages")

        proxy_tls = value("PROXY_TLS", "auto").lower()
        if proxy_tls not in {"auto", "on", "off"}:
            raise ValueError("PROXY_TLS must be auto, on, or off")

        allowed_raw = env.get("ALLOWED_ORIGINS", "").strip()
        allowed_origins = _split_csv(allowed_raw) if allowed_raw else DEFAULT_ALLOWED_ORIGINS
        if not allowed_origins or "*" in allowed_origins:
            raise ValueError("ALLOWED_ORIGINS must list explicit origins; '*' is not allowed")

        temperature_raw = env.get("API_TEMPERATURE", "").strip()
        temperature = float(temperature_raw) if temperature_raw else None
        if temperature is not None and not (0.0 <= temperature <= 2.0):
            raise ValueError("API_TEMPERATURE must be between 0 and 2")

        max_tokens = int(value("API_MAX_TOKENS", "4096"))
        max_retries = int(value("API_MAX_RETRIES", "2"))
        port = int(value("PROXY_PORT", "8787"))
        max_context_chars = int(value("MAX_CONTEXT_CHARS", "160000"))
        context_window_tokens = int(value("API_CONTEXT_WINDOW_TOKENS", "0"))
        max_history_chars = int(value("MAX_HISTORY_CHARS", "24000"))
        host = value("PROXY_HOST", "127.0.0.1")
        allow_remote_bind = _truthy(env.get("WORD_AI_ASSIST_ALLOW_REMOTE"))
        max_request_body_raw = value("MAX_REQUEST_BODY_BYTES", str(DEFAULT_MAX_REQUEST_BODY_BYTES))
        try:
            max_request_body_bytes = int(max_request_body_raw)
        except ValueError as exc:
            raise ValueError("MAX_REQUEST_BODY_BYTES must be an integer number of bytes") from exc
        tokenizer_encoding = value("TOKENIZER_ENCODING", "").strip()
        if len(tokenizer_encoding) > 80 or any(ord(char) < 32 for char in tokenizer_encoding):
            raise ValueError("TOKENIZER_ENCODING must be empty, 'auto', or a tiktoken encoding name up to 80 characters")

        if not is_loopback_host(host) and not allow_remote_bind:
            raise ValueError(
                "PROXY_HOST must be a loopback address (127.0.0.1, localhost, or ::1). "
                "Set WORD_AI_ASSIST_ALLOW_REMOTE=on only if you intentionally want network exposure."
            )
        if max_tokens < 1:
            raise ValueError("API_MAX_TOKENS must be at least 1")
        if not (0 <= max_retries <= 10):
            raise ValueError("API_MAX_RETRIES must be between 0 and 10")
        if not (1 <= port <= 65535):
            raise ValueError("PROXY_PORT must be between 1 and 65535")
        if max_context_chars < 4000:
            raise ValueError("MAX_CONTEXT_CHARS must be at least 4000")
        if not (0 <= context_window_tokens <= 10_000_000):
            raise ValueError("API_CONTEXT_WINDOW_TOKENS must be between 0 (disabled) and 10000000")
        if max_history_chars < 0:
            raise ValueError("MAX_HISTORY_CHARS cannot be negative")
        if not (1024 <= max_request_body_bytes <= 256 * 1024 * 1024):
            raise ValueError("MAX_REQUEST_BODY_BYTES must be between 1024 and 268435456 bytes")

        return cls(
            provider_name=value("API_PROVIDER", "Custom"),
            api_key=env.get("API_KEY", "").strip(),
            api_base_url=api_base_url,
            model=env.get("API_MODEL", "").strip(),
            protocol=protocol,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout_seconds=float(value("API_TIMEOUT_SECONDS", "120")),
            connect_timeout_seconds=float(value("API_CONNECT_TIMEOUT_SECONDS", "10")),
            max_retries=max_retries,
            retry_backoff_seconds=float(value("API_RETRY_BACKOFF_SECONDS", "0.75")),
            host=host,
            port=port,
            proxy_tls=proxy_tls,
            ssl_certfile=env.get("PROXY_SSL_CERTFILE", "").strip(),
            ssl_keyfile=env.get("PROXY_SSL_KEYFILE", "").strip(),
            allowed_origins=allowed_origins,
            max_context_chars=max_context_chars,
            context_window_tokens=context_window_tokens,
            max_history_chars=max_history_chars,
            tokenizer_encoding=tokenizer_encoding,
            log_level=value("LOG_LEVEL", "INFO").upper(),
            allow_remote_bind=allow_remote_bind,
            max_request_body_bytes=max_request_body_bytes,
        )

    def resolve_protocol(self) -> str:
        if self.protocol in {"chat", "messages"}:
            return self.protocol
        return "messages" if self.model.lower().startswith("claude") else "chat"
