"""Pure-ASGI middleware that binds a fresh RequestContext for every request."""

from __future__ import annotations

from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tivu.core import RequestContext, use_context

_MAX_CORRELATION_ID = 128


def _safe_correlation_id(value: str | None) -> str | None:
    """Return ``value`` if it is a short ASCII id, else None (no log or header injection)."""
    if not value or len(value) > _MAX_CORRELATION_ID:
        return None
    if all(ch.isascii() and (ch.isalnum() or ch in "-_.") for ch in value):
        return value
    return None


class RequestContextMiddleware:
    """Bind a :class:`~tivu.core.RequestContext` around each HTTP or WebSocket call.

    The correlation id comes from the ``header`` request header when it is a
    safe value, otherwise a new random id is used. It is echoed on HTTP
    responses. Later middleware adds tenant and user with
    :func:`tivu.core.bind_context`.
    """

    def __init__(self, app: ASGIApp, *, header: str = "X-Correlation-ID") -> None:
        self.app = app
        self.header = header

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        incoming = Headers(scope=scope).get(self.header)
        correlation_id = _safe_correlation_id(incoming) or uuid4().hex

        async def send_with_correlation_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[self.header] = correlation_id
            await send(message)

        with use_context(RequestContext(correlation_id=correlation_id)):
            await self.app(scope, receive, send_with_correlation_id)
