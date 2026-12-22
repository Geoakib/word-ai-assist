from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from .config import Settings
from .provider_config import requires_api_key

logger = logging.getLogger("word_assist.provider")

_RETRYABLE_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
_CONTEXT_LENGTH_RE = re.compile(
    r"context[ _-]?(?:length|window)|too many tokens|maximum context|token limit|"
    r"context_length_exceeded|reduce the length of the messages|prompt is too long",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ProviderState:
    provider: str
    base_url: str
    model: str
    protocol: str
    api_key: str


@dataclass(frozen=True, slots=True)
class TextDelta:
    text: str


@dataclass(frozen=True, slots=True)
class UsageUpdate:
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class FinishUpdate:
    reason: str | None = None


UpstreamEvent = TextDelta | UsageUpdate | FinishUpdate


class ProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "upstream_error",
        status: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after

    def to_public(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "code": self.code,
            "message": self.message,
            "retryable": bool(self.retryable),
        }
        if self.status is not None:
            payload["upstream_status"] = self.status
        return payload


class ProviderClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.settings = settings
        initial_protocol = settings.resolve_protocol() if settings.api_base_url and settings.model else "chat"
        self._state = ProviderState(
            provider=settings.provider_name or "Custom",
            base_url=settings.api_base_url,
            model=settings.model,
            protocol=initial_protocol,
            api_key=settings.api_key,
        )
        self._sleep = sleep
        timeout = httpx.Timeout(
            connect=settings.connect_timeout_seconds,
            read=settings.timeout_seconds,
            write=30.0,
            pool=settings.connect_timeout_seconds,
        )
        self._http = httpx.AsyncClient(
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            headers={"User-Agent": "word-ai-assist-proxy/1.0"},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def state(self) -> ProviderState:
        return self._state

    @property
    def protocol(self) -> str:
        return self._state.protocol

    @property
    def model(self) -> str:
        return self._state.model

    @property
    def provider(self) -> str:
        return self._state.provider

    @property
    def base_url(self) -> str:
        return self._state.base_url

    @property
    def api_key_configured(self) -> bool:
        return bool(self._state.api_key)

    @property
    def key_required(self) -> bool:
        return requires_api_key(self._state.base_url)

    @property
    def configured(self) -> bool:
        return bool(
            self._state.base_url
            and self._state.model
            and self._state.protocol in {"chat", "messages"}
            and (self._state.api_key or not self.key_required)
        )

    def update_provider(
        self,
        *,
        provider: str,
        base_url: str,
        model: str,
        protocol: str,
        api_key: str,
    ) -> None:
        """Hot-swap provider settings after a validated local save; never log the key."""
        self._state = ProviderState(
            provider=provider,
            base_url=base_url,
            model=model,
            protocol=protocol,
            api_key=api_key,
        )

    # ------------------------------------------------------------------ request building

    def _endpoint_for(self, base_url: str, protocol: str, suffix: str | None = None) -> str:
        path_suffix = suffix if suffix is not None else ("/messages" if protocol == "messages" else "/chat/completions")
        parsed = urlsplit(base_url)
        path = f"{parsed.path.rstrip('/')}{path_suffix}"
        return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))

    def _endpoint(self, protocol: str) -> str:
        return self._endpoint_for(self._state.base_url, protocol)

    @staticmethod
    def _headers_for(protocol: str, api_key: str, session_id: str, *, stream: bool) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
            # Generic conversation-affinity hint. Providers that do not use it ignore it.
            "session-id": session_id,
        }
        if protocol == "messages":
            headers["anthropic-version"] = "2023-06-01"
            if api_key:
                headers["x-api-key"] = api_key
        elif api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def _headers(self, protocol: str, session_id: str, *, stream: bool) -> dict[str, str]:
        return self._headers_for(protocol, self._state.api_key, session_id, stream=stream)

    @staticmethod
    def _normalize_turns(messages: list[dict[str, str]], protocol: str) -> list[dict[str, str]]:
        normalized: list[dict[str, str]] = []
        for message in messages:
            role = message.get("role")
            content = message.get("content", "")
            if role not in {"user", "assistant"} or not content.strip():
                continue
            if normalized and normalized[-1]["role"] == role:
                normalized[-1] = {"role": role, "content": normalized[-1]["content"] + "\n\n" + content}
            else:
                normalized.append({"role": role, "content": content})
        if protocol == "messages":
            while normalized and normalized[0]["role"] != "user":
                normalized.pop(0)
        if not normalized:
            normalized = [{"role": "user", "content": "(empty request)"}]
        return normalized

    def _payload(
        self,
        protocol: str,
        system: str,
        messages: list[dict[str, str]],
        *,
        stream: bool,
        max_tokens_override: int | None = None,
    ) -> dict[str, Any]:
        turns = self._normalize_turns(messages, protocol)
        temperature = self.settings.temperature
        max_tokens = max_tokens_override if max_tokens_override is not None else self.settings.max_tokens
        if protocol == "messages":
            payload: dict[str, Any] = {
                "model": self._state.model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": turns,
                "stream": stream,
            }
            if temperature is not None and temperature <= 1.0:
                payload["temperature"] = temperature
            return payload

        payload = {
            "model": self._state.model,
            "messages": [{"role": "system", "content": system}, *turns],
            "stream": stream,
            "max_tokens": max_tokens,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        return payload

    # ------------------------------------------------------------------ error helpers

    def _redact(self, text: str, extra_secret: str = "") -> str:
        for key in (self._state.api_key, extra_secret):
            if key:
                text = text.replace(key, "[REDACTED]")
        return text

    @staticmethod
    def _retry_after(headers: httpx.Headers) -> float | None:
        raw = headers.get("retry-after")
        if not raw:
            return None
        try:
            value = float(raw.strip())
        except ValueError:
            return None
        return max(0.0, min(value, 15.0))

    @staticmethod
    def _redirect_error(status: int) -> ProviderError:
        return ProviderError(
            f"The AI provider returned a redirect (HTTP {status}). Configure API_BASE_URL with the final endpoint URL; "
            "the proxy intentionally does not forward credentials across redirects.",
            code="upstream_redirect",
            status=status,
            retryable=False,
        )

    @staticmethod
    def _parse_buffered_sse_data(text: str) -> list[str]:
        blocks: list[str] = []
        data_lines: list[str] = []
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if not line:
                if data_lines:
                    blocks.append("\n".join(data_lines))
                    data_lines = []
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                value = line[5:]
                data_lines.append(value[1:] if value.startswith(" ") else value)
        if data_lines:
            blocks.append("\n".join(data_lines))
        return blocks

    def _error_from_response(
        self,
        response: httpx.Response,
        body: bytes,
        protocol: str,
        *,
        secret: str = "",
    ) -> ProviderError:
        status = response.status_code
        raw_message = ""
        code = ""
        try:
            parsed = json.loads(body.decode("utf-8", errors="replace"))
            if isinstance(parsed, dict):
                error = parsed.get("error")
                if isinstance(error, dict):
                    raw_message = str(error.get("message") or "")
                    code = str(error.get("code") or error.get("type") or "")
                elif isinstance(error, str):
                    raw_message = error
                if not raw_message:
                    raw_message = str(parsed.get("message") or "")
        except (ValueError, TypeError):
            raw_message = body.decode("utf-8", errors="replace")[:300]

        raw_message = self._redact(raw_message.strip(), extra_secret=secret)[:600]
        if not code:
            code = f"http_{status}"

        if status == 401:
            message = "The AI provider rejected the API key (401). Check the key in Connect API and try again."
            code = "authentication_error"
        elif status in {400, 413, 422} and (
            code.lower() in {"context_length_exceeded", "context_window_exceeded"}
            or _CONTEXT_LENGTH_RE.search(raw_message)
        ):
            message = (
                "The request exceeded the AI provider's context window. Use a narrower scope, lower "
                "MAX_CONTEXT_CHARS or API_CONTEXT_WINDOW_TOKENS, or choose a model with a larger context window."
            )
            if raw_message:
                message += f" Provider message: {raw_message[:240]}"
            code = "context_length_exceeded"
        elif not raw_message:
            message = f"The AI provider returned HTTP {status}."
        else:
            message = raw_message

        return ProviderError(
            message,
            code=code,
            status=status,
            retryable=status in _RETRYABLE_STATUSES,
            retry_after=self._retry_after(response.headers),
        )

    def _transport_error(self, exc: Exception) -> ProviderError:
        if isinstance(exc, httpx.TimeoutException):
            message = "The AI provider timed out. Increase API_TIMEOUT_SECONDS or try a shorter scope."
        else:
            message = "Could not reach the AI provider. Check API_BASE_URL and your network connection."
        return ProviderError(message, code="upstream_unavailable", retryable=True)

    def _retry_delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return retry_after
        return max(0.0, self.settings.retry_backoff_seconds * (2**attempt))

    # ------------------------------------------------------------------ streaming

    @staticmethod
    async def _iter_sse_data(response: httpx.Response) -> AsyncIterator[str]:
        data_lines: list[str] = []
        async for line in response.aiter_lines():
            if line == "":
                if data_lines:
                    yield "\n".join(data_lines)
                    data_lines = []
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                value = line[5:]
                if value.startswith(" "):
                    value = value[1:]
                data_lines.append(value)
        if data_lines:
            yield "\n".join(data_lines)

    @staticmethod
    def _content_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and isinstance(item.get("text"), str):
                    if item.get("type") in {None, "text", "output_text"}:
                        parts.append(item["text"])
            return "".join(parts)
        return ""

    @staticmethod
    def _is_done_data(data: str) -> bool:
        return data.strip() == "[DONE]"

    @staticmethod
    def _completion_finish_reason(protocol: str, obj: Any) -> str:
        if not isinstance(obj, dict):
            return "stop"
        if protocol == "messages":
            reason = obj.get("stop_reason")
        else:
            choices = obj.get("choices")
            reason = choices[0].get("finish_reason") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
        return reason.strip() if isinstance(reason, str) and reason.strip() else "stop"

    def _parse_stream_data(self, protocol: str, data: str) -> list[UpstreamEvent]:
        stripped = data.strip()
        if not stripped or stripped == "[DONE]":
            return []
        try:
            obj = json.loads(stripped)
        except ValueError as exc:
            raise ProviderError(
                "The AI provider returned a malformed streaming event.",
                code="invalid_upstream_stream",
                retryable=False,
            ) from exc
        if not isinstance(obj, dict):
            return []

        if obj.get("type") == "error" or (isinstance(obj.get("error"), (dict, str)) and protocol == "chat"):
            error = obj.get("error") if isinstance(obj.get("error"), dict) else obj
            raw_code = str(error.get("code") or error.get("type") or "upstream_error")
            raw_message = str(error.get("message") or "The AI provider reported a streaming error.")
            raise ProviderError(
                self._redact(raw_message)[:600],
                code=raw_code,
                retryable=raw_code in {"overloaded_error", "api_error", "rate_limit_error", "server_error"},
            )

        events: list[UpstreamEvent] = []

        if protocol == "messages":
            event_type = obj.get("type")
            if event_type == "message_start":
                message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
                if usage:
                    events.append(
                        UsageUpdate(
                            input_tokens=_as_int(usage.get("input_tokens")),
                            output_tokens=_as_int(usage.get("output_tokens")),
                        )
                    )
            elif event_type == "content_block_start":
                block = obj.get("content_block") if isinstance(obj.get("content_block"), dict) else {}
                if block.get("type") == "text" and isinstance(block.get("text"), str) and block["text"]:
                    events.append(TextDelta(block["text"]))
            elif event_type == "content_block_delta":
                delta = obj.get("delta") if isinstance(obj.get("delta"), dict) else {}
                if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str) and delta["text"]:
                    events.append(TextDelta(delta["text"]))
            elif event_type == "message_delta":
                usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
                if usage:
                    events.append(
                        UsageUpdate(
                            input_tokens=_as_int(usage.get("input_tokens")),
                            output_tokens=_as_int(usage.get("output_tokens")),
                        )
                    )
                delta = obj.get("delta") if isinstance(obj.get("delta"), dict) else {}
                stop_reason = delta.get("stop_reason")
                if isinstance(stop_reason, str) and stop_reason:
                    events.append(FinishUpdate(stop_reason))
            elif event_type == "message_stop":
                events.append(FinishUpdate(None))
            return events

        usage = obj.get("usage")
        if isinstance(usage, dict):
            events.append(
                UsageUpdate(
                    input_tokens=_as_int(usage.get("prompt_tokens") or usage.get("input_tokens")),
                    output_tokens=_as_int(usage.get("completion_tokens") or usage.get("output_tokens")),
                )
            )

        choices = obj.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
                text = self._content_text(delta.get("content"))
                if text:
                    events.append(TextDelta(text))
                finish_reason = choice.get("finish_reason")
                if isinstance(finish_reason, str) and finish_reason:
                    events.append(FinishUpdate(finish_reason))
        return events

    async def stream_chat(
        self,
        system: str,
        messages: list[dict[str, str]],
        session_id: str,
        *,
        max_tokens_override: int | None = None,
    ) -> AsyncIterator[UpstreamEvent]:
        protocol = self.protocol
        url = self._endpoint(protocol)
        payload = self._payload(protocol, system, messages, stream=True, max_tokens_override=max_tokens_override)
        headers = self._headers(protocol, session_id, stream=True)
        attempts = self.settings.max_retries + 1

        for attempt in range(attempts):
            emitted_text = False
            emitted_terminal = False
            try:
                async with self._http.stream("POST", url, headers=headers, json=payload) as response:
                    if 300 <= response.status_code < 400:
                        raise self._redirect_error(response.status_code)
                    if response.status_code >= 400:
                        body = await response.aread()
                        error = self._error_from_response(response, body, protocol)
                        if error.retryable and attempt < attempts - 1:
                            delay = self._retry_delay(attempt, error.retry_after)
                            logger.warning(
                                "upstream HTTP %s (%s); retrying in %.2fs (attempt %s/%s)",
                                error.status, error.code, delay, attempt + 1, attempts,
                            )
                            await self._sleep(delay)
                            continue
                        raise error

                    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if "text/event-stream" not in content_type:
                        body = await response.aread()
                        body_text = body.decode("utf-8", errors="replace")
                        buffered_sse = self._parse_buffered_sse_data(body_text)
                        if buffered_sse:
                            for data in buffered_sse:
                                if self._is_done_data(data):
                                    emitted_terminal = True
                                    continue
                                for event in self._parse_stream_data(protocol, data):
                                    if isinstance(event, TextDelta) and event.text:
                                        emitted_text = True
                                    elif isinstance(event, FinishUpdate):
                                        emitted_terminal = True
                                    yield event
                            if not emitted_terminal:
                                raise ProviderError(
                                    "The AI provider ended the response before sending a completion marker. "
                                    "The reply may be incomplete; nothing was changed.",
                                    code="incomplete_upstream_stream",
                                    retryable=not emitted_text,
                                )
                            return

                        if "application/json" in content_type or body_text.lstrip().startswith("{"):
                            try:
                                obj = json.loads(body_text)
                            except ValueError as exc:
                                raise ProviderError(
                                    "The AI provider returned a non-SSE response whose JSON could not be parsed. "
                                    "Check API_BASE_URL and the protocol setting.",
                                    code="invalid_upstream_response",
                                    status=response.status_code,
                                    retryable=False,
                                ) from exc
                            usage = obj.get("usage") if isinstance(obj, dict) else None
                            if isinstance(usage, dict):
                                if protocol == "messages":
                                    yield UsageUpdate(
                                        input_tokens=_as_int(usage.get("input_tokens")),
                                        output_tokens=_as_int(usage.get("output_tokens")),
                                    )
                                else:
                                    yield UsageUpdate(
                                        input_tokens=_as_int(usage.get("prompt_tokens") or usage.get("input_tokens")),
                                        output_tokens=_as_int(usage.get("completion_tokens") or usage.get("output_tokens")),
                                    )
                            text = self._extract_completion_text(protocol, obj)
                            finish = self._completion_finish_reason(protocol, obj)
                            if text:
                                emitted_text = True
                                yield TextDelta(text)
                            emitted_terminal = True
                            yield FinishUpdate(finish)
                            return

                        label = content_type or "an unknown content type"
                        raise ProviderError(
                            f"The AI provider returned {label} instead of an event stream (HTTP {response.status_code}). "
                            "Check API_BASE_URL and the protocol setting.",
                            code="invalid_upstream_content_type",
                            status=response.status_code,
                            retryable=False,
                        )

                    async for data in self._iter_sse_data(response):
                        if self._is_done_data(data):
                            emitted_terminal = True
                            continue
                        for event in self._parse_stream_data(protocol, data):
                            if isinstance(event, TextDelta) and event.text:
                                emitted_text = True
                            elif isinstance(event, FinishUpdate):
                                emitted_terminal = True
                            yield event
                    if not emitted_terminal:
                        raise ProviderError(
                            "The AI provider closed the stream before sending a completion marker. "
                            "The reply may be incomplete; nothing was changed.",
                            code="incomplete_upstream_stream",
                            retryable=not emitted_text,
                        )
                    return
            except ProviderError as exc:
                if exc.retryable and not emitted_text and not emitted_terminal and attempt < attempts - 1:
                    delay = self._retry_delay(attempt, exc.retry_after)
                    logger.warning(
                        "upstream error %s; retrying in %.2fs (attempt %s/%s)",
                        exc.code, delay, attempt + 1, attempts,
                    )
                    await self._sleep(delay)
                    continue
                raise
            except httpx.TransportError as exc:
                error = self._transport_error(exc)
                if not emitted_text and not emitted_terminal and attempt < attempts - 1:
                    delay = self._retry_delay(attempt, None)
                    logger.warning(
                        "%s; retrying in %.2fs (attempt %s/%s)",
                        type(exc).__name__, delay, attempt + 1, attempts,
                    )
                    await self._sleep(delay)
                    continue
                raise error from exc

    # ------------------------------------------------------------------ model discovery

    async def list_models(
        self,
        *,
        base_url: str | None = None,
        protocol: str | None = None,
        api_key: str | None = None,
    ) -> list[str]:
        """Fetch available model IDs using either saved or candidate credentials."""
        effective_base = base_url if base_url is not None else self._state.base_url
        effective_protocol = protocol if protocol is not None else self.protocol
        effective_key = api_key if api_key is not None else self._state.api_key
        url = self._endpoint_for(effective_base, effective_protocol, "/models")
        headers = self._headers_for(effective_protocol, effective_key, "models-list", stream=False)
        timeout = max(1.0, min(15.0, self.settings.timeout_seconds))
        try:
            response = await self._http.get(url, headers=headers, timeout=timeout)
        except httpx.TransportError as exc:
            raise self._transport_error(exc) from exc

        if 300 <= response.status_code < 400:
            raise self._redirect_error(response.status_code)
        if response.status_code in {404, 405}:
            raise ProviderError(
                "The provider does not expose a model-list endpoint (/models). Enter the Model ID manually.",
                code="models_unavailable",
                status=response.status_code,
                retryable=False,
            )
        if response.status_code >= 400:
            raise self._error_from_response(
                response,
                response.content,
                effective_protocol,
                secret=effective_key,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            label = content_type or "a non-JSON response"
            raise ProviderError(
                f"The provider returned {label} instead of a JSON model list. Enter the Model ID manually.",
                code="invalid_upstream_response",
                status=response.status_code,
                retryable=False,
            ) from exc

        if isinstance(payload, dict) and payload.get("error"):
            error = payload.get("error")
            if isinstance(error, dict):
                message = error.get("message") or "The provider returned a model-list error."
                code = error.get("code") or error.get("type") or "models_unavailable"
            else:
                message = error
                code = "models_unavailable"
            raise ProviderError(
                self._redact(str(message), extra_secret=effective_key)[:600],
                code=str(code),
                status=response.status_code,
                retryable=False,
            )

        raw_models: Any = None
        if isinstance(payload, dict):
            raw_models = payload.get("data")
            if raw_models is None:
                raw_models = payload.get("models")
        if not isinstance(raw_models, list):
            raise ProviderError(
                "The provider returned an unexpected model-list shape. Enter the Model ID manually.",
                code="invalid_upstream_response",
                status=response.status_code,
                retryable=False,
            )

        model_ids: set[str] = set()
        for item in raw_models:
            candidate: Any = None
            if isinstance(item, str):
                candidate = item
            elif isinstance(item, dict):
                candidate = item.get("id") or item.get("name") or item.get("model")
            if isinstance(candidate, str) and candidate.strip():
                model_ids.add(candidate.strip())
        return sorted(model_ids, key=str.lower)[:500]

    # ------------------------------------------------------------------ non-streaming (repair)

    async def complete(
        self,
        system: str,
        messages: list[dict[str, str]],
        session_id: str,
        *,
        max_tokens: int | None = None,
    ) -> str:
        text, _ = await self.complete_with_finish(system, messages, session_id, max_tokens=max_tokens)
        return text

    async def complete_with_finish(
        self,
        system: str,
        messages: list[dict[str, str]],
        session_id: str,
        *,
        max_tokens: int | None = None,
    ) -> tuple[str, str]:
        protocol = self.protocol
        url = self._endpoint(protocol)
        payload = self._payload(protocol, system, messages, stream=False, max_tokens_override=max_tokens)
        headers = self._headers(protocol, session_id, stream=False)
        attempts = self.settings.max_retries + 1

        for attempt in range(attempts):
            try:
                response = await self._http.post(url, headers=headers, json=payload)
            except httpx.TransportError as exc:
                error = self._transport_error(exc)
                if attempt < attempts - 1:
                    delay = self._retry_delay(attempt, None)
                    logger.warning(
                        "%s during completion; retrying in %.2fs (attempt %s/%s)",
                        type(exc).__name__, delay, attempt + 1, attempts,
                    )
                    await self._sleep(delay)
                    continue
                raise error from exc

            if 300 <= response.status_code < 400:
                raise self._redirect_error(response.status_code)
            if response.status_code >= 400:
                error = self._error_from_response(response, response.content, protocol)
                if error.retryable and attempt < attempts - 1:
                    delay = self._retry_delay(attempt, error.retry_after)
                    await self._sleep(delay)
                    continue
                raise error

            try:
                obj = response.json()
            except ValueError as exc:
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                label = content_type or "a non-JSON response"
                raise ProviderError(
                    f"The AI provider returned {label} instead of JSON (HTTP {response.status_code}). "
                    "Check API_BASE_URL and the protocol setting.",
                    code="invalid_upstream_response",
                    status=response.status_code,
                    retryable=False,
                ) from exc
            text = self._extract_completion_text(protocol, obj)
            return text, self._completion_finish_reason(protocol, obj)

        raise ProviderError("AI provider request failed after retries.", code="upstream_error", retryable=True)

    def _extract_completion_text(self, protocol: str, obj: Any) -> str:
        if not isinstance(obj, dict):
            raise ProviderError(
                "The AI provider returned an unexpected completion shape.",
                code="invalid_upstream_response",
                retryable=False,
            )
        if obj.get("type") == "error" or isinstance(obj.get("error"), dict):
            error = obj.get("error") if isinstance(obj.get("error"), dict) else obj
            raise ProviderError(
                self._redact(str(error.get("message") or "The AI provider returned an error."))[:600],
                code=str(error.get("code") or error.get("type") or "upstream_error"),
                retryable=False,
            )

        if protocol == "messages":
            content = obj.get("content")
            if not isinstance(content, list):
                raise ProviderError(
                    "The AI provider returned an unexpected Anthropic completion shape.",
                    code="invalid_upstream_response",
                    retryable=False,
                )
            text = "".join(
                block.get("text", "")
                for block in content
                if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
            )
            return text

        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError(
                "The AI provider returned no completion choices.",
                code="invalid_upstream_response",
                retryable=False,
            )
        message = choices[0].get("message") if isinstance(choices[0].get("message"), dict) else {}
        text = self._content_text(message.get("content"))
        if not text and isinstance(choices[0].get("text"), str):
            text = choices[0]["text"]
        return text


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None
