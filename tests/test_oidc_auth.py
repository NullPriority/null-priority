"""OIDC web-client contracts with generated keys and an offline HTTPS peer."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import secrets
import time
import traceback
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from server import oidc_auth as oidc


class _Response(io.BytesIO):
    def __init__(self, status, value):
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode())
        self.status = status


class OIDCAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.untrusted = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.signer.public_key()))
        cls.jwk.update(kid="issued-key", use="sig", alg="RS256")
        cls.apple_key = ec.generate_private_key(ec.SECP256R1())
        cls.pem = cls.apple_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ).decode("ascii")

    def setUp(self):
        self.nonce = secrets.token_urlsafe(32)
        self.state = secrets.token_urlsafe(32)
        self.verifier = secrets.token_urlsafe(48)
        self.code = secrets.token_urlsafe(32)
        self.google = oidc.OIDCSettings(
            "google", "1234567890-integration.apps.googleusercontent.com",
            "http://localhost:8123/api/v1/auth/google/callback", client_secret=secrets.token_urlsafe(32),
        )
        self.apple = oidc.OIDCSettings(
            "apple", "test.example.accounts", "https://accounts.example.test/api/v1/auth/apple/callback",
            team_id="TESTTEAM01", key_id="TESTKEY001", private_key=self.pem,
        )
        # Fail a test on every unexpected request rather than permitting any network I/O.
        self.network = self.enterContext(patch.object(oidc, "HTTPSConnection", autospec=True))

    def _claims(self, settings):
        now = int(time.time())
        return {
            "iss": settings.issuer, "sub": "Case-Sensitive.987", "aud": settings.client_id,
            "nonce": self.nonce, "iat": now - 3, "exp": now + 300,
        }

    def _sign(self, settings, *, key=None, claims=None, headers=None):
        return jwt.encode(
            self._claims(settings) if claims is None else claims,
            key or self.signer, algorithm="RS256", headers={"kid": "issued-key", **(headers or {})},
        )

    def _exchange(self, settings, token, *, keys=None, status=200, key_status=200):
        self.network.reset_mock()
        self.network.return_value.getresponse.side_effect = [
            _Response(status, {"id_token": token, "access_token": "unused", "refresh_token": "unused"}),
            _Response(key_status, {"keys": [self.jwk] if keys is None else keys}),
        ]
        return oidc.exchange_oidc_identity(
            settings, code=self.code, nonce=self.nonce, verifier=self.verifier if settings is self.google else None,
        )

    def _wire(self, settings, expected):
        self.assertEqual([(host,) for host, _, _ in expected], [c.args for c in self.network.call_args_list])
        self.assertTrue(all(0 < c.kwargs["timeout"] <= 10 for c in self.network.call_args_list))
        request = self.network.return_value.request
        self.assertEqual([(method, path) for _, method, path in expected], [c.args for c in request.call_args_list])
        post, get = request.call_args_list
        self.assertEqual("application/x-www-form-urlencoded", post.kwargs["headers"]["Content-Type"])
        self.assertIsNone(get.kwargs["body"])
        self.assertNotIn("Authorization", get.kwargs["headers"])
        self.assertEqual(2, self.network.return_value.close.call_count)
        form = parse_qs(post.kwargs["body"].decode("ascii"), strict_parsing=True)
        self.assertEqual(["authorization_code"], form["grant_type"])
        self.assertEqual([settings.callback], form["redirect_uri"])
        self.assertEqual([settings.client_id], form["client_id"])
        self.assertEqual([self.code], form["code"])
        return form

    def _start(self, settings, endpoint):
        url = settings.authorize_url(state=self.state, nonce=self.nonce, verifier=self.verifier)
        self.assertEqual(endpoint, url.partition("?")[0])
        query = parse_qs(urlsplit(url).query, strict_parsing=True)
        for key, value in {"state": self.state, "nonce": self.nonce, "client_id": settings.client_id,
                           "response_type": "code", "redirect_uri": settings.callback}.items():
            self.assertEqual([value], query[key])
        self.assertNotIn("client_secret", query)
        self.assertNotIn(self.verifier, url)
        self.network.assert_not_called()
        return query

    def test_google_s256_backchannel_and_canonical_subject(self):
        google = self.google
        query = self._start(google, "https://accounts.google.com/o/oauth2/v2/auth")
        digest = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode("ascii")).digest())
        self.assertEqual(["S256"], query["code_challenge_method"])
        self.assertEqual([digest.decode("ascii").rstrip("=")], query["code_challenge"])
        self.assertEqual(["openid email profile"], query["scope"])
        claims = {**self._claims(google), "iss": "accounts.google.com", "azp": google.client_id,
                  "email": "first@example.test", "email_verified": True}
        identity = self._exchange(google, self._sign(google, claims=claims))
        self.assertEqual(("https://accounts.google.com", "Case-Sensitive.987", "first@example.test"),
                         (identity.issuer, identity.subject, identity.email))
        self.assertNotIn(identity.subject, repr(identity))
        self.assertNotIn(identity.email, repr(identity))
        form = self._wire(google, [("oauth2.googleapis.com", "POST", "/token"),
                                   ("www.googleapis.com", "GET", "/oauth2/v3/certs")])
        self.assertEqual([self.verifier], form["code_verifier"])
        self.assertEqual([google.client_secret], form["client_secret"])
        claims.update(iss=google.issuer, email="different@example.test", email_verified=False)
        again = self._exchange(google, self._sign(google, claims=claims))
        self.assertEqual((identity.issuer, identity.subject, None), (again.issuer, again.subject, again.email))

    def test_apple_form_post_client_assertion_and_private_relay(self):
        apple = self.apple
        query = self._start(apple, "https://appleid.apple.com/auth/authorize")
        self.assertEqual(["form_post"], query["response_mode"])
        self.assertEqual(["email"], query["scope"])
        self.assertNotIn("code_challenge", query)
        relay = "fixture@privaterelay.appleid.com"
        claims = {**self._claims(apple), "email": relay, "email_verified": "true", "is_private_email": "true"}
        identity = self._exchange(apple, self._sign(apple, claims=claims))
        self.assertEqual(("https://appleid.apple.com", claims["sub"], relay, True),
                         (identity.issuer, identity.subject, identity.email, identity.private_relay))
        form = self._wire(apple, [("appleid.apple.com", "POST", "/auth/token"),
                                  ("appleid.apple.com", "GET", "/auth/keys")])
        self.assertNotIn("code_verifier", form)
        secret, = form["client_secret"]
        self.assertEqual(apple.key_id, jwt.get_unverified_header(secret)["kid"])
        client = jwt.decode(secret, self.apple_key.public_key(), algorithms=["ES256"],
                            issuer=apple.team_id, audience="https://appleid.apple.com")
        self.assertEqual(apple.client_id, client["sub"])
        self.assertEqual(300, client["exp"] - client["iat"])
        self.assertNotIn("PRIVATE KEY", repr(apple))
        self.assertNotIn("PRIVATE KEY", str(form))
        for extra in ({}, {"email": "", "email_verified": True},
                      {"email": relay, "email_verified": "false"}, {"email": relay, "email_verified": 1}):
            result = self._exchange(apple, self._sign(apple, claims={**self._claims(apple), **extra}))
            self.assertEqual((identity.issuer, identity.subject, None), (result.issuer, result.subject, result.email))

    def test_claims_cannot_change_the_issuer_client_principal_or_freshness_contract(self):
        for settings in (self.apple, self.google):
            valid = self._claims(settings)
            now = int(time.time())
            for key in ("iss", "aud", "sub", "exp", "iat", "nonce"):
                with self.subTest(provider=settings.provider, missing=key), self.assertRaises(oidc.OIDCFailure):
                    claims = {k: v for k, v in valid.items() if k != key}
                    self._exchange(settings, self._sign(settings, claims=claims))
            for key, value in (
                ("iss", "https://bad.example.test"), ("iss", settings.issuer[:-1]), ("aud", "other"),
                ("aud", [settings.client_id, "another"]), ("azp", "other"), ("azp", None),
                ("sub", ""), ("sub", " padded"), ("sub", "x" * 256),
                ("iat", now + 90), ("iat", now - 3600), ("iat", str(now - 1)), ("exp", now - 1),
                ("exp", str(now + 200)), ("nbf", now + 300), ("nonce", "wrong"), ("nonce", True),
            ):
                with self.subTest(provider=settings.provider, changed=key, value=value):
                    signed = self._sign(settings, claims={**valid, key: value})
                    with self.assertRaises(oidc.OIDCFailure):
                        self._exchange(settings, signed)
            signed = self._sign(settings, claims={**valid, "aud": [settings.client_id], "azp": settings.client_id})
            self.assertEqual(valid["sub"], self._exchange(settings, signed).subject)

    def test_key_selection_signature_and_algorithm_are_fixed(self):
        settings = self.google
        token = self._sign(settings)
        for keys in ([], [self.jwk, self.jwk], [{**self.jwk, "kid": "other"}],
                     [{**self.jwk, "alg": "RS512"}], [{**self.jwk, "kty": "EC"}],
                     [{**self.jwk, "use": "enc"}], [{**self.jwk, "key_ops": ["sign"]}]):
            with self.assertRaises(oidc.OIDCFailure):
                self._exchange(settings, token, keys=keys)
        with self.assertRaises(oidc.OIDCFailure):
            self._exchange(settings, self._sign(settings, key=self.untrusted))
        for header in ({"kid": ""}, {"jku": "https://other.example.test"}, {"jwk": self.jwk},
                       {"x5u": "https://other.example.test"}, {"typ": "at+jwt"}):
            with self.assertRaises(oidc.OIDCFailure):
                self._exchange(settings, self._sign(settings, headers=header))
            self.assertEqual(1, self.network.call_count)
        symmetric = jwt.encode(self._claims(settings), secrets.token_bytes(32),
                               algorithm="HS256", headers={"kid": "issued-key"})
        with self.assertRaises(oidc.OIDCFailure):
            self._exchange(settings, symmetric)
        self.assertEqual(1, self.network.call_count)

    def test_no_redirect_disclosure_or_cross_provider_failure(self):
        for status in (301, 302, 303, 307, 308, 400, 503):
            with self.assertRaises(oidc.OIDCFailure):
                self._exchange(self.google, self._sign(self.google), status=status)
            self.assertEqual(1, self.network.call_count)
            with self.assertRaises(oidc.OIDCFailure):
                self._exchange(self.apple, self._sign(self.apple), key_status=status)
            self.assertEqual(2, self.network.call_count)
        for failure in (OSError(self.google.client_secret), _Response(200, b"{" + b" " * 65536),
                        _Response(200, b'{"id_token":"one","id_token":"two"}'),
                        _Response(200, {"error": self.code, "id_token": self._sign(self.google)})):
            self.network.return_value.getresponse.side_effect = [failure]
            with self.assertRaises(oidc.OIDCFailure) as caught:
                oidc.exchange_oidc_identity(self.google, code=self.code, verifier=self.verifier, nonce=self.nonce)
            detail = "".join(traceback.format_exception(caught.exception))
            for secret in (self.google.client_secret, self.verifier, self.code, self.nonce):
                self.assertNotIn(secret, detail)
            self.assertIsNone(caught.exception.__context__)
        self.assertEqual(self.apple.issuer, self._exchange(self.apple, self._sign(self.apple)).issuer)

    def test_independent_configuration_and_exact_callback_origins(self):
        env = {"QUORUNE_GOOGLE_CLIENT_ID": self.google.client_id,
               "QUORUNE_GOOGLE_CLIENT_SECRET": self.google.client_secret,
               "QUORUNE_GOOGLE_CALLBACK": self.google.callback,
               "QUORUNE_APPLE_CLIENT_ID": self.apple.client_id, "QUORUNE_APPLE_CALLBACK": self.apple.callback,
               "QUORUNE_APPLE_TEAM_ID": self.apple.team_id, "QUORUNE_APPLE_KEY_ID": self.apple.key_id,
               "QUORUNE_APPLE_PRIVATE_KEY": self.pem.replace("\n", "\\n")}
        load = oidc.OIDCSettings.from_env
        self.assertIsNone(load("google", {}))
        self.assertIsNone(load("apple", {}))
        self.assertIsNone(load("unknown", env))
        self.assertEqual(self.google, load("google", env))
        self.assertEqual(self.apple, load("apple", env))
        self.assertEqual("http://localhost:8123", self.google.origin)
        self.assertEqual("https://accounts.example.test", self.apple.origin)
        self.assertNotIn(self.google.client_secret, repr(self.google))
        for key in tuple(env):
            bad = {**env, key: ""}
            provider = key.split("_")[1].lower()
            self.assertIsNone(load(provider, bad))
            self.assertIsNotNone(load("apple" if provider == "google" else "google", bad))
        self.assertIsNone(load("apple", {**env, "QUORUNE_APPLE_PRIVATE_KEY": "invalid"}))
        self.assertNotEqual(self.google.fingerprint, load("google", {
            **env, "QUORUNE_GOOGLE_CLIENT_ID": "second.apps.googleusercontent.com",
        }).fingerprint)
        for origin in ("http://accounts.example.test", "https://localhost", "https://[::1]",
                       "https://127.0.0.1", "https://user:pass@example.test", "https://example.test:0"):
            callback = origin + "/api/v1/auth/apple/callback"
            self.assertIsNone(load("apple", {**env, "QUORUNE_APPLE_CALLBACK": callback}))
        for callback in (self.google.callback + suffix for suffix in ("/", "#", "?x=1", "\n", "%2F")):
            self.assertIsNone(load("google", {**env, "QUORUNE_GOOGLE_CALLBACK": callback}))
        with self.assertRaises(oidc.OIDCFailure):
            self.google.authorize_url(state=self.state, nonce=self.nonce, verifier="short")
        with self.assertRaises(oidc.OIDCFailure):
            oidc.exchange_oidc_identity(self.google, code=self.code, nonce=self.nonce)
        self.network.assert_not_called()
