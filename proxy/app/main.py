from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .http_security import BodySizeLimitMiddleware, HostHeaderMiddleware, SecurityHeadersMiddleware
from .models import AssistantRequest, ProviderConfigRequest, ProviderModelsRequest
from .pipeline import GenerationKind, run_assistant_stream
from .provider import ProviderClient, ProviderError
from .provider_config import (
    normalize_api_key_for_provider,
    normalize_base_url,
    normalize_provider_config,
    requires_api_key,
    save_provider_config_with_storage,
)

logger = logging.getLogger("word_assist.main")
SERVICE_NAME = "word-ai-assist-proxy"
SERVICE_VERSION = "1.1.0"


def _resolve_addin_dist_dir(override: Path | None = None) -> Path:
    if override is not None:
        return Path(override)
    configured = os.environ.get("WORD_AI_ASSIST_ADDIN_DIST", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path(__file__).resolve().parents[2] / "add-in" / "dist"


def format_sse(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def create_app(
    settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    env_path: Path | None = None,
    addin_dist_dir: Path | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    dist_dir = _resolve_addin_dist_dir(addin_dist_dir)
    dist_ready = (dist_dir / "taskpane.html").is_file()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = resolved_settings
        app.state.env_path = env_path
        app.state.provider = ProviderClient(resolved_settings, transport=transport)
        try:
            yield
        finally:
            await app.state.provider.aclose()

    app = FastAPI(
        title="Word AI Assist Proxy",
        version=SERVICE_VERSION,
        description="Local provider-agnostic proxy between the Word task pane and an OpenAI-compatible or Anthropic-compatible API.",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    allowed_hosts = {"localhost", "127.0.0.1", "::1", "[::1]", "testserver"}
    if resolved_settings.host:
        allowed_hosts.add(resolved_settings.host.strip().lower())

    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=resolved_settings.max_request_body_bytes,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", "X-Request-Id", "X-Word-AI-Assist"],
        expose_headers=["X-Request-Id"],
        max_age=600,
    )
    app.add_middleware(
        HostHeaderMiddleware,
        allowed_hosts=allowed_hosts,
        allow_any=resolved_settings.allow_remote_bind,
    )
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    async def health(request: Request) -> dict[str, Any]:
        current: Settings = request.app.state.settings
        client: ProviderClient = request.app.state.provider
        return {
            "status": "ok",
            "service": SERVICE_NAME,
            "version": SERVICE_VERSION,
            "provider": client.provider,
            "provider_configured": client.configured,
            "api_key_configured": client.api_key_configured,
            "requires_api_key": client.key_required,
            "model": client.model,
            "protocol": client.protocol,
            "upstream_base_url": client.base_url,
            "max_tokens": current.max_tokens,
            "timeout_seconds": current.timeout_seconds,
            "max_retries": current.max_retries,
            "max_context_chars": current.max_context_chars,
            "context_window_tokens": current.context_window_tokens,
            "tokenizer_encoding": current.tokenizer_encoding,
            "max_history_chars": current.max_history_chars,
            "max_request_body_bytes": current.max_request_body_bytes,
        }

    def build_streaming_response(request: Request, body: AssistantRequest, kind: GenerationKind) -> StreamingResponse:
        current: Settings = request.app.state.settings
        client: ProviderClient = request.app.state.provider
        if not client.configured:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "not_configured",
                    "message": "No AI provider is configured. Use the Connect API card in the task pane to choose a provider, model, base URL, and API key.",
                },
            )

        request_id = uuid.uuid4().hex

        async def event_stream() -> AsyncIterator[str]:
            try:
                async for event, data in run_assistant_stream(client, current, body, kind, request_id):
                    if event == "error":
                        data = {**data, "request_id": request_id}
                    yield format_sse(event, data)
            except asyncio.CancelledError:
                logger.info("request_id=%s cancelled by client", request_id)
                raise
            except Exception:
                logger.exception("request_id=%s unexpected streaming failure", request_id)
                yield format_sse(
                    "error",
                    {
                        "code": "proxy_error",
                        "message": "The proxy hit an unexpected error. Check the proxy terminal for details.",
                        "retryable": False,
                        "request_id": request_id,
                    },
                )

        headers = {
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "X-Request-Id": request_id,
            "Connection": "keep-alive",
        }
        return StreamingResponse(event_stream(), media_type="text/event-stream", headers=headers)

    @app.post("/v1/config/provider")
    async def configure_provider(
        body: ProviderConfigRequest,
        request: Request,
        x_word_ai_assist: str | None = Header(default=None, alias="X-Word-AI-Assist"),
    ) -> dict[str, Any]:
        if x_word_ai_assist != "1":
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_request",
                    "message": "Missing X-Word-AI-Assist header required for local provider configuration.",
                },
            )
        client: ProviderClient = request.app.state.provider
        try:
            config = normalize_provider_config(
                provider=body.provider,
                base_url=body.base_url,
                model=body.model,
                protocol=body.protocol,
                api_key=body.api_key,
                existing_api_key=client.state.api_key,
                existing_base_url=client.state.base_url,
                keep_existing_key=body.keep_existing_key,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_provider_config", "message": str(exc)},
            ) from exc

        client: ProviderClient = request.app.state.provider
        try:
            _, key_storage = save_provider_config_with_storage(config, env_path=request.app.state.env_path)
        except OSError as exc:
            logger.error("Could not persist provider config: %s", type(exc).__name__)
            error_text = str(exc)
            safe_specific = (
                "WORD_AI_ASSIST_ALLOW_ENV_KEY" in error_text
                or "Could not restrict permissions" in error_text
            )
            raise HTTPException(
                status_code=500,
                detail={
                    "code": "provider_save_failed",
                    "message": error_text if safe_specific else (
                        "The provider settings could not be saved to proxy/.env. "
                        "Check file permissions and try again."
                    ),
                },
            ) from exc
        logger.info("Provider API key stored via %s (value not logged)", key_storage)

        client.update_provider(
            provider=config["provider"],
            base_url=config["base_url"],
            model=config["model"],
            protocol=config["protocol"],
            api_key=config["api_key"],
        )
        warning_parts: list[str] = []
        if config["api_key"] and key_storage == "env":
            warning_parts.append(
                "The API key was written to plaintext proxy/.env because Windows Credential Manager "
                "was unavailable or disabled (WORD_AI_ASSIST_ALLOW_ENV_KEY=on). The proxy restricts "
                "that file to your Windows user account; keep it private or re-enable Credential Manager."
            )
        if any(
            os.environ.get(name, "").strip()
            for name in ("API_PROVIDER", "API_BASE_URL", "API_MODEL", "API_PROTOCOL", "API_KEY")
        ):
            warning_parts.append(
                "OS environment variables for the AI provider are set and take precedence after restart. "
                "Unset or update them so the saved provider settings survive restarts."
            )
        warning: str | None = " ".join(warning_parts) if warning_parts else None
        logger.info(
            "Provider configured via local endpoint: provider=%s protocol=%s model=%s base_url=%s key_present=%s (value not logged)",
            client.provider,
            client.protocol,
            client.model,
            client.base_url,
            client.api_key_configured,
        )
        key_required = requires_api_key(config["base_url"])
        return {
            "provider_configured": True,
            "api_key_configured": bool(config["api_key"]),
            "requires_api_key": key_required,
            "provider": config["provider"],
            "protocol": config["protocol"],
            "model": config["model"],
            "base_url": config["base_url"],
            "key_storage": key_storage,
            "warning": warning,
        }

    @app.post("/v1/config/models")
    async def list_provider_models(
        body: ProviderModelsRequest,
        request: Request,
        x_word_ai_assist: str | None = Header(default=None, alias="X-Word-AI-Assist"),
    ) -> dict[str, Any]:
        if x_word_ai_assist != "1":
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_request",
                    "message": "Missing X-Word-AI-Assist header required for provider model discovery.",
                },
            )
        client: ProviderClient = request.app.state.provider
        try:
            normalized_base = normalize_base_url(body.base_url)
            protocol = body.protocol.strip().lower()
            if protocol not in {"chat", "messages"}:
                raise ValueError("Protocol must be 'chat' (OpenAI-compatible) or 'messages' (Anthropic-compatible).")
            api_key = normalize_api_key_for_provider(
                body.api_key,
                normalized_base,
                existing_api_key=client.state.api_key,
                existing_base_url=client.state.base_url,
                keep_existing_key=body.keep_existing_key,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_provider_config", "message": str(exc)},
            ) from exc

        try:
            models = await client.list_models(
                base_url=normalized_base,
                protocol=protocol,
                api_key=api_key,
            )
        except ProviderError as exc:
            logger.warning(
                "provider model-list request failed: code=%s status=%s retryable=%s",
                exc.code,
                exc.status,
                exc.retryable,
            )
            return {
                "ok": False,
                "models": [],
                "provider": body.provider or client.provider,
                "protocol": protocol,
                "base_url": normalized_base,
                "code": exc.code,
                "message": exc.message,
                "retryable": bool(exc.retryable),
                "upstream_status": exc.status,
            }
        except Exception:
            logger.exception("provider model-list request failed unexpectedly")
            return {
                "ok": False,
                "models": [],
                "provider": body.provider or client.provider,
                "protocol": protocol,
                "base_url": normalized_base,
                "code": "unexpected_model_list_error",
                "message": "Model discovery hit an unexpected proxy error. Enter the Model ID manually.",
                "retryable": False,
            }

        return {
            "ok": True,
            "models": models,
            "provider": body.provider or client.provider,
            "protocol": protocol,
            "base_url": normalized_base,
            "count": len(models),
        }

    @app.post("/v1/config/test")
    async def test_provider_connection(
        request: Request,
        x_word_ai_assist: str | None = Header(default=None, alias="X-Word-AI-Assist"),
    ) -> dict[str, Any]:
        if x_word_ai_assist != "1":
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_request",
                    "message": "Missing X-Word-AI-Assist header required for the provider connection test.",
                },
            )
        client: ProviderClient = request.app.state.provider
        if not client.configured:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "not_configured",
                    "message": "No AI provider is configured. Save provider settings before testing the connection.",
                },
            )

        started = time.perf_counter()
        try:
            await client.complete(
                "You are testing an API connection. Reply with one short word.",
                [{"role": "user", "content": "Reply OK."}],
                f"connection-test-{uuid.uuid4().hex}",
                max_tokens=32,
            )
        except ProviderError as exc:
            logger.warning(
                "provider connection test failed: code=%s status=%s retryable=%s",
                exc.code,
                exc.status,
                exc.retryable,
            )
            return {
                "ok": False,
                "provider": client.provider,
                "model": client.model,
                "code": exc.code,
                "message": exc.message,
                "retryable": bool(exc.retryable),
                "upstream_status": exc.status,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        except Exception:
            logger.exception("provider connection test failed unexpectedly")
            return {
                "ok": False,
                "provider": client.provider,
                "model": client.model,
                "code": "unexpected_test_error",
                "message": "The connection test hit an unexpected proxy error. Check the proxy logs.",
                "retryable": False,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }

        return {
            "ok": True,
            "provider": client.provider,
            "model": client.model,
            "message": "Provider responded successfully.",
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }

    @app.post("/v1/edit")
    async def edit(body: AssistantRequest, request: Request) -> StreamingResponse:
        return build_streaming_response(request, body, "edit")

    @app.post("/v1/chat")
    async def chat(body: AssistantRequest, request: Request) -> StreamingResponse:
        return build_streaming_response(request, body, "chat")

    if dist_ready:
        @app.get("/", include_in_schema=False)
        async def root_redirect() -> RedirectResponse:
            return RedirectResponse(url="/taskpane.html", status_code=307)

        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="taskpane")
    else:
        @app.get("/", include_in_schema=False)
        @app.get("/taskpane.html", include_in_schema=False)
        async def taskpane_not_built() -> dict[str, Any]:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "taskpane_not_built",
                    "message": "The task pane bundle is not built. Run 'npm run build' in the add-in folder, then restart the proxy.",
                },
            )

    return app


app = create_app()
