from __future__ import annotations

"""Guest credentials, optional Discord sign-in, and the caller's settings."""

import asyncio
from datetime import datetime, timezone
import hmac
import re
import secrets
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field, field_validator

from .discord_auth import (
    CALLBACK_PATH as DISCORD_CALLBACK_PATH,
    ISSUER as DISCORD_ISSUER,
    STATE_COOKIE as DISCORD_STATE_COOKIE,
    DiscordOAuthFailure,
    DiscordOAuthSettings,
    exchange_discord_identity,
)
from .request_auth import (
    COOKIE_NAME, CSRF_COOKIE_NAME, NO_STORE, TAB_ID_RE, RequestRuntime, StrictModel, _COOKIE_SUFFIX,
    _bearer, _csrf, _guest, _request_tab_id, _runtime, _tab_cookie_name, _translate_store_error, no_store,
)
from .store import DiscordAttemptExpired, StoreConflict, StoreForbidden, discord_browser_proof
from .table_settings import TableSettingsPatch

_DISCORD_CALLBACK_HEADERS = {"Cache-Control": NO_STORE, "Referrer-Policy": "no-referrer"}
_DISCORD_STATE_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
_DISCORD_LEGACY_COOKIE = DISCORD_STATE_COOKIE + _COOKIE_SUFFIX
_DISCORD_SESSION_MAX_AGE = 7 * 24 * 60 * 60
DiscordFailure = Literal["unavailable", "invalid", "expired", "canceled", "provider", "account"]


def _discord_callback_error(
    request: Request, status_code: int, detail: str, result: DiscordFailure,
) -> Response:
    if request.headers.get("sec-fetch-mode") == "navigate" or "text/html" in request.headers.get("accept", "").lower():
        return RedirectResponse(f"/?discord_error={result}", status_code=303, headers=_DISCORD_CALLBACK_HEADERS)
    return JSONResponse({"detail": detail}, status_code=status_code, headers=_DISCORD_CALLBACK_HEADERS)


def _discord_tab_cookie(tab_id: str) -> str:
    return _DISCORD_LEGACY_COOKIE + "_tab_" + tab_id


def _signed_out_tab_cookie(tab_id: str) -> str:
    return f"{COOKIE_NAME}_signed_out_{tab_id}"


class AccountRouteSettings(Protocol):
    @property
    def secure_cookies(self) -> bool: ...

    @property
    def discord_oauth(self) -> DiscordOAuthSettings | None: ...


def _discord_session_cookie(resolved: AccountRouteSettings) -> tuple[str, bool]:
    oauth = resolved.discord_oauth
    secure = resolved.secure_cookies or (oauth is not None and urlsplit(oauth.callback).scheme == "https")
    prefix = "__Host-" if secure else ""
    return f"{prefix}commander_discord_session{_COOKIE_SUFFIX}", secure


def _restore_tab(request: Request, resolved: AccountRouteSettings) -> str | None:
    if "authorization" in request.headers or request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        return None
    if (origin := request.headers.get("origin")) is not None:
        if resolved.discord_oauth is None:
            return None
        callback = urlsplit(resolved.discord_oauth.callback)
        if origin != f"{callback.scheme}://{callback.netloc}":
            return None
    return _request_tab_id(request)


class DiscordStartRequest(StrictModel):
    link_current: bool = Field(default=False, strict=True)


class GuestRequest(StrictModel):
    display_name: str = Field(min_length=1, max_length=40, pattern=r"^[^\x00-\x1f]+$")

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Display name cannot be blank")
        return normalized


def _register_discord_routes(app: FastAPI, resolved: AccountRouteSettings) -> None:
    @app.get("/api/v1/auth/providers")
    async def authentication_providers(response: Response) -> dict[str, bool]:
        no_store(response)
        return {"discord": resolved.discord_oauth is not None}

    @app.post("/api/v1/auth/discord/start")
    async def begin_discord_sign_in(
        body: DiscordStartRequest,
        request: Request,
        response: Response,
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, str]:
        oauth = resolved.discord_oauth
        if oauth is None:
            raise HTTPException(404, "Discord sign-in is unavailable")
        callback = urlsplit(oauth.callback)
        if request.headers.get("origin") != f"{callback.scheme}://{callback.netloc}":
            raise HTTPException(403, "Discord sign-in must start on the configured Null Priority site")
        tab_id = _request_tab_id(request)
        if tab_id is None:
            raise HTTPException(400, "Discord sign-in requires an active browser tab")
        link_credential = None
        if body.link_current:
            if "authorization" in request.headers:
                raise HTTPException(403, "Link Discord from the browser session for this player")
            _csrf(request, request.headers.get("X-CSRF-Token"))
            link_credential = _bearer(request) or ""
        try:
            state, verifier = runtime.store.create_discord_attempt(tab_id=tab_id, link_credential=link_credential)
        except StoreForbidden as exc:
            raise HTTPException(401, str(exc)) from exc
        response.set_cookie(
            _discord_tab_cookie(tab_id), discord_browser_proof(state, verifier), max_age=8 * 60, httponly=True,
            secure=callback.scheme == "https", samesite="lax", path=DISCORD_CALLBACK_PATH,
        )
        no_store(response)
        return {"authorization_url": oauth.authorize_url(state=state, verifier=verifier)}

    @app.get(DISCORD_CALLBACK_PATH)
    async def complete_discord_sign_in(request: Request) -> Response:
        oauth = resolved.discord_oauth
        if oauth is None:
            return _discord_callback_error(request, 404, "Discord sign-in is unavailable", "unavailable")
        query = request.query_params
        state, code, issuer = query.get("state"), query.get("code"), query.get("iss")
        if (any(len(query.getlist(key)) > 1 for key in ("state", "code", "iss", "error"))
                or issuer not in (None, DISCORD_ISSUER) or state is None or not _DISCORD_STATE_RE.fullmatch(state)
                or (code is not None and not 1 <= len(code) <= 512)):
            return _discord_callback_error(request, 422, "Invalid Discord sign-in response", "invalid")
        try:
            runtime = _runtime(request)
        except HTTPException as exc:
            return _discord_callback_error(request, exc.status_code, exc.detail, "unavailable")
        binding = runtime.store.discord_attempt_binding(state)
        if binding is None or not TAB_ID_RE.fullmatch(binding[0]):
            return _discord_callback_error(request, 400, "Discord sign-in expired. Try again.", "expired")
        tab_id, expected_proof = binding
        cookie_name = _discord_tab_cookie(tab_id) if expected_proof is not None else _DISCORD_LEGACY_COOKIE
        cookie = request.cookies.get(cookie_name, "")
        if not cookie.isascii() or not hmac.compare_digest(cookie, expected_proof or state):
            return _discord_callback_error(request, 400, "Discord sign-in expired. Try again.", "expired")
        try:
            attempt = runtime.store.consume_discord_attempt(state)
        except StoreForbidden as exc:
            return _discord_callback_error(request, 400, str(exc), "expired")
        provider_error = query.get("error")
        if code is None:
            if provider_error in (None, "access_denied"):
                return _discord_callback_error(request, 400, "Discord sign-in was canceled", "canceled")
            return _discord_callback_error(request, 502, "Discord sign-in could not be verified", "provider")
        if provider_error is not None:
            return _discord_callback_error(request, 422, "Invalid Discord sign-in response", "invalid")
        try:
            identity = await asyncio.to_thread(
                exchange_discord_identity, oauth, code=code, verifier=attempt.verifier,
            )
            token = runtime.store.discord_guest(identity, attempt=attempt)
        except DiscordOAuthFailure as exc:
            return _discord_callback_error(request, 502, str(exc), "provider")
        except DiscordAttemptExpired as exc:
            return _discord_callback_error(request, 400, str(exc), "expired")
        except (StoreConflict, StoreForbidden) as exc:
            error = _translate_store_error(exc)
            return _discord_callback_error(request, error.status_code, error.detail, "account")
        response = RedirectResponse("/", status_code=303, headers=_DISCORD_CALLBACK_HEADERS)
        if cookie_name == _DISCORD_LEGACY_COOKIE:
            response.delete_cookie(cookie_name, path=DISCORD_CALLBACK_PATH)
        remembered_name, secure = _discord_session_cookie(resolved)
        cookie_options = {"secure": secure, "samesite": "strict", "path": "/", "max_age": _DISCORD_SESSION_MAX_AGE}
        response.set_cookie(_tab_cookie_name(attempt.tab_id), token, httponly=True, **cookie_options)
        response.set_cookie(remembered_name, token, httponly=True, **cookie_options)
        response.set_cookie(CSRF_COOKIE_NAME, secrets.token_urlsafe(24), **cookie_options)
        return response


def _register_table_preference_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/table-preferences")
    async def read_player_table_settings(
        response: Response,
        guest: dict[str, Any] = Depends(_guest),
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        no_store(response)
        return runtime.store.table_settings(guest["guest_id"])

    @app.patch("/api/v1/me/table-preferences", dependencies=[Depends(_csrf)])
    async def update_player_table_settings(
        body: TableSettingsPatch,
        guest: dict[str, Any] = Depends(_guest),
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            return runtime.store.update_table_settings(guest["guest_id"], body)
        except StoreForbidden as exc:
            raise _translate_store_error(exc) from exc


def _register_logout_route(app: FastAPI, resolved: AccountRouteSettings) -> None:
    @app.post("/api/v1/auth/logout", dependencies=[Depends(_csrf)])
    def sign_out(
        request: Request,
        response: Response,
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, bool]:
        token = _bearer(request) or ""
        tab_id = _request_tab_id(request)
        browser_tab = tab_id if "authorization" not in request.headers else None
        runtime.store.revoke_session(token, discord_tab_id=browser_tab)
        remembered_name, secure = _discord_session_cookie(resolved)
        tab_name = _tab_cookie_name(tab_id) if tab_id else None
        for name in (COOKIE_NAME, remembered_name, tab_name):
            if name and token and request.cookies.get(name) == token:
                response.delete_cookie(
                    name, path="/", secure=secure, httponly=True, samesite="strict",
                )
        if browser_tab and token:
            response.set_cookie(
                _signed_out_tab_cookie(browser_tab), "1", max_age=_DISCORD_SESSION_MAX_AGE,
                path="/", secure=secure, httponly=True, samesite="strict",
            )
        no_store(response)
        return {"signed_out": True}


def register_account_routes(app: FastAPI, resolved: AccountRouteSettings) -> None:
    _register_discord_routes(app, resolved)
    _register_logout_route(app, resolved)
    _register_table_preference_routes(app)

    @app.post("/api/v1/guests", status_code=201)
    async def create_guest(
        body: GuestRequest,
        request: Request,
        response: Response,
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        tab_id = _request_tab_id(request)
        guest, token = runtime.store.create_guest(body.display_name, discord_tab_id=tab_id)
        no_store(response)
        csrf = secrets.token_urlsafe(24)
        response.set_cookie(
            COOKIE_NAME,
            token,
            httponly=True,
            secure=resolved.secure_cookies,
            samesite="strict",
            max_age=7 * 24 * 60 * 60,
            path="/",
        )
        if tab_id:
            response.set_cookie(
                _tab_cookie_name(tab_id),
                token,
                httponly=True,
                secure=resolved.secure_cookies,
                samesite="strict",
                max_age=7 * 24 * 60 * 60,
                path="/",
            )
        response.set_cookie(
            CSRF_COOKIE_NAME,
            csrf,
            httponly=False,
            secure=resolved.secure_cookies,
            samesite="strict",
            max_age=7 * 24 * 60 * 60,
            path="/",
        )
        payload: dict[str, Any] = {"guest": guest, "csrf_token": csrf}
        # CLI/test clients without a browser-tab selector may explicitly use a
        # bearer. Browser JavaScript receives only the HttpOnly cookie.
        if tab_id is None:
            payload["access_token"] = token
        return payload

    @app.get("/api/v1/me")
    def me(
        request: Request,
        response: Response,
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        request.state.private_response = True
        tab_id = _restore_tab(request, resolved)
        remembered_name, secure = _discord_session_cookie(resolved)
        remembered = request.cookies.get(remembered_name)
        token = _bearer(request)
        restoring = (tab_id is not None and token is None and bool(remembered)
                     and not request.cookies.get(_signed_out_tab_cookie(tab_id)))
        if restoring:
            token = remembered
        try:
            guest = runtime.store.authenticate(token or "")
        except StoreForbidden as exc:
            raise HTTPException(401, str(exc)) from exc
        linked = runtime.store.discord_linked(guest["guest_id"])
        if restoring and not linked:
            raise HTTPException(401, "Invalid Discord session")
        if tab_id and token and linked and (restoring or not remembered):
            expires = datetime.fromisoformat(guest["expires_at"])
            max_age = max(0, int((expires - datetime.now(timezone.utc)).total_seconds()))
            cookie_options = {"secure": secure, "samesite": "strict", "path": "/", "max_age": max_age}
            name = _tab_cookie_name(tab_id) if restoring else remembered_name
            response.set_cookie(name, token, httponly=True, **cookie_options)
            if not request.cookies.get(CSRF_COOKIE_NAME):
                response.set_cookie(CSRF_COOKIE_NAME, secrets.token_urlsafe(24), **cookie_options)
        no_store(response)
        return {"guest": {**guest, "discord_linked": linked}}
