from __future__ import annotations

from time import perf_counter_ns

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send


MAX_HTTP_BODY_BYTES = 16 * 1024 * 1024
_TOO_LARGE = "Request body exceeds the size limit"


class RequestBodyLimit:
    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_HTTP_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if scope["method"] == "POST" and "/api/v1/games/" in scope["path"] and scope["path"].endswith("/commands"):
            scope.setdefault("state", {})["command_intake_started_ns"] = perf_counter_ns()

        content_length = Headers(scope=scope).get("content-length", "0")
        try:
            declared_bytes = int(content_length)
        except ValueError:
            declared_bytes = 0
        limit = self.max_bytes
        path = scope["path"]
        if path == "/api/v1/me/personal-models" or path.startswith("/api/v1/me/personal-models/"):
            limit = min(limit, 32 * 1024)
        if declared_bytes > limit:
            response = JSONResponse({"detail": _TOO_LARGE}, status_code=413)
            await response(scope, receive, send)
            return

        read_bytes = 0

        async def receive_bounded() -> Message:
            nonlocal read_bytes
            message = await receive()
            if message["type"] == "http.request":
                read_bytes += len(message.get("body", b""))
                if read_bytes > limit:
                    raise HTTPException(status_code=413, detail=_TOO_LARGE)
            return message

        await self.app(scope, receive_bounded, send)
