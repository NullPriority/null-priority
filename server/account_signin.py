"""Browser-bound, single-use verified sign-in and account linking endpoints."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from . import account_email, oidc_auth
from .account_identities import AccountRateLimited
from .account_sessions import AccountRouteSettings, available_providers, issue_session, secure_session, signed_out
from .request_auth import (
    NO_STORE, TAB_ID_RE, RequestRuntime, _COOKIE_SUFFIX, _bearer, _csrf, _request_tab_id, _runtime,
    no_store, same_http_origin,
)
from .site_controls import CreationLimit
from .store import StoreConflict, StoreForbidden


_PROOF = re.compile(r"[A-Za-z0-9_-]{43}")
_AUTH_HEADERS = {"Cache-Control": NO_STORE, "Referrer-Policy": "no-referrer"}
_INVALID = "The verification request is invalid or expired. Start again."
_CONFLICT = "This sign-in method is already linked. Sign out and sign in separately to use the other account."
_MAX_REQUEST = 16_384


def _proof_name(provider: str, tab: str, secure: bool) -> str:
    return ("__Host-" if secure else "") + f"commander_proof{_COOKIE_SUFFIX}_{provider}_{tab}"


def _proof_cookie(response: Response, provider: str, tab: str, secure: bool, proof: str) -> None:
    # Apple's authorization response is a cross-site form POST. The short-lived
    # proof alone can accompany that POST. Session cookies remain Strict.
    response.set_cookie(
        _proof_name(provider, tab, secure), proof, max_age=600 if proof else 0,
        secure=secure, httponly=True, path="/",
        samesite={"apple": "none", "google": "lax", "email": "strict"}[provider],
    )


def clear_account_proofs(response: Response, tab: str, *, secure: bool) -> None:
    for provider in ("google", "apple", "email"):
        if provider != "apple" or secure:
            _proof_cookie(response, provider, tab, secure, "")


def _binding(proof: str, state: str, purpose: str) -> str:
    """Derive separate nonce and PKCE values from the server-issued browser secret."""
    digest = hmac.digest(proof.encode("ascii"), f"account-v1:{purpose}:{state}".encode("ascii"), "sha256")
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _browser_tab(request: Request, origin: str) -> str:
    request.state.private_response = True
    if ("authorization" in request.headers or request.headers.getlist("origin") != [origin]
            or request.headers.get("sec-fetch-site") not in (None, "same-origin")):
        raise HTTPException(403, "Use the configured sign-in site in this browser")
    tab = _request_tab_id(request)
    if not tab:
        raise HTTPException(400, "Sign-in requires an active browser tab")
    return tab


async def _bounded(request: Request) -> bytes:
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > _MAX_REQUEST:
            raise HTTPException(413, "Sign-in request is too large")
        data.extend(part)
    return bytes(data)


def _unique(fields: list[tuple[str, Any]]) -> dict[str, Any]:
    values = dict(fields)
    if len(values) != len(fields):
        raise ValueError("Duplicate field")
    return values


async def _payload(request: Request, *, keys: set[str]) -> dict[str, Any]:
    # Do not expose the original input through FastAPI validation error details.
    if (request.url.query or request.headers.get("content-type", "").partition(";")[0].strip().lower()
            != "application/json"):
        raise HTTPException(400, _INVALID)
    try:
        value = json.loads(await _bounded(request), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise HTTPException(400, _INVALID) from None
    if not isinstance(value, dict) or set(value) - keys or type(value.get("link_current", False)) is not bool:
        raise HTTPException(400, _INVALID)
    return value


def _credential(request: Request, runtime: RequestRuntime, *, link: bool) -> str | None:
    token = _bearer(request)
    if link:
        _csrf(request, request.headers.get("X-CSRF-Token"))
        if not token:
            raise HTTPException(401, "Sign in before linking an account")
        return token
    if token:
        try:
            runtime.store.authenticate(token)
        except StoreForbidden:
            return None
        raise HTTPException(409, "Link this player or sign out before switching accounts")
    return None


def reserve_auth_action(runtime: RequestRuntime, request: Request, tab: str, action: str, email: str | None = None) -> None:
    try:
        runtime.store.reserve_account_attempt(
            action=action, client_ip=request.client.host if request.client else "unknown",
            tab_id=tab, email=email,
        )
    except AccountRateLimited:
        raise HTTPException(429, "Too many sign-in attempts. Try again later.", headers=_AUTH_HEADERS) from None


def _new_attempt(runtime, request, tab, provider, link, fingerprint, *, email=None):
    credential = _credential(request, runtime, link=link)
    reserve_auth_action(runtime, request, tab, "start", email)
    try:
        return runtime.store.create_account_attempt(
            provider=provider, tab_id=tab, link_credential=credential, email=email,
            config_fingerprint=fingerprint,
        )
    except StoreForbidden:
        raise HTTPException(401, "The session has expired. Sign in again.") from None


def _redirect(error: str | None = None) -> RedirectResponse:
    return RedirectResponse("/?auth_error=" + error if error else "/", status_code=303, headers=_AUTH_HEADERS)


async def _callback_fields(request: Request, provider: str) -> dict[str, str]:
    if provider == "apple":
        if (request.url.query or request.headers.get("origin") not in (None, "https://appleid.apple.com")
                or request.headers.get("content-type", "").partition(";")[0].strip().lower()
                != "application/x-www-form-urlencoded"):
            raise ValueError("Invalid Apple callback")
        raw = await _bounded(request)
    else:
        raw = request.scope["query_string"]
    if len(raw) > _MAX_REQUEST or re.search(rb"%(?![A-Fa-f0-9]{2})", raw):
        raise ValueError("Invalid callback encoding")
    return _unique(parse_qsl(raw.decode("ascii"), keep_blank_values=True,
                              strict_parsing=True, errors="strict", max_num_fields=20))


async def _finish_oidc(request: Request, settings: AccountRouteSettings, oauth: oidc_auth.OIDCSettings | None):
    if oauth is None:
        return _redirect("unavailable")
    provider = oauth.provider
    secure = secure_session(request, settings) or oauth.origin.startswith("https://")
    if not same_http_origin(oauth.origin, f"{urlsplit(oauth.origin).scheme}://{request.headers.get('host', '')}"):
        return _redirect("invalid")
    try:
        fields = await _callback_fields(request, provider)
    except (ValueError, HTTPException):
        return _redirect("invalid")
    state, code = fields.get("state", ""), fields.get("code")
    if (not _PROOF.fullmatch(state) or fields.get("iss", oauth.issuer) != oauth.issuer
            or (code is not None and ("error" in fields or not re.fullmatch(r"[!-~]{1,4096}", code)))):
        return _redirect("invalid")
    try:
        runtime = _runtime(request)
    except HTTPException:
        return _redirect("unavailable")
    tab = runtime.store.account_attempt_tab(state, provider=provider)
    if not tab or not TAB_ID_RE.fullmatch(tab):
        return _redirect("expired")
    proof = request.cookies.get(_proof_name(provider, tab, secure), "")
    if not _PROOF.fullmatch(proof):
        return _redirect("expired")
    try:
        reserve_auth_action(runtime, request, tab, "verify")
        attempt = runtime.store.consume_account_attempt(
            state, provider=provider, browser_proof=proof, tab_id=tab, config_fingerprint=oauth.fingerprint,
        )
    except HTTPException:
        return _redirect("unavailable")
    except StoreForbidden:
        return _redirect("expired")
    if code is None:
        return _redirect("canceled" if fields.get("error") == "access_denied" else "provider")
    try:
        identity = await asyncio.to_thread(
            oidc_auth.exchange_oidc_identity, oauth, code=code, nonce=_binding(proof, state, "nonce"),
            verifier=_binding(proof, state, "pkce") if provider == "google" else None,
        )
        if identity.issuer != oauth.issuer:
            return _redirect("provider")
        # The store rechecks the initiating credential after the provider returns.
        token = runtime.store.account_guest(attempt=attempt, subject=identity.subject, issuer=identity.issuer)
        from .account_appearance import sync_identity
        await asyncio.to_thread(sync_identity, runtime.store, token, provider, identity)
    except oidc_auth.OIDCFailure:
        return _redirect("provider")
    except StoreConflict:
        return _redirect("conflict")
    except StoreForbidden:
        return _redirect("expired")
    except CreationLimit:
        return _redirect("unavailable")
    response = _redirect()
    _proof_cookie(response, provider, tab, secure, "")
    issue_session(response, tab, token, secure=secure)
    return response


def _email_fingerprint(settings: account_email.EmailSettings) -> str:
    return hashlib.sha256(settings.origin.encode("ascii")).hexdigest()


def register_sign_in_routes(app: FastAPI, settings: AccountRouteSettings) -> None:
    @app.get("/api/v1/auth/status")
    async def status(request: Request, response: Response):
        no_store(response)
        tab = _request_tab_id(request)
        return {"signed_out": bool(tab and signed_out(request, tab)), "providers": available_providers(settings)}

    @app.post("/api/v1/auth/email/start")
    async def email_start(request: Request, response: Response, runtime: RequestRuntime = Depends(_runtime)):
        email = settings.email_auth
        if not email:
            raise HTTPException(404, "Email sign-in is unavailable")
        tab = _browser_tab(request, email.origin)
        body = await _payload(request, keys={"email", "link_current"})
        address = body.get("email")
        if not isinstance(address, str) or not address.isascii() or len(address) > 254:
            raise HTTPException(400, _INVALID)
        try:
            address = email.normalize_address(address)
        except ValueError:
            raise HTTPException(400, _INVALID) from None
        code, proof = _new_attempt(
            runtime, request, tab, "email", body.get("link_current", False), _email_fingerprint(email), email=address,
        )
        # Never look up or disclose whether the destination currently has an account.
        try:
            await asyncio.to_thread(account_email.send_verification_code, email, address=address, code=code)
        except account_email.EmailDeliveryError:
            raise HTTPException(503, "Email delivery is unavailable. Try another sign-in method.") from None
        _proof_cookie(response, "email", tab, secure_session(request, settings), proof)
        no_store(response)
        return {"sent": True}

    @app.post("/api/v1/auth/email/verify")
    async def email_verify(request: Request, response: Response, runtime: RequestRuntime = Depends(_runtime)):
        email = settings.email_auth
        if not email:
            raise HTTPException(404, "Email sign-in is unavailable")
        tab = _browser_tab(request, email.origin)
        code = (await _payload(request, keys={"code"})).get("code")
        secure = secure_session(request, settings)
        proof = request.cookies.get(_proof_name("email", tab, secure), "")
        reserve_auth_action(runtime, request, tab, "verify")
        if not isinstance(code, str) or not _PROOF.fullmatch(code) or not _PROOF.fullmatch(proof):
            raise HTTPException(400, _INVALID)
        token = _bearer(request)
        if token:
            _csrf(request, request.headers.get("X-CSRF-Token"))
        try:
            attempt = runtime.store.consume_account_attempt(
                code, provider="email", browser_proof=proof, tab_id=tab, config_fingerprint=_email_fingerprint(email),
            )
            if attempt.link_guest_id is not None:
                if not token or runtime.store.authenticate(token)["guest_id"] != attempt.link_guest_id:
                    raise HTTPException(400, _INVALID)
            refreshed = runtime.store.account_guest(attempt=attempt)
        except StoreConflict:
            raise HTTPException(409, _CONFLICT) from None
        except StoreForbidden:
            raise HTTPException(400, _INVALID) from None
        _proof_cookie(response, "email", tab, secure, "")
        issue_session(response, tab, refreshed, secure=secure)
        return {"verified": True}

    @app.post("/api/v1/auth/{provider}/start")
    async def oidc_start(provider: str, request: Request, response: Response, runtime: RequestRuntime = Depends(_runtime)):
        oauth = {"google": settings.google_oidc, "apple": settings.apple_oidc}.get(provider)
        if oauth is None or oauth.provider != provider:
            raise HTTPException(404, "Sign-in is unavailable")
        tab = _browser_tab(request, oauth.origin)
        body = await _payload(request, keys={"link_current"})
        state, proof = _new_attempt(runtime, request, tab, provider, body.get("link_current", False), oauth.fingerprint)
        secure = secure_session(request, settings) or oauth.origin.startswith("https://")
        _proof_cookie(response, provider, tab, secure, proof)
        no_store(response)
        return {"authorization_url": oauth.authorize_url(
            state=state, nonce=_binding(proof, state, "nonce"),
            verifier=_binding(proof, state, "pkce") if provider == "google" else None,
        )}

    @app.get("/api/v1/auth/google/callback")
    async def google_callback(request: Request) -> Response:
        return await _finish_oidc(request, settings, settings.google_oidc)

    @app.post("/api/v1/auth/apple/callback")
    async def apple_callback(request: Request) -> Response:
        return await _finish_oidc(request, settings, settings.apple_oidc)
