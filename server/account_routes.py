from __future__ import annotations

"""Guest credentials, Discord sign-in, account routes and player settings."""

import asyncio
import hmac
import re
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field, field_validator

from .account_sessions import AccountRouteSettings, available_providers, clear_session, current_player, issue_session, secure_session
from .account_signin import clear_account_proofs, register_sign_in_routes, reserve_auth_action
from .discord_auth import (
    CALLBACK_PATH as DISCORD_CALLBACK_PATH,
    ISSUER as DISCORD_ISSUER,
    STATE_COOKIE as DISCORD_STATE_COOKIE,
    DiscordOAuthFailure,
    exchange_discord_identity,
)
from .request_auth import (
    NO_STORE, TAB_ID_RE, RequestRuntime, StrictModel, _COOKIE_SUFFIX,
    _bearer, _csrf, _guest, _request_tab_id, _runtime, _translate_store_error, no_store,
)
from .store import (
    GUEST_BROWSER_TTL, SESSION_TTL, DiscordAttemptExpired, StoreConflict, StoreForbidden, discord_browser_proof,
)
from .table_settings import TableSettingsPatch

_DISCORD_CALLBACK_HEADERS = {"Cache-Control": NO_STORE, "Referrer-Policy": "no-referrer"}
_DISCORD_STATE_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
_DISCORD_LEGACY_COOKIE = DISCORD_STATE_COOKIE + _COOKIE_SUFFIX
DiscordFailure = Literal["unavailable", "invalid", "expired", "canceled", "provider", "account"]


def _discord_callback_error(
    request: Request, status_code: int, detail: str, result: DiscordFailure,
) -> Response:
    if request.headers.get("sec-fetch-mode") == "navigate" or "text/html" in request.headers.get("accept", "").lower():
        return RedirectResponse(f"/?discord_error={result}", status_code=303, headers=_DISCORD_CALLBACK_HEADERS)
    return JSONResponse({"detail": detail}, status_code=status_code, headers=_DISCORD_CALLBACK_HEADERS)


def _discord_tab_cookie(tab_id: str) -> str:
    return _DISCORD_LEGACY_COOKIE + "_tab_" + tab_id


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


async def _complete_discord_callback(request: Request, resolved: AccountRouteSettings) -> Response:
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
        reserve_auth_action(runtime, request, tab_id, "verify")
    except HTTPException:
        return _discord_callback_error(request, 429, "Please try again later", "unavailable")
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
        from .account_appearance import sync_identity
        await asyncio.to_thread(sync_identity, runtime.store, token, "discord", identity)
    except DiscordOAuthFailure as exc:
        return _discord_callback_error(request, 502, str(exc), "provider")
    except DiscordAttemptExpired as exc:
        return _discord_callback_error(request, 400, str(exc), "expired")
    except (StoreConflict, StoreForbidden) as exc:
        error = _translate_store_error(exc)
        return _discord_callback_error(request, error.status_code, error.detail, "account")
    response = RedirectResponse("/", status_code=303, headers=_DISCORD_CALLBACK_HEADERS)
    response.delete_cookie(cookie_name, path=DISCORD_CALLBACK_PATH, httponly=True,
                           secure=urlsplit(oauth.callback).scheme == "https", samesite="lax")
    secure = secure_session(request, resolved) or urlsplit(oauth.callback).scheme == "https"
    issue_session(response, attempt.tab_id, token, secure=secure)
    return response


def _register_discord_routes(app: FastAPI, resolved: AccountRouteSettings) -> None:
    @app.get("/api/v1/auth/providers")
    async def authentication_providers(response: Response) -> dict[str, bool]:
        no_store(response)
        providers = available_providers(resolved)
        if not any(providers[k] for k in ("google", "apple", "email")):
            return {"discord": providers["discord"]}
        return providers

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
        reserve_auth_action(runtime, request, tab_id, "start")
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
        return await _complete_discord_callback(request, resolved)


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
        secure = secure_session(request, resolved)
        clear_session(request, response, browser_tab, token, secure=secure)
        if browser_tab:
            clear_account_proofs(response, browser_tab, secure=secure)
            response.delete_cookie(_discord_tab_cookie(browser_tab), path=DISCORD_CALLBACK_PATH,
                                   secure=secure, httponly=True, samesite="lax")
        return {"signed_out": True}


def register_account_routes(app: FastAPI, resolved: AccountRouteSettings) -> None:
    _register_discord_routes(app, resolved)
    _register_logout_route(app, resolved)
    _register_table_preference_routes(app)
    from .account_appearance import register_routes
    register_sign_in_routes(app, resolved)
    register_routes(app)

    @app.post("/api/v1/guests", status_code=201)
    async def create_guest(
        body: GuestRequest,
        request: Request,
        response: Response,
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        tab_id = _request_tab_id(request)
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Start guest play on this site")
        if tab_id:
            if "authorization" in request.headers:
                raise HTTPException(403, "Start guest play from this browser tab")
            token = _bearer(request)
            if token:
                try:
                    runtime.store.authenticate(token)
                except StoreForbidden:
                    pass
                else:
                    raise HTTPException(409, "Sign out before creating a new player")
        guest, token = runtime.store.create_guest(
            body.display_name, ttl=GUEST_BROWSER_TTL if tab_id else SESSION_TTL, discord_tab_id=tab_id,
        )
        csrf = issue_session(response, tab_id, token, secure=secure_session(request, resolved), guest=True)
        guest = {**guest, "avatar_url": None, "banner_url": None}
        payload: dict[str, Any] = {"guest": guest, "csrf_token": csrf}
        # CLI/test clients without a browser-tab selector may explicitly use a
        # bearer. Browser JavaScript receives only the HttpOnly cookie.
        if tab_id is None and "origin" not in request.headers and "sec-fetch-site" not in request.headers:
            payload["access_token"] = token
        return payload

    @app.get("/api/v1/me")
    def me(
        request: Request,
        response: Response,
        runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return current_player(request, response, runtime, resolved)
