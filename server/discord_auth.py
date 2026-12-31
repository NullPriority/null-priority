from __future__ import annotations

"""Optional Discord identity through an authorization-code exchange."""

import base64
from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ISSUER = "https://discord.com"
AUTHORIZE = "https://discord.com/oauth2/authorize"
EXCHANGE = "https://discord.com/api/oauth2/token"
IDENTIFY = "https://discord.com/api/v10/users/@me"
CALLBACK_PATH = "/api/v1/auth/discord/callback"
STATE_COOKIE = "quorune_discord_oauth_state"
_DISCORD_USER_AGENT = "DiscordBot (https://nullpriority.com, 1.0)"


class DiscordOAuthFailure(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DiscordOAuthSettings:
    client_id: str
    client_secret: str = field(repr=False)
    callback: str
    token_auth: str = "basic"

    def __post_init__(self) -> None:
        if self.token_auth not in {"basic", "pkce"}:
            raise ValueError("Configure Discord token authentication as basic or pkce")
        callback = urlsplit(self.callback)
        loopback = callback.scheme == "http" and callback.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not re.fullmatch(r"[0-9]{1,20}", self.client_id)
                or (self.token_auth == "basic" and not self.client_secret)
                or not callback.hostname or not (callback.scheme == "https" or loopback)
                or callback.username or callback.password or callback.query or callback.fragment
                or callback.path != CALLBACK_PATH):
            raise ValueError("Configure a Discord application and its exact Null Priority callback URL")

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> DiscordOAuthSettings | None:
        client_id = environ.get("QUORUNE_DISCORD_CLIENT_ID", "").strip()
        callback = environ.get("QUORUNE_DISCORD_CALLBACK", "").strip()
        configured_mode = environ.get("QUORUNE_DISCORD_TOKEN_AUTH", "").strip()
        token_auth = configured_mode or "basic"
        secret = environ.get("QUORUNE_DISCORD_CLIENT_SECRET", "").strip() if token_auth == "basic" else ""
        if not any((client_id, secret, callback, configured_mode)):
            return None
        return cls(client_id, secret, callback, token_auth)

    def authorize_url(self, *, state: str, verifier: str) -> str:
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        return AUTHORIZE + "?" + urlencode({
            "client_id": self.client_id, "response_type": "code", "scope": "identify",
            "redirect_uri": self.callback, "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256",
        })


@dataclass(frozen=True, slots=True)
class DiscordIdentity:
    provider_id: str
    display_name: str
    avatar_url: str | None = field(default=None, repr=False)
    banner_url: str | None = field(default=None, repr=False)


class _NoCredentialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _provider_json(request: Request) -> dict:
    request.add_header("User-Agent", _DISCORD_USER_AGENT)
    try:
        with build_opener(_NoCredentialRedirect()).open(request, timeout=8) as response:
            raw = response.read(65_537)
        if len(raw) > 65_536:
            raise DiscordOAuthFailure("Discord returned an invalid response")
        result = json.loads(raw)
    except (OSError, ValueError, HTTPError, URLError) as exc:
        raise DiscordOAuthFailure("Discord sign-in could not be verified") from exc
    if not isinstance(result, dict):
        raise DiscordOAuthFailure("Discord returned an invalid response")
    return result


def exchange_discord_identity(
    settings: DiscordOAuthSettings, *, code: str, verifier: str,
) -> DiscordIdentity:
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    form = {
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": settings.callback, "code_verifier": verifier,
    }
    if settings.token_auth == "pkce":
        form["client_id"] = settings.client_id
    else:
        credentials = base64.b64encode(
            (settings.client_id + ":" + settings.client_secret).encode("utf-8")
        ).decode("ascii")
        headers["Authorization"] = "Basic " + credentials
    token = _provider_json(Request(
        EXCHANGE, method="POST", headers=headers, data=urlencode(form).encode("ascii"),
    ))
    bearer = token.get("access_token")
    if (not isinstance(bearer, str) or not re.fullmatch(r"[a-zA-Z0-9_.~-]{1,4096}", bearer)
            or str(token.get("token_type", "")).lower() != "bearer"):
        raise DiscordOAuthFailure("Discord sign-in could not be verified")
    user = _provider_json(Request(IDENTIFY, headers={"Authorization": "Bearer " + bearer}))
    provider_id = user.get("id")
    if not isinstance(provider_id, str) or not re.fullmatch(r"[0-9]{1,20}", provider_id):
        raise DiscordOAuthFailure("Discord returned no usable account identity")
    name = user.get("global_name") or user.get("username")
    display_name = " ".join(name.split())[:40] if isinstance(name, str) else ""
    display_name = "".join(char for char in display_name if char.isprintable()).strip()
    from .profile_media import discord_image
    return DiscordIdentity(provider_id, display_name or "Discord player",
                           discord_image(provider_id, user.get("avatar"), "avatar"),
                           discord_image(provider_id, user.get("banner"), "banner"))
