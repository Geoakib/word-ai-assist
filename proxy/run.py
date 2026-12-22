from __future__ import annotations

import argparse
import getpass
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
from dataclasses import replace
from pathlib import Path

import uvicorn

from app.config import PROXY_ROOT, Settings
from app.file_security import secure_directory, secure_file
from app.provider_config import (
    is_loopback_host,
    normalize_api_key as _normalize_api_key,
    requires_api_key,
    save_api_key,
    save_api_key_with_storage,
)


def normalize_api_key(raw: str) -> str:
    try:
        return _normalize_api_key(raw)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def read_api_key(from_stdin: bool) -> str:
    if from_stdin:
        raw = sys.stdin.readline()
    else:
        raw = getpass.getpass("AI provider API key (input hidden): ")
    return normalize_api_key(raw)


def _cert_paths(settings: Settings) -> tuple[str, str] | None:
    if settings.ssl_certfile and settings.ssl_keyfile:
        cert = Path(settings.ssl_certfile).expanduser()
        key = Path(settings.ssl_keyfile).expanduser()
        if not cert.exists() or not key.exists():
            raise SystemExit(
                "PROXY_SSL_CERTFILE / PROXY_SSL_KEYFILE were set, but the files do not exist."
            )
        return str(cert), str(key)

    cert_dir = Path.home() / ".office-addin-dev-certs"
    cert = cert_dir / "localhost.crt"
    key = cert_dir / "localhost.key"
    if cert.exists() and key.exists():
        return str(cert), str(key)
    return None


def configure_trace_logging() -> Path:
    """Attach a redacted rotating JSONL handler for one record per assistant request."""
    trace_logger = logging.getLogger("word_assist.trace")
    log_dir = PROXY_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    if not secure_directory(log_dir):
        logging.getLogger("word_assist.run").warning("Could not restrict permissions on %s", log_dir)
    trace_path = log_dir / "requests.jsonl"
    if trace_path.exists() and not secure_file(trace_path):
        logging.getLogger("word_assist.run").warning("Could not restrict permissions on %s", trace_path)
    for handler in trace_logger.handlers:
        if isinstance(handler, RotatingFileHandler):
            return trace_path
    handler = RotatingFileHandler(
        trace_path,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
        delay=True,
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    trace_logger.addHandler(handler)
    trace_logger.setLevel(logging.INFO)
    trace_logger.propagate = False
    return trace_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Word AI Assist local proxy.")
    parser.add_argument("--host", help="Bind host (default: PROXY_HOST or 127.0.0.1)")
    parser.add_argument("--port", type=int, help="Bind port (default: PROXY_PORT or 8787)")
    parser.add_argument("--tls", choices=["auto", "on", "off"], help="TLS mode (default: PROXY_TLS or auto)")
    parser.add_argument("--reload", action="store_true", help="Reload on Python file changes")
    parser.add_argument(
        "--set-api-key",
        action="store_true",
        help="Prompt for an AI provider API key (hidden input) and save it in Credential Manager or proxy/.env",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="With --set-api-key, read the key from standard input instead of prompting",
    )
    parser.add_argument(
        "--provider-status",
        action="store_true",
        help="Print redacted provider configuration status as JSON and exit (never prints the key)",
    )
    args = parser.parse_args()

    if args.stdin and not args.set_api_key:
        parser.error("--stdin requires --set-api-key")
    if args.provider_status and args.set_api_key:
        parser.error("--provider-status cannot be combined with --set-api-key")

    if args.provider_status:
        settings = Settings.from_env()
        key_required = requires_api_key(settings.api_base_url)
        configured = bool(
            settings.api_base_url
            and settings.model
            and (settings.api_key or not key_required)
        )
        print(
            json.dumps(
                {
                    "provider": settings.provider_name,
                    "base_url": settings.api_base_url,
                    "model": settings.model,
                    "protocol": settings.resolve_protocol() if settings.api_base_url and settings.model else "chat",
                    "configured": configured,
                    "api_key_configured": bool(settings.api_key),
                    "requires_api_key": key_required,
                },
                ensure_ascii=False,
            )
        )
        return

    if args.set_api_key:
        key = read_api_key(args.stdin)
        try:
            current_settings = Settings.from_env()
            base_url = current_settings.api_base_url
        except Exception:
            base_url = ""
        try:
            target, storage = save_api_key_with_storage(key, base_url=base_url)
        except OSError as exc:
            raise SystemExit(f"Could not write {PROXY_ROOT / '.env'}: {exc}") from exc
        if storage == "keyring":
            print("Saved API key in Windows Credential Manager (value not echoed).")
            print(f"Provider settings remain in {target} (gitignored); API_KEY is no longer required there.")
        else:
            print(f"Saved API key as API_KEY in {target} (gitignored; value not echoed).")
        if os.environ.get("API_KEY", "").strip():
            print(
                "Note: OS environment variable API_KEY is also set and takes precedence "
                "over stored settings. Unset it or update it separately."
            )
        print("Use the Connect API card in the task pane to choose the provider, model, and base URL.")
        print("If a proxy is already running with provider settings configured, restart it to reload the key.")
        return

    settings = Settings.from_env()
    overrides: dict[str, object] = {}
    if args.host:
        overrides["host"] = args.host
    if args.port:
        overrides["port"] = args.port
    if args.tls:
        overrides["proxy_tls"] = args.tls
    if overrides:
        settings = replace(settings, **overrides)
    if not is_loopback_host(settings.host) and not settings.allow_remote_bind:
        raise SystemExit(
            "The proxy host must be a loopback address (127.0.0.1, localhost, or ::1). "
            "Set WORD_AI_ASSIST_ALLOW_REMOTE=on only if you intentionally want network exposure."
        )

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger("word_assist.run")
    if not is_loopback_host(settings.host):
        log.warning(
            "Proxy is bound to non-loopback host %s with WORD_AI_ASSIST_ALLOW_REMOTE enabled; "
            "it has no user authentication beyond the local CORS/config header checks.",
            settings.host,
        )
    if settings.proxy_tls == "off":
        log.warning(
            "PROXY_TLS=off: traffic is plaintext HTTP. Use this only on loopback or a trusted network."
        )
    env_path = PROXY_ROOT / ".env"
    if env_path.exists() and not secure_file(env_path):
        log.warning("Could not restrict permissions on %s", env_path)
    trace_path = configure_trace_logging()
    log.info("Request trace log: %s (metadata only; keys and document text are not logged)", trace_path)

    cert_paths: tuple[str, str] | None = None
    if settings.proxy_tls != "off":
        cert_paths = _cert_paths(settings)
        if cert_paths is None:
            raise SystemExit(
                "HTTPS dev certificates were not found.\n"
                "Run `cd add-in && npm install && npm run certs:install` first so the task pane and proxy "
                "share a trusted localhost certificate.\n"
                "Or, for HTTP-only testing, run with `--tls off` and set VITE_PROXY_URL=http://localhost:8787 "
                "in add-in/.env."
            )

    scheme = "https" if cert_paths else "http"
    display_host = "localhost" if settings.host in {"127.0.0.1", "0.0.0.0", "::1"} else settings.host
    log.info("Word AI Assist proxy starting at %s://%s:%s", scheme, display_host, settings.port)
    if settings.api_base_url and settings.model:
        log.info(
            "Provider: %s | base=%s | model=%s | protocol=%s | key=%s | TLS=%s",
            settings.provider_name,
            settings.api_base_url,
            settings.model,
            settings.resolve_protocol(),
            "configured" if settings.api_key else "not set",
            scheme.upper(),
        )
    else:
        log.info("Provider: not configured yet; use the Connect API card in the task pane. TLS=%s", scheme.upper())
    log.info("Allowed browser origins: %s", ", ".join(settings.allowed_origins))
    if not (settings.api_base_url and settings.model):
        log.warning("No AI provider is configured. /health works; AI requests return 503 until Connect API is saved.")

    ssl_args: dict[str, str] = {}
    if cert_paths:
        ssl_args = {"ssl_certfile": cert_paths[0], "ssl_keyfile": cert_paths[1]}

    if args.reload:
        # CLI overrides must win over proxy/.env when the reloader re-imports app.main.
        os.environ["PROXY_HOST"] = settings.host
        os.environ["PROXY_PORT"] = str(settings.port)
        uvicorn.run(
            "app.main:app",
            host=settings.host,
            port=settings.port,
            reload=True,
            reload_dirs=[str(Path(__file__).resolve().parent / "app")],
            log_level=settings.log_level.lower(),
            **ssl_args,
        )
    else:
        from app.main import create_app

        uvicorn.run(
            create_app(settings),
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
            **ssl_args,
        )


if __name__ == "__main__":
    main()
