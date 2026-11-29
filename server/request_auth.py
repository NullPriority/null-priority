from __future__ import annotations

"""Shared browser identity, CSRF, and control-plane request dependencies."""

import hmac
import os
import re
from typing import Any, Protocol

from fastapi import Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound


class PrivateResponseHeaders:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_private_headers(message: Message) -> None:
            if message["type"] == "http.response.start" and scope.get("state", {}).get("private_response"):
                headers = MutableHeaders(scope=message)
                directives = {
                    directive.strip().lower()
                    for value in headers.getlist("Cache-Control")
                    for directive in value.split(",")
                }
                if "no-store" not in directives:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_private_headers)


class RequestRuntime(Protocol):
    @property
    def store(self) -> ServerStore: ...


_COOKIE_PORT = os.environ.get("MTG_COOKIE_NAMESPACE", "")
if _COOKIE_PORT and (not re.fullmatch(r"[1-9][0-9]{0,4}", _COOKIE_PORT) or int(_COOKIE_PORT) > 65535):
    raise ValueError("MTG_COOKIE_NAMESPACE must be the public port from 1 through 65535")
_COOKIE_SUFFIX = f"_{_COOKIE_PORT}" if _COOKIE_PORT else ""
COOKIE_NAME = f"commander_guest{_COOKIE_SUFFIX}"
CSRF_COOKIE_NAME = f"commander_csrf{_COOKIE_SUFFIX}"
TAB_HEADER_NAME = "X-Commander-Tab"
TAB_COOKIE_PREFIX = f"{COOKIE_NAME}_tab_"
TAB_PROTOCOL_PREFIX = "commander.tab."
TAB_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _tab_cookie_name(tab_id: str) -> str:
    return f"{TAB_COOKIE_PREFIX}{tab_id}"


def _request_tab_id(request: Request) -> str | None:
    value = request.headers.get(TAB_HEADER_NAME, "").lower()
    return value if TAB_ID_RE.fullmatch(value) else None


def _bearer(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        return authorization[7:]
    tab_id = _request_tab_id(request)
    if tab_id:
        # A browser tab that presents a valid selector must never fall back to
        # another tab's shared legacy cookie.
        return request.cookies.get(_tab_cookie_name(tab_id))
    return request.cookies.get(COOKIE_NAME)


def _runtime(request: Request) -> RequestRuntime:
    runtime: RequestRuntime | None = request.app.state.runtime
    if runtime is None:
        raise HTTPException(
            status_code=503,
            detail="Card data is still being prepared; check /api/v1/system",
        )
    return runtime


def _guest(
    request: Request,
    runtime: RequestRuntime = Depends(_runtime),
) -> dict[str, Any]:
    request.state.private_response = True
    try:
        return runtime.store.authenticate(_bearer(request) or "")
    except StoreForbidden as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def _csrf(
    request: Request,
    x_csrf_token: str | None = Header(default=None),
) -> None:
    if request.headers.get("authorization", "").startswith("Bearer "):
        return
    cookie = request.cookies.get(CSRF_COOKIE_NAME)
    if (
        not cookie
        or not x_csrf_token
        or not hmac.compare_digest(cookie, x_csrf_token)
    ):
        raise HTTPException(status_code=403, detail="CSRF token mismatch")


def _translate_store_error(exc: BaseException) -> HTTPException:
    if isinstance(exc, StoreForbidden):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, StoreNotFound):
        return HTTPException(status_code=404, detail=str(exc.args[0]))
    if isinstance(exc, StoreConflict):
        return HTTPException(status_code=409, detail=str(exc))
    raise exc
