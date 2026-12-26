"""Request log behind GET /api/v1/request-log.

The installer smoke test reads it to prove that the desktop window really reached
this backend. Only method, path and status are kept: no query strings, headers or
bodies. The log itself and health probes are not counted.
"""

from __future__ import annotations

from collections import deque
from typing import Any

_SKIP = frozenset({"/health", "/api/v1/request-log"})
_requests: deque[dict[str, Any]] = deque(maxlen=200)
_count = 0


def snapshot() -> dict[str, Any]:
    """Total request count and the last 200 requests."""
    return {"count": _count, "requests": list(_requests)}


class RequestLogMiddleware:
    """Plain ASGI middleware, so streamed responses (/mcp) are not buffered."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in _SKIP:
            await self.app(scope, receive, send)
            return

        async def send_and_record(message):
            global _count
            if message["type"] == "http.response.start":
                _count += 1
                _requests.append({"method": scope["method"], "path": scope["path"], "status": message["status"]})
            await send(message)

        await self.app(scope, receive, send_and_record)
