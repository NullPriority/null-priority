from __future__ import annotations

"""Shared browser identity, CSRF, and control-plane request dependencies."""

import hmac
import os
import re
from typing import Annotated, Any, Protocol
from urllib.parse import urlsplit

from fastapi import Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

NO_STORE = "no-store"
PRIVATE_NO_STORE = "private, no-store"


def no_store(response: Response) -> None:
    """Mark a response as uncacheable without replacing its builder."""
    response.headers["Cache-Control"] = NO_STORE


def private_no_store(response: Response) -> None:
    """Mark a response as private and uncacheable without replacing its builder."""
    response.headers["Cache-Control"] = PRIVATE_NO_STORE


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


def private_json(payload: Any, *, status: int = 200) -> JSONResponse:
    """Return a JSON response that must not be stored by shared or browser caches."""
    return JSONResponse(payload, status_code=status, headers={"Cache-Control": PRIVATE_NO_STORE})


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
HEX_ID_32_PATTERN = r"^[0-9a-f]{32}$"
SHA256_HEX_PATTERN = r"^[0-9a-f]{64}$"
ORACLE_UUID_PATTERN = r"^[0-9a-f-]{36}$"
HEX_ID_32_RE = re.compile(HEX_ID_32_PATTERN)
SHA256_HEX_RE = re.compile(SHA256_HEX_PATTERN)
ORACLE_UUID_RE = re.compile(ORACLE_UUID_PATTERN)
HexId32 = Annotated[str, StringConstraints(pattern=HEX_ID_32_PATTERN)]
Sha256Hex = Annotated[str, StringConstraints(pattern=SHA256_HEX_PATTERN)]
OracleUuid = Annotated[str, StringConstraints(pattern=ORACLE_UUID_PATTERN)]
TAB_ID_RE = HEX_ID_32_RE


def _http_origin(value: str) -> tuple[str, str, int] | None:
    try:
        url = urlsplit(value)
        if (url.scheme not in {"http", "https"} or url.hostname is None
                or url.username is not None or url.password is not None
                or url.path or url.query or url.fragment):
            return None
        port = url.port
        return url.scheme, url.hostname, port if port is not None else (443 if url.scheme == "https" else 80)
    except ValueError:
        return None


def same_http_origin(origin: str, expected: str) -> bool:
    """Compare browser origins by scheme, host, and effective port."""
    parsed = _http_origin(origin)
    return parsed is not None and parsed == _http_origin(expected)


def _websocket_origin_allowed(
    origin: str | None,
    host: str,
    scheme: str,
    configured_origins: tuple[str, ...],
) -> bool:
    if origin is None or origin in configured_origins:
        return True
    http_scheme = {"ws": "http", "wss": "https", "http": "http", "https": "https"}.get(scheme)
    return http_scheme is not None and same_http_origin(origin, f"{http_scheme}://{host}")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RevisionCheck(StrictModel):
    deck_revision: Sha256Hex


def _tab_cookie_name(tab_id: str) -> str:
    return f"{TAB_COOKIE_PREFIX}{tab_id}"


def _request_tab_id(request: Request) -> str | None:
    values = request.headers.getlist(TAB_HEADER_NAME)
    if not values:
        return None
    if len(values) != 1 or not TAB_ID_RE.fullmatch(values[0].lower()):
        # An invalid selector must not select the last player via a shared cookie.
        raise HTTPException(400, "Invalid browser tab")
    return values[0].lower()


def _bearer(request: Request) -> str | None:
    headers = request.headers.getlist("authorization")
    if headers:
        if len(headers) != 1 or not headers[0].startswith("Bearer "):
            return None
        return headers[0][7:]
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
        or not cookie.isascii()
        or not x_csrf_token.isascii()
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
