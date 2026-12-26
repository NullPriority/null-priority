"""Confidential web clients. Only a verified issuer and subject identify an account."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import hmac
from http.client import HTTPException, HTTPSConnection
import json
import re
import time
from typing import Mapping
from urllib.parse import urlencode, urlsplit

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_pem_private_key


@dataclass(frozen=True, slots=True)
class _Provider:
    issuer: str
    authorize: str
    token: str
    keys: str


_PROVIDERS = {
    "google": _Provider(
        "https://accounts.google.com",
        "https://accounts.google.com/o/oauth2/v2/auth",
        "https://oauth2.googleapis.com/token",
        "https://www.googleapis.com/oauth2/v3/certs",
    ),
    "apple": _Provider(
        "https://appleid.apple.com",
        "https://appleid.apple.com/auth/authorize",
        "https://appleid.apple.com/auth/token",
        "https://appleid.apple.com/auth/keys",
    ),
}
_MAX_RESPONSE = 65_536
MAX_TOKEN_AGE = 600
_FAILURE = "Provider sign-in could not be verified."
_CONFIG = "Invalid identity provider configuration."


class OIDCFailure(ValueError):
    """Public failure text never includes provider payloads or credentials."""


@dataclass(frozen=True, slots=True)
class OIDCIdentity:
    issuer: str
    subject: str = field(repr=False)
    email: str | None = field(default=None, repr=False)
    private_relay: bool = False
    display_name: str | None = field(default=None, repr=False)
    avatar_url: str | None = field(default=None, repr=False)


def _origin(callback: str, provider: str) -> str:
    # Reject ambiguous URL forms before urlsplit can silently strip characters.
    if (not isinstance(callback, str) or not re.fullmatch(r"[!-~]+", callback)
            or any(c in callback for c in "\\?#%@")):
        raise ValueError(_CONFIG)
    url = urlsplit(callback)
    host = url.hostname
    if (not host or url.port == 0 or url.netloc.endswith(":")
            or url.path != f"/api/v1/auth/{provider}/callback"):
        raise ValueError(_CONFIG)
    local = host in {"localhost", "127.0.0.1", "::1"}
    if not (url.scheme == "https" or (provider == "google" and local and url.scheme == "http")):
        raise ValueError(_CONFIG)
    if not local:
        labels = host.split(".")
        if (len(host) > 253 or len(labels) < 2 or not labels[-1].isalpha()
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                       for part in labels)):
            raise ValueError(_CONFIG)
    if provider == "apple" and (local or host.endswith(".localhost")):
        raise ValueError(_CONFIG)
    return f"{url.scheme}://{url.netloc}"


def _apple_key(value: str) -> ec.EllipticCurvePrivateKey:
    key = load_pem_private_key(value.encode("ascii"), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError(_CONFIG)
    return key


def _binding(value: str | None, minimum: int = 22, maximum: int = 512) -> str:
    if (not isinstance(value, str) or not minimum <= len(value) <= maximum
            or not re.fullmatch(r"[A-Za-z0-9._~-]+", value)):
        raise OIDCFailure(_FAILURE)
    return value


@dataclass(frozen=True, slots=True)
class OIDCSettings:
    provider: str
    client_id: str
    callback: str
    client_secret: str = field(default="", repr=False, kw_only=True)
    team_id: str = field(default="", kw_only=True)
    key_id: str = field(default="", kw_only=True)
    private_key: str = field(default="", repr=False, kw_only=True)

    def __post_init__(self) -> None:
        if self.provider not in _PROVIDERS or not re.fullmatch(r"[A-Za-z0-9._-]{1,255}", self.client_id):
            raise ValueError(_CONFIG)
        _origin(self.callback, self.provider)
        if self.provider == "google":
            if (not re.fullmatch(r"[!-~]{1,4096}", self.client_secret)
                    or self.team_id or self.key_id or self.private_key):
                raise ValueError(_CONFIG)
        else:
            if (self.client_secret or not re.fullmatch(r"[A-Z0-9]{10}", self.team_id)
                    or not re.fullmatch(r"[A-Z0-9]{10}", self.key_id) or not self.private_key):
                raise ValueError(_CONFIG)
            try:
                _apple_key(self.private_key)
            except (TypeError, ValueError, UnsupportedAlgorithm):
                raise ValueError(_CONFIG) from None

    @classmethod
    def from_env(cls, provider: str, environ: Mapping[str, str]) -> OIDCSettings | None:
        """Invalid or absent settings disable only the provider being loaded."""
        if provider not in _PROVIDERS:
            return None
        prefix = f"QUORUNE_{provider.upper()}_"
        try:
            return cls(
                provider, environ.get(prefix + "CLIENT_ID", ""), environ.get(prefix + "CALLBACK", ""),
                client_secret=environ.get(prefix + "CLIENT_SECRET", ""),
                team_id=environ.get(prefix + "TEAM_ID", ""),
                key_id=environ.get(prefix + "KEY_ID", ""),
                private_key=environ.get(prefix + "PRIVATE_KEY", "").replace("\\n", "\n"),
            )
        except (TypeError, ValueError):
            return None

    @property
    def issuer(self) -> str:
        return _PROVIDERS[self.provider].issuer

    @property
    def origin(self) -> str:
        return _origin(self.callback, self.provider)

    @property
    def fingerprint(self) -> str:
        public = json.dumps([self.provider, self.client_id, self.callback, self.team_id])
        return hashlib.sha256(public.encode("ascii")).hexdigest()

    def authorize_url(self, *, state: str, nonce: str, verifier: str | None = None) -> str:
        params = {
            "client_id": self.client_id, "redirect_uri": self.callback, "response_type": "code",
            "state": _binding(state), "nonce": _binding(nonce),
        }
        if self.provider == "google":
            digest = hashlib.sha256(_binding(verifier, 43, 128).encode("ascii")).digest()
            params.update(scope="openid email profile", code_challenge_method="S256",
                          code_challenge=base64.urlsafe_b64encode(digest).decode("ascii").rstrip("="))
        else:
            params.update(scope="email", response_mode="form_post")
        return _PROVIDERS[self.provider].authorize + "?" + urlencode(params)


def _client_secret(settings: OIDCSettings) -> str:
    if settings.provider == "google":
        return settings.client_secret
    now = int(time.time())
    return jwt.encode(
        {"iss": settings.team_id, "sub": settings.client_id, "aud": settings.issuer,
         "iat": now, "exp": now + 300},
        _apple_key(settings.private_key), algorithm="ES256", headers={"kid": settings.key_id},
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(_FAILURE)
    return result


def _provider_json(provider: _Provider, form: dict[str, str] | None = None) -> dict:
    """One direct TLS request. No environment proxies, redirects or URL from a token."""
    url = urlsplit(provider.keys if form is None else provider.token)
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    body = None
    if form is not None:
        body = urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    connection = HTTPSConnection(url.hostname, timeout=8)
    try:
        connection.request("GET" if form is None else "POST", url.path, body=body, headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError(_FAILURE)
            raw = response.read(_MAX_RESPONSE + 1)
    finally:
        connection.close()
    if len(raw) > _MAX_RESPONSE:
        raise ValueError(_FAILURE)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(data, dict) or "error" in data:
        raise ValueError(_FAILURE)
    return data


def _verification_key(provider: _Provider, token: str):
    header = jwt.get_unverified_header(token)
    kid = header.get("kid")
    if (header.get("alg") != "RS256" or not isinstance(kid, str) or not re.fullmatch(r"[!-~]{1,256}", kid)
            or header.get("typ", "JWT") != "JWT" or header.keys() & {"crit", "b64", "jwk", "jku", "x5u", "x5c"}):
        raise ValueError(_FAILURE)
    keys = _provider_json(provider).get("keys")
    if not isinstance(keys, list) or not all(isinstance(k, dict) for k in keys):
        raise ValueError(_FAILURE)
    matches = [k for k in keys if k.get("kid") == kid]
    if len(matches) != 1:
        raise ValueError(_FAILURE)
    key = matches[0]
    if (key.get("kty") != "RSA" or key.get("alg") != "RS256" or key.get("use", "sig") != "sig"
            or key.get("key_ops", ["verify"]) != ["verify"] or "d" in key
            or any(not isinstance(key.get(k), str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", key[k])
                   for k in ("n", "e"))):
        raise ValueError(_FAILURE)
    public = jwt.algorithms.RSAAlgorithm.from_jwk({k: key[k] for k in ("kty", "n", "e")})
    if public.key_size < 2048:
        raise ValueError(_FAILURE)
    return public


def _identity(settings: OIDCSettings, token: str, nonce: str) -> OIDCIdentity:
    provider = _PROVIDERS[settings.provider]
    issuers = (provider.issuer, "accounts.google.com") if settings.provider == "google" else (provider.issuer,)
    claims = jwt.decode(
        token, _verification_key(provider, token), algorithms=["RS256"],
        audience=settings.client_id, issuer=issuers,
        options={"require": ["iss", "aud", "sub", "exp", "iat", "nonce"]},
    )
    # No additional client or cross-client authorized presenter is trusted here.
    if (claims["iss"] not in issuers or claims["aud"] not in (settings.client_id, [settings.client_id])
            or claims.get("azp", settings.client_id) != settings.client_id
            or not isinstance(claims["sub"], str) or not re.fullmatch(r"[!-~]{1,255}", claims["sub"])
            or not isinstance(claims["nonce"], str) or not hmac.compare_digest(claims["nonce"], nonce)
            or any(type(claims[k]) is not int for k in ("iat", "exp", "nbf") if k in claims)
            or claims["iat"] >= claims["exp"] or time.time() - claims["iat"] > MAX_TOKEN_AGE):
        raise ValueError(_FAILURE)

    # Apple may use either booleans or strings, and may omit email entirely.
    email = claims.get("email")
    verified = claims.get("email_verified")
    apple = settings.provider == "apple"
    if (not (verified is True or (apple and verified == "true")) or not isinstance(email, str)
            or len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+", email)):
        email = None
    relay = claims.get("is_private_email")
    private = apple and (relay is True or relay == "true"
                         or (email is not None and email.lower().endswith("@privaterelay.appleid.com")))
    name, picture = claims.get("name"), claims.get("picture")
    return OIDCIdentity(provider.issuer, claims["sub"], email, private,
                        name if isinstance(name, str) and name.isprintable() else None,
                        picture if not apple and isinstance(picture, str) else None)


def exchange_oidc_identity(
    settings: OIDCSettings, *, code: str, nonce: str, verifier: str | None = None,
) -> OIDCIdentity:
    """Exchange a code only after the route consumes its browser-bound attempt."""
    try:
        _binding(nonce)
        if not isinstance(code, str) or not re.fullmatch(r"[!-~]{1,4096}", code):
            raise ValueError(_FAILURE)
        form = {"client_id": settings.client_id, "redirect_uri": settings.callback, "code": code,
                "grant_type": "authorization_code", "client_secret": _client_secret(settings)}
        if settings.provider == "google":
            form["code_verifier"] = _binding(verifier, 43, 128)
        token = _provider_json(_PROVIDERS[settings.provider], form).get("id_token")
        if not isinstance(token, str) or not 1 <= len(token) <= 16_384:
            raise ValueError(_FAILURE)
        return _identity(settings, token, nonce)
    except (HTTPException, OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError,
            jwt.PyJWTError, UnsupportedAlgorithm):
        pass
    raise OIDCFailure(_FAILURE)
