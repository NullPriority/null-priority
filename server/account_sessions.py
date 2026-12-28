"""Tab credentials and same-origin boot from a remembered server session."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import secrets
from typing import Protocol
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response

from .account_email import EmailSettings
from .discord_auth import DiscordOAuthSettings
from .oidc_auth import OIDCSettings
from .request_auth import (
    COOKIE_NAME, CSRF_COOKIE_NAME, TAB_COOKIE_PREFIX, RequestRuntime, _COOKIE_SUFFIX,
    _bearer, _request_tab_id, _tab_cookie_name, no_store, same_http_origin,
)
from .room_presence import has_pending_notice
from .store import GUEST_BROWSER_TTL, SESSION_TTL, ServerStore, StoreForbidden

SESSION_AGE = int(SESSION_TTL.total_seconds())
GUEST_BROWSER_AGE = int(GUEST_BROWSER_TTL.total_seconds())
RESTORE_HEADER = "X-Commander-Restore"
_PROFILE_SIGNOUT = f"{COOKIE_NAME}_profile_signed_out"


class AccountRouteSettings(Protocol):
    @property
    def secure_cookies(self) -> bool: ...

    @property
    def discord_oauth(self) -> DiscordOAuthSettings | None: ...

    @property
    def google_oidc(self) -> OIDCSettings | None: ...

    @property
    def apple_oidc(self) -> OIDCSettings | None: ...

    @property
    def email_auth(self) -> EmailSettings | None: ...


def available_providers(settings: AccountRouteSettings) -> dict[str, bool]:
    return {
        "discord": settings.discord_oauth is not None,
        "google": settings.google_oidc is not None,
        "apple": settings.apple_oidc is not None,
        "email": settings.email_auth is not None,
    }


def secure_session(request: Request, settings: AccountRouteSettings) -> bool:
    if settings.secure_cookies or request.url.scheme == "https":
        return True
    # TLS may terminate at the site's reverse proxy.
    host = request.headers.get("host", "")
    origins = [provider.origin for provider in (settings.google_oidc, settings.apple_oidc, settings.email_auth)
               if provider is not None]
    if settings.discord_oauth is not None:
        callback = urlsplit(settings.discord_oauth.callback)
        origins.append(f"{callback.scheme}://{callback.netloc}")
    return any(same_http_origin(origin, "https://" + host) for origin in origins)


def _remembered_name(secure: bool) -> str:
    # Retain deployed Discord cookie names. The bearer is still verified in ServerStore.
    return ("__Host-" if secure else "") + "commander_discord_session" + _COOKIE_SUFFIX


def _signed_out_name(tab_id: str) -> str:
    return f"{COOKIE_NAME}_signed_out_{tab_id}"


def signed_out(request: Request, tab_id: str) -> bool:
    return bool(request.cookies.get(_signed_out_name(tab_id)) or (
        not request.cookies.get(_tab_cookie_name(tab_id)) and request.cookies.get(_PROFILE_SIGNOUT)
    ))


def issue_session(
    response: Response, tab_id: str | None, token: str, *, secure: bool, guest: bool = False,
) -> str:
    """Install a newly issued credential. Never overwrite any other tab's cookie."""
    no_store(response)
    age = GUEST_BROWSER_AGE if guest and tab_id else SESSION_AGE
    options = {"secure": secure, "samesite": "strict", "path": "/", "max_age": age}
    if guest:
        response.set_cookie(COOKIE_NAME, token, httponly=True, **options)
    if tab_id:
        response.set_cookie(_tab_cookie_name(tab_id), token, httponly=True, **options)
        response.set_cookie(_remembered_name(secure), token, httponly=True, **options)
        for marker in (_signed_out_name(tab_id), _PROFILE_SIGNOUT):
            response.delete_cookie(marker, secure=secure, httponly=True, samesite="strict", path="/")
    csrf = secrets.token_urlsafe(24)
    response.set_cookie(CSRF_COOKIE_NAME, csrf, **options)
    return csrf


def clear_session(request: Request, response: Response, tab_id: str | None, token: str, *, secure: bool) -> None:
    """Remove matching aliases only. Other tabs may have independent valid sessions."""
    no_store(response)
    remembered = _remembered_name(secure)
    for name in (COOKIE_NAME, remembered, _tab_cookie_name(tab_id) if tab_id else None):
        if name and token and request.cookies.get(name) == token:
            response.delete_cookie(name, path="/", secure=secure, httponly=True, samesite="strict")
    if tab_id is None:
        return
    # A sign-out marker must outlast any older guest alias left by another tab.
    options = {"path": "/", "secure": secure, "httponly": True, "samesite": "strict", "max_age": GUEST_BROWSER_AGE}
    response.set_cookie(_signed_out_name(tab_id), "1", **options)
    if request.cookies.get(remembered, token) == token:
        # Do not resurrect a different legacy guest when the selected credential is gone.
        response.set_cookie(_PROFILE_SIGNOUT, "1", **options)
    if not any(name.startswith(TAB_COOKIE_PREFIX) and value != token for name, value in request.cookies.items()):
        response.delete_cookie(CSRF_COOKIE_NAME, path="/", secure=secure, samesite="strict")


def _boot_tab(request: Request) -> str | None:
    if "authorization" in request.headers or request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        return None
    if (origin := request.headers.get("origin")) is not None and not same_http_origin(
        origin, f"{request.url.scheme}://{request.url.netloc}",
    ):
        return None
    return _request_tab_id(request)


def _remembered_boot(request: Request, remembered: str | None) -> tuple[str | None, str | None, bool]:
    """Return the existing credential, optional inbox target and legacy-client flag."""
    values = request.headers.getlist(RESTORE_HEADER)
    if not values:
        return remembered, None, True
    if len(values) != 1 or request.headers.get("sec-fetch-site") != "same-origin":
        return None, None, False
    if values[0] == "1":
        return remembered or request.cookies.get(COOKIE_NAME), None, False
    if re.fullmatch(r"(invitation|friend-request):[0-9a-f]{32}", values[0]):
        return remembered, values[0], False
    return None, None, False


def can_use_keeper(store: ServerStore, guest_id: str) -> bool:
    """Only the configured, linked owner can equip the Null Keeper, regardless of roles."""
    from .permissions import bootstrap_admin

    if guest_id != store.admin_guest_id:
        return False
    with store._connection() as connection:
        return bootstrap_admin(connection, store, guest_id)


def current_player(request: Request, response: Response, runtime: RequestRuntime, settings: AccountRouteSettings):
    request.state.private_response = True
    no_store(response)
    tab = _boot_tab(request)
    secure = secure_session(request, settings)
    name = _remembered_name(secure)
    remembered = request.cookies.get(name)
    token = _bearer(request)
    restoring = False
    notice = None
    legacy = False
    if tab and token is None and not signed_out(request, tab):
        token, notice, legacy = _remembered_boot(request, remembered)
        restoring = bool(token)
    try:
        guest = runtime.store.authenticate(token or "")
    except StoreForbidden as exc:
        raise HTTPException(401, "Sign in or choose guest play") from exc
    methods = runtime.store.linked_methods(guest["guest_id"])
    if (legacy or notice) and "discord" not in methods:
        raise HTTPException(401, "This tab has no active session")
    if notice and not has_pending_notice(runtime.store, guest["guest_id"], notice):
        raise HTTPException(401, "This tab has no active session")
    if tab and token:
        expires = datetime.fromisoformat(guest["expires_at"])
        browser_guest = not methods and request.headers.get("sec-fetch-site") == "same-origin"
        # A still-active seven-day browser session upgrades on its first visit.
        # Bound writes for returning players while resyncing this tab's cookies
        # even when another tab already renewed the same credential.
        if browser_guest and expires - datetime.now(timezone.utc) <= GUEST_BROWSER_TTL - timedelta(days=1):
            try:
                guest["expires_at"] = runtime.store.renew_browser_guest(token)
            except StoreForbidden as exc:
                raise HTTPException(401, "Sign in or choose guest play") from exc
            expires = datetime.fromisoformat(guest["expires_at"])
        remaining = max(0, int((expires - datetime.now(timezone.utc)).total_seconds()))
        options = {"secure": secure, "samesite": "strict", "path": "/", "max_age": remaining}
        if restoring or browser_guest:
            response.set_cookie(_tab_cookie_name(tab), token, httponly=True, **options)
        if (not remembered or (browser_guest and remembered == token)) and not request.cookies.get(_PROFILE_SIGNOUT):
            response.set_cookie(name, token, httponly=True, **options)
        if browser_guest and request.cookies.get(COOKIE_NAME) == token:
            response.set_cookie(COOKIE_NAME, token, httponly=True, **options)
        csrf = request.cookies.get(CSRF_COOKIE_NAME)
        if not csrf:
            response.set_cookie(CSRF_COOKIE_NAME, secrets.token_urlsafe(24), **options)
        elif browser_guest and re.fullmatch(r"[a-zA-Z0-9_-]{32}", csrf):
            response.set_cookie(CSRF_COOKIE_NAME, csrf, **options)
    from .account_appearance import guest_fields
    # This response describes one boot, never a durable property of a player.
    profile = {**guest, **guest_fields(runtime.store, guest["guest_id"]),
               "discord_linked": "discord" in methods, "linked_methods": methods}
    if can_use_keeper(runtime.store, guest["guest_id"]):
        profile["can_use_keeper"] = True
    if restoring and not legacy and not methods:
        return {"guest": profile, "restored_guest": True}
    return {"guest": profile}
