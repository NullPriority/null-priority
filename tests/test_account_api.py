"""Exercise browser-facing account routes against a real, restartable server store."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from pathlib import Path
import logging
import secrets
import shutil
import tempfile
from threading import Barrier
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from common import DB_PATH
from server import ServerSettings, create_app
from server.account_email import EmailSettings, send_verification_code as deliver_code
from server.discord_auth import DiscordIdentity, DiscordOAuthSettings
from server.oidc_auth import OIDCFailure, OIDCIdentity, OIDCSettings
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, TAB_COOKIE_PREFIX, _COOKIE_SUFFIX


ORIGIN = "https://accounts.example.test"
AUTH = "/api/v1/auth"
ME = "/api/v1/me"
LIBRARY = ME + "/decks"
PREFERENCES = ME + "/table-preferences"
ADDRESS = "pilot@example.com"
DECK = {
    "entries": [
        {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"},
        {"name": "Mountain", "quantity": 99, "board": "mainboard"},
    ],
}


def _settings(root):
    static = root / "browser"
    static.mkdir()
    (static / "index.html").write_text("<title>Account test</title>", encoding="utf-8")
    cards = root / "cards.sqlite3"
    shutil.copy2(DB_PATH, cards)
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )
    return ServerSettings(
        card_db=cards, database=root / "server.sqlite3", game_root=root / "games",
        static_dir=static, card_snapshot_dir=root / "snapshots", image_cache=root / "images",
        allowed_origins=(ORIGIN,), secure_cookies=True,
        discord_oauth=DiscordOAuthSettings.from_environment({
            "QUORUNE_DISCORD_CLIENT_ID": "198765432109876543",
            "QUORUNE_DISCORD_CALLBACK": ORIGIN + AUTH + "/discord/callback",
            "QUORUNE_DISCORD_TOKEN_AUTH": "pkce",
        }),
        google_oidc=OIDCSettings(
            "google", "1234567890-integration.apps.googleusercontent.com", ORIGIN + AUTH + "/google/callback",
            client_secret=secrets.token_urlsafe(32),
        ),
        apple_oidc=OIDCSettings(
            "apple", "test.example.accounts", ORIGIN + AUTH + "/apple/callback",
            team_id="TESTTEAM01", key_id="TESTKEY001", private_key=pem.decode("ascii"),
        ),
        email_auth=EmailSettings(
            ORIGIN, "auth@example.com", "mail.example.com", 465, "sender", secrets.token_urlsafe(32),
        ),
    )


def _headers(client, *, csrf=False):
    headers = {"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin", "X-Commander-Tab": client.tab}
    if csrf:
        headers["X-CSRF-Token"] = client.cookies[CSRF_COOKIE_NAME]
    return headers


def _token(client):
    return client.cookies[TAB_COOKIE_PREFIX + client.tab]


def _session_clock(instant):
    clock = ExitStack()
    for module in ("server.store", "server.account_sessions"):
        clock.enter_context(patch(module + ".datetime", wraps=datetime)).now.return_value = instant
    return clock


class AccountAPIIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.settings = _settings(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch("server.app.prepare_first_duel", new_callable=AsyncMock))
        self.deliver = self.enterContext(patch("server.account_email.send_verification_code", autospec=True))
        self.exchange = self.enterContext(patch("server.oidc_auth.exchange_oidc_identity", autospec=True))
        self.discord = self.enterContext(patch("server.account_routes.exchange_discord_identity", autospec=True))
        self.discord.return_value = DiscordIdentity("9007199254740992", "Fixture player")
        self.exchange.side_effect = self._identity
        self.running = self.enterContext(ExitStack())
        self._restart()

    def _restart(self):
        self.running.close()
        self.app = create_app(self.settings)
        self.running.enter_context(TestClient(self.app, base_url=ORIGIN))

    def _browser(self, cookies=()):
        client = TestClient(self.app, base_url=ORIGIN, follow_redirects=False)
        self.running.callback(client.close)
        client.tab = secrets.token_hex(16)
        for cookie in cookies:
            client.cookies.jar.set_cookie(copy(cookie))
        return client

    def _identity(self, settings, *, code, verifier, nonce):
        self.assertTrue(code and nonce)
        if settings.provider == "google":
            self.assertTrue(verifier)
            return OIDCIdentity(settings.issuer, "fixture-subject", email=ADDRESS)
        self.assertEqual("apple", settings.provider)
        return OIDCIdentity(
            settings.issuer, "fixture-subject", email="test@privaterelay.appleid.com", private_relay=True,
        )

    def _guest(self, client):
        response = client.post("/api/v1/guests", headers=_headers(client), json={"display_name": "Fixture player"})
        self.assertEqual(201, response.status_code)
        self.assertNotIn("access_token", response.json())
        return response.json()["guest"]["guest_id"]

    def _me(self, client, *, restore=False):
        headers = _headers(client)
        if restore:
            headers["X-Commander-Restore"] = "1"
        result = client.get(ME, headers=headers)
        self.assertEqual(200, result.status_code)
        self.assertIn("no-store", result.headers["cache-control"])
        return result.json()["guest"]

    def _save(self, client, name, width):
        owner = self._guest(client)
        headers = _headers(client, csrf=True)
        draft = client.post(LIBRARY + "/draft", headers=headers, json={**DECK, "name": name})
        self.assertEqual(200, draft.status_code)
        update = client.patch(PREFERENCES, headers=headers,
                              json={"guest_id": owner, "preferences": {"handWidth": width}})
        self.assertEqual(200, update.status_code)
        return owner, draft.json()["deck"]["id"], width

    def _assert_owner(self, client, saved):
        owner, deck, width = saved
        self.assertEqual(owner, self._me(client)["guest_id"])
        headers = _headers(client)
        self.assertEqual([deck], [d["id"] for d in client.get(LIBRARY, headers=headers).json()["decks"]])
        self.assertEqual(200, client.get(f"{LIBRARY}/{deck}", headers=headers).status_code)
        prefs = client.get(PREFERENCES, headers=headers).json()
        self.assertEqual((owner, {"handWidth": width}), (prefs["guest_id"], prefs["preferences"]))
        self.assertEqual(403, client.put("/api/v1/admin/site-controls", headers=_headers(client, csrf=True),
                                         json={"control": "closed", "enabled": True}).status_code)

    def _denied(self, token):
        fresh = self._browser()
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(401, fresh.get(ME, headers=headers).status_code)
        self.assertEqual(401, fresh.get(LIBRARY, headers=headers).status_code)

    def _logout(self, client):
        current = _token(client)
        self.assertEqual(403, client.post(AUTH + "/logout", headers=_headers(client)).status_code)
        response = client.post(AUTH + "/logout", headers=_headers(client, csrf=True))
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.json()["signed_out"])
        self.assertTrue(client.get(AUTH + "/status", headers=_headers(client)).json()["signed_out"])
        self.assertNotIn(TAB_COOKIE_PREFIX + client.tab, client.cookies)
        self.assertEqual(401, client.get(ME, headers={**_headers(client), "X-Commander-Restore": "1"}).status_code)
        self._denied(current)
        return current

    def _start(self, client, provider, *, link):
        response = client.post(f"{AUTH}/{provider}/start", headers=_headers(client, csrf=link),
                               json={"link_current": link})
        self.assertEqual(200, response.status_code)
        query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
        state, = query["state"]
        self.assertTrue(state)
        return state

    def _callback(self, client, provider, state):
        url = f"{AUTH}/{provider}/callback"
        payload = {"code": secrets.token_urlsafe(24), "state": state}
        if provider == "apple":
            return client.post(url, data=payload,
                               headers={"Origin": "https://appleid.apple.com", "Sec-Fetch-Site": "cross-site"})
        return client.get(url, params=payload)

    def _oauth(self, client, provider, *, link):
        previous = _token(client) if link else None
        state = self._start(client, provider, link=link)
        result = self._callback(client, provider, state)
        self.assertEqual(303, result.status_code)
        self.assertEqual("/", result.headers["location"])
        if link:
            self.assertTrue(previous != _token(client))
            self._denied(previous)

    def _mail(self, client, *, link):
        self.deliver.reset_mock()
        response = client.post(AUTH + "/email/start", headers=_headers(client, csrf=link),
                               json={"email": ADDRESS, "link_current": link})
        self.assertEqual(200, response.status_code)
        self.assertEqual({"sent": True}, response.json())
        self.deliver.assert_called_once()
        self.assertEqual(ADDRESS, self.deliver.call_args.kwargs["address"])
        code = self.deliver.call_args.kwargs["code"]
        self.assertTrue(code and code not in response.text)
        return code

    def _verify(self, client, code, *, link=False):
        return client.post(AUTH + "/email/verify", headers=_headers(client, csrf=link), json={"code": code})

    def _email(self, client, *, link):
        previous = _token(client) if link else None
        response = self._verify(client, self._mail(client, link=link), link=link)
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.json()["verified"])
        if link:
            self.assertTrue(previous != _token(client))
            self._denied(previous)

    def test_guest_campaign_follows_linked_identity_through_a_fresh_browser(self):
        from test_campaign_server import playable_fixture

        self.enterContext(patch("server.campaign_content.load_content", side_effect=lambda _: playable_fixture()))
        first = self._browser()
        owner = self._guest(first)
        url = "/api/v1/campaign"
        started = first.post(url, headers=_headers(first, csrf=True), json={
            "campaign_id": None, "revision": 0, "action": {"op": "new", "starter": "host"},
        })
        self.assertEqual(200, started.status_code, started.text[:160])
        save = started.json()
        self._email(first, link=True)
        self.assertEqual(save, first.get(url, headers=_headers(first)).json())
        self._logout(first)
        self._restart()
        returning = self._browser()
        self._email(returning, link=False)
        self.assertEqual(owner, self._me(returning)["guest_id"])
        self.assertEqual(save, returning.get(url, headers=_headers(returning)).json())
        stranger = self._browser()
        self._guest(stranger)
        self.assertEqual("new", stranger.get(url, headers=_headers(stranger)).json()["status"])

    def test_discord_link_before_campaign_preserves_its_owner_after_sign_in(self):
        from test_campaign_server import playable_fixture

        self.enterContext(patch("server.campaign_content.load_content", side_effect=lambda _: playable_fixture()))
        first = self._browser()
        owner = self._guest(first)
        self._oauth(first, "discord", link=True)
        self.assertEqual(owner, self._me(first)["guest_id"])
        url = "/api/v1/campaign"
        response = first.post(url, headers=_headers(first, csrf=True), json={
            "campaign_id": None, "revision": 0, "action": {"op": "new", "starter": "host"},
        })
        self.assertEqual(200, response.status_code)
        self._logout(first)
        other = self._browser()
        self._guest(other)
        self.assertIsNone(other.get(url, headers=_headers(other)).json()["campaign_id"])
        self._restart()
        fresh = self._browser()
        self._oauth(fresh, "discord", link=False)
        self.assertEqual(owner, self._me(fresh)["guest_id"])
        self.assertEqual(response.json(), fresh.get(url, headers=_headers(fresh)).json())

    def test_guest_restart_isolation_and_explicit_logout(self):
        first, second = self._browser(), self._browser()
        a = self._save(first, "First deck", 41)
        b = self._save(second, "Second deck", 46)
        self.assertNotEqual(a[0], b[0])
        self.assertNotEqual(a[1], b[1])
        headers = _headers(second, csrf=True)
        self.assertEqual(404, second.get(f"{LIBRARY}/{a[1]}", headers=headers).status_code)
        self.assertEqual(404, second.delete(f"{LIBRARY}/{a[1]}", headers=headers).status_code)
        self.assertEqual(404, second.post(LIBRARY + "/draft", headers=headers,
                                          json={**DECK, "name": "Foreign edit", "previous_id": a[1]}).status_code)
        self.assertEqual(403, second.patch(PREFERENCES, headers=headers, json={
            "guest_id": a[0], "preferences": {"handWidth": 45},
        }).status_code)
        profiles = [[copy(c) for c in browser.cookies.jar if not c.discard and not c.is_expired()]
                    for browser in (first, second)]
        self._restart()
        reopened, other = (self._browser(profile) for profile in profiles)
        for client, saved in ((reopened, a), (other, b)):
            self.assertEqual(401, client.get(ME, headers=_headers(client)).status_code)
            restore = {**_headers(client), "X-Commander-Restore": "1"}
            self.assertEqual(401, client.get(LIBRARY, headers=restore).status_code)
            cross_site = {**restore, "Origin": "https://foreign.example.test"}
            self.assertEqual(401, client.get(ME, headers=cross_site).status_code)
            restored = client.get(ME, headers=restore)
            self.assertEqual(200, restored.status_code)
            self.assertIn("no-store", restored.headers["cache-control"])
            self.assertIs(restored.json()["restored_guest"], True)
            self.assertEqual(saved[0], restored.json()["guest"]["guest_id"])
            # Even an explicit header cannot turn a tab refresh into a new visit.
            refreshed = client.get(ME, headers=restore)
            self.assertEqual(200, refreshed.status_code)
            self.assertNotIn("restored_guest", refreshed.json())
            self.assertEqual(restored.json()["guest"]["expires_at"], refreshed.json()["guest"]["expires_at"])
            self._assert_owner(client, saved)
        token = self._logout(reopened)
        self._assert_owner(other, b)
        self._restart()
        self._denied(token)
        stale = self._browser(profiles[0])
        self.assertEqual(401, stale.get(ME, headers={**_headers(stale), "X-Commander-Restore": "1"}).status_code)

    def test_browser_guest_renews_across_restart_and_original_expiry(self):
        client = self._browser()
        saved = self._save(client, "Returning guest", 44)
        token = _token(client)
        issued = self.app.state.runtime.store.authenticate(token)
        original = datetime.fromisoformat(issued["expires_at"])
        minimum = datetime.now(timezone.utc) + timedelta(days=364)
        self.assertGreater(original, minimum)
        profile = [copy(c) for c in client.cookies.jar]
        self.assertEqual(3, sum(c.value == token and c.expires > minimum.timestamp() for c in profile))
        csrf = client.cookies[CSRF_COOKIE_NAME]
        self._restart()
        returning = self._browser(profile)
        visit = original - timedelta(days=30)
        with _session_clock(visit):
            response = returning.get(ME, headers={**_headers(returning), "X-Commander-Restore": "1"})
            self.assertEqual(200, response.status_code)
            self.assertTrue(response.json()["restored_guest"])
            self.assertTrue(token not in response.text)
            self.assertEqual((visit + timedelta(days=365)).isoformat(), response.json()["guest"]["expires_at"])
            cookies = SimpleCookie()
            for header in response.headers.get_list("set-cookie"):
                cookies.load(header)
            remembered = "__Host-commander_discord_session" + _COOKIE_SUFFIX
            for name in (COOKIE_NAME, TAB_COOKIE_PREFIX + returning.tab, remembered):
                cookie = cookies[name]
                self.assertTrue(cookie.value == token and cookie["httponly"] and cookie["secure"])
                self.assertEqual(("strict", "/", "", "31536000"),
                                 (cookie["samesite"], cookie["path"], cookie["domain"], cookie["max-age"]))
            self.assertTrue(cookies[CSRF_COOKIE_NAME].value == csrf)
        with _session_clock(original + timedelta(days=1)):
            self._assert_owner(returning, saved)
            expiry = datetime.fromisoformat(self._me(returning)["expires_at"])
        with _session_clock(expiry):
            self.assertEqual(401, returning.get(ME, headers=_headers(returning)).status_code)
            self._denied(token)

    def test_legacy_guest_renews_only_on_browser_boot_and_rotates_on_link(self):
        raw = self._browser()
        response = raw.post("/api/v1/guests", json={"display_name": "Command line"})
        self.assertEqual(201, response.status_code)
        self.assertIn("access_token", response.json())
        api_expiry = datetime.fromisoformat(response.json()["guest"]["expires_at"])
        self.assertLessEqual(api_expiry, datetime.now(timezone.utc) + timedelta(days=7))
        client = self._browser()
        owner = self._guest(client)
        token = _token(client)
        store = self.app.state.runtime.store
        old = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        with store._connection(write=True) as db:
            db.execute("UPDATE guest_sessions SET expires_at=? WHERE guest_id=?", (old, owner))
        for headers in (
            {**_headers(client), "Authorization": "Bearer " + token}, {},
            {**_headers(client), "Sec-Fetch-Site": "same-site"},
        ):
            response = client.get(ME, headers=headers)
            self.assertEqual(old, response.json()["guest"]["expires_at"])
        state = self._start(client, "discord", link=True)
        migrated = self._me(client)
        self.assertEqual(owner, migrated["guest_id"])
        self.assertGreater(datetime.fromisoformat(migrated["expires_at"]), datetime.now(timezone.utc) + timedelta(days=364))
        self.assertTrue(_token(client) == token)
        self.assertEqual("/", self._callback(client, "discord", state).headers["location"])
        self._denied(token)
        linked = self._me(client)
        self.assertEqual((owner, ["discord"]), (linked["guest_id"], linked["linked_methods"]))
        expiry = datetime.fromisoformat(linked["expires_at"])
        self.assertLessEqual(expiry, datetime.now(timezone.utc) + timedelta(days=7))
        with _session_clock(expiry - timedelta(days=1)):
            self.assertEqual(linked["expires_at"], self._me(client)["expires_at"])
        with _session_clock(expiry):
            self.assertEqual(401, client.get(ME, headers=_headers(client)).status_code)

    def test_guest_renewal_keeps_other_tabs_separate_and_cannot_undo_revocation(self):
        client = self._browser()
        first = self._guest(client)
        tab = client.tab
        token = _token(client)
        client.tab = secrets.token_hex(16)
        second = self._guest(client)
        client.tab = tab
        store = self.app.state.runtime.store
        later = datetime.now(timezone.utc) + timedelta(days=15)
        with _session_clock(later):
            self.assertEqual(first, self._me(client)["guest_id"])
            self.assertTrue(client.cookies[COOKIE_NAME] != token)
            other = self._browser(client.cookies.jar)
            self.assertEqual(second, self._me(other, restore=True)["guest_id"])
        renew = store.renew_browser_guest

        def sign_out_before_renewal(credential):
            store.revoke_session(credential)
            return renew(credential)

        with _session_clock(later + timedelta(days=2)):
            with patch.object(store, "renew_browser_guest", side_effect=sign_out_before_renewal):
                self.assertEqual(401, client.get(ME, headers=_headers(client)).status_code)
            self._denied(token)
            self.assertEqual(second, self._me(other)["guest_id"])

    def test_all_methods_keep_the_same_owner_across_restart_and_new_devices(self):
        client = self._browser()
        saved = self._save(client, "Persistent library", 46)
        providers = ("discord", "google", "apple")
        for provider in providers:
            with self.subTest(link=provider):
                self._oauth(client, provider, link=True)
                self._assert_owner(client, saved)
        self._email(client, link=True)
        guest = self._me(client)
        self.assertTrue(guest["discord_linked"])
        self.assertCountEqual((*providers, "email"), guest["linked_methods"])
        self._assert_owner(client, saved)
        revoked = self._logout(client)
        self._restart()
        self._denied(revoked)
        for provider in ("email", *providers):
            with self.subTest(login=provider):
                fresh = self._browser()
                if provider == "email":
                    self._email(fresh, link=False)
                else:
                    self._oauth(fresh, provider, link=False)
                self._assert_owner(fresh, saved)
                self._logout(fresh)

    def test_recovery_rejects_wrong_browser_expiry_and_replayed_proof(self):
        owner = self._browser()
        saved = self._save(owner, "Recovery deck", 44)
        self._email(owner, link=True)
        self._logout(owner)
        fresh, wrong = self._browser(), self._browser()
        code = self._mail(fresh, link=False)
        # Use the correct tab selector without its HttpOnly browser proof.
        wrong.tab = fresh.tab
        self.assertEqual(400, self._verify(wrong, code).status_code)
        self.assertEqual(401, wrong.get(ME, headers=_headers(wrong)).status_code)
        future = datetime.now(timezone.utc) + timedelta(minutes=11)
        with patch("server.account_identities._now", return_value=future):
            self.assertEqual(400, self._verify(fresh, code).status_code)
        self.assertEqual(401, fresh.get(ME, headers=_headers(fresh)).status_code)
        current = self._browser()
        code = self._mail(current, link=False)
        replay = self._browser(current.cookies.jar)
        replay.tab = current.tab
        self.assertEqual(200, self._verify(current, code).status_code)
        self._assert_owner(current, saved)
        self.assertEqual(400, self._verify(replay, code).status_code)
        self.assertEqual(401, replay.get(ME, headers=_headers(replay)).status_code)
        self._assert_owner(current, saved)

    def test_link_proof_is_bound_to_session_and_origin(self):
        client, other = self._browser(), self._browser()
        owner = self._guest(client)
        unrelated = self._guest(other)
        for provider in ("google", "apple", "email"):
            with self.subTest(provider=provider):
                start = f"{AUTH}/{provider}/start"
                payload = {"link_current": True}
                if provider == "email":
                    payload["email"] = ADDRESS
                self.assertEqual(403, client.post(start, headers=_headers(client), json=payload).status_code)
                cross_site = {**_headers(client, csrf=True), "Origin": "https://foreign.example.test"}
                self.assertEqual(403, client.post(start, headers=cross_site, json=payload).status_code)
        self.deliver.assert_not_called()
        state = self._start(client, "google", link=True)
        result = self._callback(other, "google", state)
        self.assertEqual(303, result.status_code)
        self.assertEqual("/?auth_error=expired", result.headers["location"])
        self.exchange.assert_not_called()
        self.assertEqual(unrelated, self._me(other)["guest_id"])
        self.assertEqual(owner, self._me(client)["guest_id"])
        # Replay the actual browser proof after the linking credential has been revoked.
        state = self._start(client, "google", link=True)
        stale = self._browser(client.cookies.jar)
        stale.tab = client.tab
        self._logout(client)
        result = self._callback(stale, "google", state)
        self.assertEqual(303, result.status_code)
        self.assertEqual("/?auth_error=expired", result.headers["location"])
        self.assertEqual(401, stale.get(ME, headers=_headers(stale)).status_code)

    def test_parallel_link_has_one_owner_and_duplicate_is_idempotent(self):
        clients = self._browser(), self._browser()
        saved = self._save(clients[0], "First library", 41), self._save(clients[1], "Second library", 44)
        states = [self._start(client, "google", link=True) for client in clients]
        rendezvous = Barrier(2, timeout=10)

        def simultaneous(*args, **kwargs):
            identity = self._identity(*args, **kwargs)
            rendezvous.wait()
            return identity

        self.exchange.side_effect = simultaneous
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(self._callback, client, "google", state) for client, state in zip(clients, states)]
            responses = [call.result() for call in calls]
        self.exchange.side_effect = self._identity
        self.assertEqual([303, 303], [r.status_code for r in responses])
        paths = [r.headers["location"] for r in responses]
        self.assertCountEqual(["/", "/?auth_error=conflict"], paths)
        winner = paths.index("/")
        for index, client in enumerate(clients):
            self._assert_owner(client, saved[index])
            self.assertEqual(index == winner, "google" in self._me(client)["linked_methods"])
        self._oauth(clients[winner], "google", link=True)
        self.assertEqual(["google"], self._me(clients[winner])["linked_methods"])
        self._assert_owner(clients[winner], saved[winner])
        reauthenticated = self._browser()
        self._oauth(reauthenticated, "google", link=False)
        self._assert_owner(reauthenticated, saved[winner])

    def test_email_collision_and_provider_email_do_not_merge_users(self):
        first, second = self._browser(), self._browser()
        a = self._save(first, "Verified email", 41)
        b = self._save(second, "Independent subject", 45)
        self._email(first, link=True)
        # Google asserts the exact same email. Only its issuer and subject identify this link.
        self._oauth(second, "google", link=True)
        self.assertEqual(["google"], self._me(second)["linked_methods"])
        conflict = self._verify(second, self._mail(second, link=True), link=True)
        self.assertEqual(409, conflict.status_code)
        self._assert_owner(first, a)
        self._assert_owner(second, b)
        self.assertEqual(["google"], self._me(second)["linked_methods"])
        fresh = self._browser()
        self._email(fresh, link=False)
        self._assert_owner(fresh, a)
        # The same opaque subject with a different issuer is a separate identity.
        self._oauth(first, "apple", link=True)
        self._assert_owner(first, a)
        returning = self._browser()
        self._oauth(returning, "google", link=False)
        self._assert_owner(returning, b)

    def test_provider_outage_and_disabled_configuration_preserve_other_methods(self):
        owner = self._browser()
        saved = self._save(owner, "Fallback", 43)
        self._email(owner, link=True)
        self.exchange.side_effect = OIDCFailure("Provider unavailable")
        state = self._start(owner, "google", link=True)
        result = self._callback(owner, "google", state)
        self.assertEqual(303, result.status_code)
        self.assertEqual("/?auth_error=provider", result.headers["location"])
        self.assertEqual(["email"], self._me(owner)["linked_methods"])
        self._assert_owner(owner, saved)
        self._logout(owner)
        self.settings = replace(self.settings, google_oidc=None)
        self._restart()
        fresh = self._browser()
        methods = fresh.get(AUTH + "/providers").json()
        self.assertFalse(methods.get("google", False))
        self.assertTrue(methods["email"])
        self.assertEqual(404, fresh.post(AUTH + "/google/start", headers=_headers(fresh),
                                         json={"link_current": False}).status_code)
        self._email(fresh, link=False)
        self._assert_owner(fresh, saved)

    def test_malformed_verification_and_access_logs_do_not_echo_secrets(self):
        from server.__main__ import _CredentialAccessFilter

        browser = self._browser()
        address = f"{secrets.token_hex(8)}@example.com"
        code = secrets.token_urlsafe(32)
        for path, payload in (
            ("/email/start", {"email": address, "subject": code}),
            ("/email/verify", {"email": address, "code": code}),
        ):
            with self.subTest(path=path):
                response = browser.post(AUTH + path, headers=_headers(browser), json=payload)
                self.assertEqual(400, response.status_code)
                self.assertTrue(address not in response.text and code not in response.text)
        self.deliver.assert_not_called()
        access_filter = _CredentialAccessFilter()
        for path in ("/discord/callback", "/google/callback/", "/apple/callback",
                     "/email/start", "/email/verify", "/unknown"):
            with self.subTest(path=path):
                target = f"{AUTH}{path}?code={code}&state={code}&email={address}&code=%zz"
                args = ("127.0.0.1", "POST", target, "1.1", 400)
                record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "%s %s %s %s %s", args, None)
                self.assertTrue(access_filter.filter(record))
                self.assertEqual(AUTH + path, record.args[2])
                self.assertTrue(code not in record.getMessage() and address not in record.getMessage())

    def test_profile_custom_fields_remain_private_and_follow_only_chosen_sources(self):
        from base64 import b64encode
        from io import BytesIO
        from PIL import Image

        def png(color):
            raw = BytesIO()
            Image.new("RGB", (64, 64), color).save(raw, format="PNG")
            return raw.getvalue()

        def upload(color):
            return "data:image/png;base64," + b64encode(png(color)).decode()

        endpoint = ME + "/appearance"
        client, other = self._browser(), self._browser()
        owner = self._guest(client)
        self._guest(other)
        def profile():
            response = client.get(endpoint, headers=_headers(client))
            self.assertEqual(200, response.status_code)
            self.assertIn("no-store", response.headers["Cache-Control"])
            return response.json()
        def save(row, status=200, **updates):
            body = {"revision": row["revision"], "sources": row["sources"], **updates}
            response = client.patch(endpoint, headers=_headers(client, csrf=True), json=body)
            self.assertEqual(status, response.status_code, response.text[:150])
            return response.json()
        first = profile()
        self.assertEqual((owner, 0), (first["guest_id"], first["revision"]))
        self.assertEqual(403, client.patch(endpoint, headers=_headers(client),
                         json={"revision": 0, "sources": first["sources"]}).status_code)
        save(first, 422, avatar_data="data:image/svg+xml;base64,PHN2Zy8+")
        save(first, 422, sources={**first["sources"], "avatar": "discord"})
        custom = save(first, display_name="Custom hero", avatar_data=upload("red"), banner_data=upload("blue"))
        save(first, 409, display_name="Race")
        for key, size in (("avatar_url", (384, 384)), ("banner_url", (1600, 480))):
            response = client.get(custom[key], headers=_headers(client))
            self.assertEqual("image/webp", response.headers["content-type"])
            self.assertEqual(size, Image.open(BytesIO(response.content)).size)
            self.assertEqual(404, other.get(custom[key], headers=_headers(other)).status_code)
        self.discord.return_value = DiscordIdentity("9007199254740992", "From Discord", "avatar", "banner")
        from server.profile_media import normalize_image
        with patch("server.account_appearance.provider_image",
                   side_effect=lambda p, u, kind: normalize_image(png("green"), kind)):
            self._oauth(client, "discord", link=True)
        initial = profile()
        self.assertEqual("Custom hero", initial["display_name"])
        self.assertIn("discord", initial["providers"])
        updated = save(initial, sources=dict(display_name="discord", avatar="custom", banner="discord"))
        self.assertEqual("From Discord", updated["display_name"])
        self.assertIn("custom/avatar", updated["avatar_url"])
        self.assertIn("discord/banner", updated["banner_url"])
        self._logout(client)
        self.discord.return_value = DiscordIdentity("9007199254740992", "Updated at login", "avatar", "banner")
        client = self._browser()
        with patch("server.account_appearance.provider_image",
                   side_effect=lambda p, u, kind: normalize_image(png("yellow"), kind)):
            self._oauth(client, "discord", link=False)
        refreshed = profile()
        self.assertEqual(owner, refreshed["guest_id"])
        self.assertEqual("Updated at login", refreshed["display_name"])
        self.assertEqual("Custom hero", refreshed["custom"]["display_name"])
        self.assertIn("custom/avatar", refreshed["avatar_url"])
        self.assertNotEqual(updated["banner_url"], refreshed["banner_url"])
        self.assertEqual(404, client.get(updated["banner_url"], headers=_headers(client)).status_code)
        # Complete an image download only after the player has selected Custom.
        from server.account_appearance import sync_identity

        def finish_after_edit(provider, url, kind):
            save(refreshed, sources=first["sources"])
            return normalize_image(png("purple"), kind)

        late = DiscordIdentity("9007199254740992", "Delayed", "avatar", None)
        store = self.app.state.runtime.store
        with patch("server.account_appearance.provider_image", side_effect=finish_after_edit) as download:
            sync_identity(store, _token(client), "discord", late)
        download.assert_called_once()
        reset = profile()
        self.assertEqual("Custom hero", reset["display_name"])
        self.assertEqual(first["sources"], reset["sources"])
        self.assertIn("custom/avatar", reset["avatar_url"])
        self.assertIn("custom/banner", reset["banner_url"])

        def finish_after_logout(provider, url, kind):
            self._logout(client)
            return normalize_image(png("purple"), kind)

        with patch("server.account_appearance.provider_image", side_effect=finish_after_logout) as download:
            sync_identity(store, _token(client), "discord", late)
        download.assert_called_once()
        with store._connection() as db:
            row = db.execute("SELECT revision FROM guest_appearance WHERE guest_id=?", (owner,)).fetchone()
            self.assertEqual(reset["revision"], row["revision"])

    def test_profile_image_providers_are_closed_and_mail_errors_are_generic(self):
        from server.profile_media import discord_image, provider_image, decode_upload
        from server.account_email import normalize_address, EmailDeliveryError
        from unittest.mock import MagicMock

        self.assertEqual("https://cdn.discordapp.com/avatars/88/" + "a"*32 + ".webp?size=512",
                         discord_image("88", "a"*32, "avatar"))
        self.assertIsNone(discord_image("88", "../arbitrary", "avatar"))
        with patch("server.profile_media.HTTPSConnection") as http:
            for url in ("http://lh3.googleusercontent.com/a", "https://localhost/secret",
                        "https://lh3.googleusercontent.com@localhost/profile",
                        "https://lh3.googleusercontent.com.invalid/portrait"):
                with self.assertRaises(ValueError):
                    provider_image("google", url, "avatar")
            http.assert_not_called()
        with self.assertRaises(ValueError):
            decode_upload("data:image/png;base64,YmFk", "avatar")
        self.assertEqual("My.Name+demo@example.org", normalize_address("My.Name+demo@EXAMPLE.ORG"))
        for address in ("not-an-address", "a@b.test\\nX-Header: test", "a@example.test,b@example.test"):
            with self.assertRaises(ValueError):
                normalize_address(address)
        secret = secrets.token_urlsafe(32)
        transport = MagicMock()
        with patch("server.account_email.smtplib.SMTP_SSL", return_value=transport):
            deliver_code(self.settings.email_auth, address=ADDRESS, code=secret)
            sent = transport.send_message.call_args.args[0]
            self.assertIn(secret, sent.get_content())
            self.assertNotIn(secret, str(sent["subject"]))
        with patch("server.account_email.smtplib.SMTP_SSL", side_effect=OSError(secret)):
            with self.assertRaises(EmailDeliveryError) as caught:
                deliver_code(self.settings.email_auth, address=ADDRESS, code=secret)
            self.assertNotIn(secret, str(caught.exception))
