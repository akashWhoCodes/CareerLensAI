# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""ASGI middleware that caps upload bodies before multipart parsing."""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class UploadBodyLimitMiddleware:
    """Limit source upload bodies while leaving non-upload requests untouched."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        """Wrap an ASGI app with an upload limit.

        Args:
            app: Downstream ASGI application.
            max_bytes: Maximum multipart body size including form overhead.
        """
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Reject oversized source uploads before the endpoint parses multipart data."""
        path = scope.get("path", "")
        is_upload = scope.get("method") == "POST" and (
            path == "/api/v1/sources" or path.endswith("/retry-upload")
        )
        if scope.get("type") != "http" or not is_upload:
            await self.app(scope, receive, send)
            return

        content_length = next(
            (
                value
                for key, value in scope.get("headers", [])
                if key.lower() == b"content-length"
            ),
            None,
        )
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await self._send_too_large(scope, receive, send)
                    return
            except ValueError:
                await self._send_too_large(scope, receive, send)
                return

        received = 0
        response_sent = False

        async def send_limited(message: Message) -> None:
            """Ignore downstream parse errors after the safe 413 was sent."""
            if not response_sent:
                await send(message)

        async def receive_limited() -> Message:
            """Count streamed request bytes and stop once the limit is exceeded."""
            nonlocal received, response_sent
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    response_sent = True
                    await self._send_too_large(scope, receive, send)
                    return {"type": "http.disconnect"}
            return message

        await self.app(scope, receive_limited, send_limited)

    async def _send_too_large(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Send the stable 413 response for invalid or oversized content length."""
        response = JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "request_too_large",
                    "message": "The upload exceeds the request limit.",
                }
            },
        )
        await response(scope, receive, send)
