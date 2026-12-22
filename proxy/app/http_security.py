from __future__ import annotations

import json
from typing import Any

Scope = dict[str, Any]
Message = dict[str, Any]
Receive = Any
Send = Any


CSP_VALUE = (
    "default-src 'self'; "
    "script-src 'self' https://appsforoffice.microsoft.com; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'none'"
)
SECURITY_HEADERS = (
    (b"content-security-policy", CSP_VALUE.encode("ascii")),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
)


class SecurityHeadersMiddleware:
    """Attach baseline browser security headers (including CSP) to every response."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                present = {name.lower() for name, _ in headers}
                for name, value in SECURITY_HEADERS:
                    if name not in present:
                        headers.append((name, value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


async def _send_error(send: Send, status: int, code: str, message: str) -> None:
    payload = json.dumps({"detail": {"code": code, "message": message}}, separators=(",", ":")).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": payload, "more_body": False})


def _host_header(scope: Scope) -> str:
    for name, value in scope.get("headers", []):
        if name.lower() == b"host":
            return value.decode("latin-1")
    return ""


def _normalize_host_header(raw: str) -> str:
    host = raw.strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        end = host.find("]")
        return host[: end + 1] if end != -1 else host
    if host.count(":") == 1:
        name, port = host.rsplit(":", 1)
        if port.isdigit():
            return name
    return host.rstrip(".")


class HostHeaderMiddleware:
    """Reject HTTP requests whose Host header is not the local proxy host.

    This blocks DNS-rebinding requests that resolve a remote hostname to loopback.
    Starlette's built-in TrustedHostMiddleware splits IPv6 hosts on ':', so this
    implementation handles bracketed IPv6 explicitly. When an operator explicitly
    opts into remote binding, host validation is intentionally bypassed.
    """

    def __init__(self, app: Any, *, allowed_hosts: set[str], allow_any: bool = False) -> None:
        self.app = app
        self.allowed_hosts = {host.strip().lower() for host in allowed_hosts if host.strip()}
        self.allow_any = allow_any

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or self.allow_any:
            await self.app(scope, receive, send)
            return
        normalized = _normalize_host_header(_host_header(scope))
        if normalized and normalized in self.allowed_hosts:
            await self.app(scope, receive, send)
            return
        await _send_error(
            send,
            400,
            "invalid_host",
            "The Host header is not allowed for the local Word AI Assist proxy.",
        )


class BodySizeLimitMiddleware:
    """Reject requests larger than max_bytes with HTTP 413 before parsing them."""

    def __init__(self, app: Any, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = int(max_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    declared = int(value.decode("ascii"))
                except ValueError:
                    break
                if declared > self.max_bytes:
                    await _send_error(
                        send,
                        413,
                        "request_too_large",
                        f"Request body exceeds the local proxy limit of {self.max_bytes} bytes.",
                    )
                    return
                break

        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            message_type = message.get("type")
            if message_type == "http.disconnect":
                return
            if message_type != "http.request":
                continue
            chunk = message.get("body", b"") or b""
            total += len(chunk)
            if total > self.max_bytes:
                await _send_error(
                    send,
                    413,
                    "request_too_large",
                    f"Request body exceeds the local proxy limit of {self.max_bytes} bytes.",
                )
                return
            if chunk:
                chunks.append(chunk)
            if not message.get("more_body", False):
                break

        full_body = b"".join(chunks)
        replayed = False

        async def replay_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": full_body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)
