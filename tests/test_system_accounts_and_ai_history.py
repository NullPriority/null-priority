from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune import DeckDefinition, deck_list_fingerprint
from quorune.deck import DeckEntry
from quorune.record import ENGINE_VERSION
from quorune.record_checkpoint import RECORD_SCHEMA_VERSION
from server.ai_match_history import register_ai_match_history_routes
from server.codex_seat_config import CodexSeatConfig
from server.profile_social import initialize_profile_social, register_profile_social_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.room_presence import initialize_room_presence, register_room_presence_routes
from server.store import ServerStore, token_hash, utc_now
from server.system_accounts import register_system_account_routes


_CS = {"Origin": "http://testserver", "X-CSRF-Token": "test-csrf"}
_ACCOUNTS = "/api/v1/me/system-accounts"
_PROFILES = "/api/v1/profiles"
_HISTORY = "/api/v1/ai-games"


class SystemAccountsAndHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.records = root / "games"
        self.records.mkdir()
        self.store = ServerStore(root / "index.sqlite3")
        with self.store._connection(write=True) as connection:
            initialize_profile_social(connection)
            initialize_room_presence(connection)
        self.app = FastAPI()
        self.app.add_middleware(PrivateResponseHeaders)
        self.app.state.runtime = SimpleNamespace(
            store=self.store, profile_metrics=SimpleNamespace(activity=lambda _guest_id: {}),
        )
        self.operator_id, self.operator = self.player("Site operator", linked=True)
        register_profile_social_routes(self.app)
        register_room_presence_routes(self.app)
        register_system_account_routes(self.app, self.operator_id)
        register_ai_match_history_routes(self.app, self.records)

    def player(self, name: str, *, linked: bool = False) -> tuple[str, TestClient]:
        guest, credential = self.store.create_guest(name)
        guest_id = guest["guest_id"]
        if linked:
            credential = uuid4().hex + uuid4().hex
            with self.store._connection(write=True) as connection:
                connection.execute("INSERT INTO guest_discord_identities VALUES (?, ?)", ("operator-test", guest_id))
                connection.execute(
                    "INSERT INTO guest_extra_sessions VALUES (?, ?, ?)", (token_hash(credential), guest_id, guest["expires_at"]),
                )
        browser = TestClient(self.app, cookies={COOKIE_NAME: credential, CSRF_COOKIE_NAME: _CS["X-CSRF-Token"]})
        self.addCleanup(browser.close)
        return guest_id, browser

    @staticmethod
    def deck(name: str, commander: str) -> DeckDefinition:
        return DeckDefinition(name, [DeckEntry(commander, 1, "commander"), DeckEntry("Island", 99, "mainboard")], [commander])

    def match(
        self, host: str, *, model: str, deck: DeckDefinition, result: str | None,
        visibility: str = "public", source: str | None = None, status: str = "complete", seats: int = 2,
    ) -> str:
        room, _ = self.store.create_room(host, seed=47, player_count=seats, visibility=visibility)
        room_id = room["room_id"]
        self.store.assign_codex_seat(
            room_id, host, "B", CodexSeatConfig(model, "medium", False, 20),
            deck, fingerprint=deck_list_fingerprint(deck), preflight={}, source_deck_id=source,
        )
        game_id, now = uuid4().hex, utc_now()
        path = self.records / game_id
        path.mkdir()
        (path / "manifest.json").write_text(json.dumps({
            "game_id": game_id, "status": status, "winner": result if result != "draw" else None,
            "schema_version": RECORD_SCHEMA_VERSION, "engine_version": ENGINE_VERSION,
            "draw": result == "draw", "private_payload": "marker from a private hand",
        }), encoding="utf-8")
        with self.store._connection(write=True) as connection:
            connection.execute(
                "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)", (game_id, room_id, status, str(path), 37, now, now),
            )
            connection.execute("UPDATE rooms SET game_id = ?, status = 'active' WHERE room_id = ?", (game_id, room_id))
        return game_id

    def read_history(self, browser: TestClient, **filters):
        response = browser.get(_HISTORY, params=filters)
        self.assertEqual(200, response.status_code, response.text)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertNotIn("marker from a private hand", response.text)
        return response.json()

    def test_operator_can_hide_and_restore_a_system_account_without_disabling_table_access(self):
        maybe_system, user = self.player("QA sparring account")
        _, same_name = self.player("Site operator")
        _, observer = self.player("Human observer")
        visible = observer.get(_PROFILES, params={"q": "QA"}).json()["profiles"]
        self.assertEqual(["QA sparring account"], [entry["display_name"] for entry in visible])
        profile_id = visible[0]["id"]
        endpoint = f"{_ACCOUNTS}/{maybe_system}"
        self.assertEqual({"can_manage": False}, same_name.get(_ACCOUNTS).json())
        self.assertEqual(403, same_name.put(endpoint, headers=_CS, json={"system_account": True}).status_code)
        self.assertEqual(403, self.operator.put(endpoint, json={"system_account": True}).status_code)
        self.assertEqual(422, self.operator.put(endpoint, headers=_CS, json={"system_account": "true"}).status_code)
        search = self.operator.get(_ACCOUNTS, params={"query": "QA"}).json()
        self.assertEqual([{"id": maybe_system, "display_name": "QA sparring account", "system_account": False}], search["accounts"])
        self.assertTrue(user.post("/api/v1/me/presence", headers=_CS, json={
            "available": True, "allow_private_profile": True,
        }).json()["available"])
        room, invite = self.store.create_room(self.operator_id, seed=7)
        self.assertEqual(1, len(self.operator.get(f"/api/v1/rooms/{room['room_id']}/online-players").json()["players"]))
        self.assertEqual({"system_account": True}, self.operator.put(endpoint, headers=_CS, json={"system_account": True}).json())
        self.assertEqual([], observer.get(_PROFILES, params={"q": "QA"}).json()["profiles"])
        self.assertEqual(404, observer.get(f"{_PROFILES}/{profile_id}").status_code)
        self.assertEqual(False, user.patch(
            "/api/v1/me/profile/visibility", headers=_CS, json={"public": True},
        ).json()["profile"]["public"])
        self.assertFalse(user.post("/api/v1/me/presence", headers=_CS, json={
            "available": True, "allow_private_profile": True,
        }).json()["available"])
        self.assertEqual([], self.operator.get(f"/api/v1/rooms/{room['room_id']}/online-players").json()["players"])
        joined = self.store.join_room(maybe_system, invite_code=invite, seat="B")
        self.assertTrue(next(seat for seat in joined["seats"] if seat["seat"] == "B")["mine"])
        other_view = self.store.room(room["room_id"], self.operator_id)
        self.assertNotIn(maybe_system, str(other_view))
        self.assertNotIn("QA sparring account", str(other_view))
        self.assertIn("Seat B", str(other_view))
        self.assertEqual({"system_account": False}, self.operator.put(endpoint, headers=_CS, json={"system_account": False}).json())
        self.assertEqual(profile_id, observer.get(_PROFILES, params={"q": "QA"}).json()["profiles"][0]["id"])

    def test_results_across_hosts_redact_private_matches_and_link_only_current_public_winning_decks(self):
        host, owner = self.player("Public match host")
        private_host, private_browser = self.player("Private match host")
        _, observer = self.player("Unseated visitor")
        deck = self.deck("Published current deck", "Talrand, Sky Summoner")
        publication = self.store.save_library_deck(
            host, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None, public=True,
        )["id"]
        public_win = self.match(host, model="pilot-blue", deck=deck, result="B", source=publication)
        self.match(host, model="pilot-blue", deck=deck, result="A", source=publication)
        self.match(private_host, model="pilot-green", deck=self.deck("Held deck", "Sultai commander"), result="draw", seats=4)
        paused = self.match(host, model="pilot-green", deck=deck, result=None, status="paused")
        private_win = self.match(
            private_host, model="pilot-green", deck=self.deck("Unpublished winner name", "Private commander"),
            result="B", visibility="invite",
        )

        history = self.read_history(observer)
        self.assertEqual({
            "matches": 4, "settled_matches": 3, "codex_wins": 1, "draws": 1,
            "unfinished": 1, "pending": 0, "unavailable": 0, "aborted": 0,
        }, history["overview"])
        games = {game["game_id"]: game for game in history["matches"]}
        self.assertNotIn(private_win, games)
        self.assertEqual({
            "name": deck.name, "commanders": list(deck.commanders), "public_id": publication,
        }, games[public_win]["winning_deck"])
        self.assertEqual("pilot-blue", games[public_win]["winning_model"])
        self.assertIsNone(games[paused]["outcome"])
        model = history["models"][0]
        self.assertEqual({"model": "pilot-blue", "format_profile": "commander_duel", "seats": 2, "wins": 1, "draws": 0}, model)
        self.assertEqual(1, self.read_history(observer, profile="commander_multiplayer")["overview"]["matches"])
        self.assertEqual(422, observer.get(_HISTORY, params={"profile": "unknown"}).status_code)
        private_games = {game["game_id"]: game for game in self.read_history(private_browser)["matches"]}
        self.assertEqual("Unpublished winner name", private_games[private_win]["winning_deck"]["name"])
        self.assertFalse(private_games[private_win]["can_watch"])
        self.assertTrue(private_games[private_win]["can_rejoin"])

        self.store.save_library_deck(
            host, deck, fingerprint=deck_list_fingerprint(deck), previous_id=publication, public=False,
        )
        unlisted = next(game for game in self.read_history(observer)["matches"] if game["game_id"] == public_win)
        self.assertIsNone(unlisted["winning_deck"])
        owner_view = next(game for game in self.read_history(owner)["matches"] if game["game_id"] == public_win)
        self.assertEqual(deck.name, owner_view["winning_deck"]["name"])
        self.assertNotIn("public_id", owner_view["winning_deck"])
        with self.store._connection() as connection:
            status = connection.execute(
                "SELECT g.is_system_account, g.revoked_at FROM room_codex_seats c "
                "JOIN room_seats s USING (room_id, seat) JOIN guest_sessions g ON g.guest_id = s.guest_id"
            ).fetchall()
            self.assertEqual(5, len(status))
            self.assertTrue(all(row["is_system_account"] and row["revoked_at"] for row in status))

    def test_missing_and_impossible_results_are_excluded_from_wins(self):
        host, _ = self.player("History host")
        _, observer = self.player("History reader")
        deck = self.deck("Deck snapshot", "Talrand, Sky Summoner")
        missing = self.match(host, model="pilot-blue", deck=deck, result=None)
        (self.records / missing / "manifest.json").unlink()
        self.match(host, model="pilot-blue", deck=deck, result="D")
        history = self.read_history(observer)
        self.assertEqual(2, history["overview"]["unavailable"])
        self.assertEqual(0, history["overview"]["settled_matches"])
        self.assertEqual([], history["models"])
        self.assertTrue(all(game["winning_deck"] is None for game in history["matches"]))
        with TestClient(self.app) as unsigned:
            self.assertEqual(401, unsigned.get(_HISTORY).status_code)

    def test_ai_summary_preserves_visibility_and_defers_saved_record_checks(self):
        host, owner = self.player("AI listing host")
        _, observer = self.player("AI listing reader")
        deck = self.deck("Unpublished list", "Talrand, Sky Summoner")
        current = self.match(host, model="pilot-blue", deck=deck, result="B")
        private = self.match(host, model="pilot-green", deck=deck, result="A", visibility="invite")
        older = self.match(host, model="pilot-old", deck=deck, result=None, status="paused")
        old_manifest = self.records / older / "manifest.json"
        data = json.loads(old_manifest.read_text(encoding="utf-8"))
        data["engine_version"] = "former-test-rules"
        old_manifest.write_text(json.dumps(data), encoding="utf-8")

        with patch("server.ai_match_history.read_profile_outcome", side_effect=AssertionError), patch(
            "server.ai_match_history.describe_game_open_status", side_effect=AssertionError,
        ):
            summary = self.read_history(observer, availability="summary")
            owner_summary = self.read_history(owner, availability="summary")
        self.assertEqual(1, summary["overview"]["pending"])
        self.assertEqual(0, summary["overview"]["settled_matches"])
        self.assertEqual([], summary["models"])
        self.assertEqual({current, older}, {game["game_id"] for game in summary["matches"]})
        self.assertEqual({current, private, older}, {game["game_id"] for game in owner_summary["matches"]})
        for game in owner_summary["matches"] + summary["matches"]:
            self.assertFalse(game["can_rejoin"])
            self.assertFalse(game["can_watch"])
            self.assertNotIn("open_block", game)

        verified = self.read_history(observer)
        self.assertEqual(1, verified["overview"]["settled_matches"])
        matches = {game["game_id"]: game for game in verified["matches"]}
        self.assertNotIn(private, matches)
        self.assertEqual("codex_win", matches[current]["outcome"])
        self.assertIsNone(matches[current]["winning_deck"])
        self.assertTrue(matches[current]["can_watch"])
        self.assertFalse(matches[older]["can_watch"])
        self.assertEqual("game_rules_build_required", matches[older]["open_block"])
        with TestClient(self.app) as unsigned:
            self.assertEqual(401, unsigned.get(_HISTORY, params={"availability": "summary"}).status_code)


class AccountIdentityStoreTests(unittest.TestCase):
    GOOGLE = "https://accounts.google.com"
    APPLE = "https://appleid.apple.com"
    EMAIL = "person@example.invalid"

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "accounts.sqlite3"
        self.store = ServerStore(self.path)

    def _claim(self, provider, token=None, *, tab=None, email=None):
        tab = tab or uuid4().hex
        state, proof = self.store.create_account_attempt(
            provider=provider, tab_id=tab, link_credential=token, email=email,
        )
        return self.store.consume_account_attempt(state, provider=provider, tab_id=tab, browser_proof=proof)

    def test_durable_owner_rotates_only_linking_session_and_recovers_all_methods(self):
        from server.discord_auth import DiscordIdentity
        from server.store_errors import StoreForbidden, StoreNotFound
        from server.table_settings import TableSettingsPatch

        guest, token = self.store.create_guest("Private test player")
        owner = guest["guest_id"]
        deck = SystemAccountsAndHistoryTests.deck("Private deck", "Talrand, Sky Summoner")
        saved = self.store.save_library_deck(owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        settings = TableSettingsPatch(guest_id=owner, preferences={"autoPass": False})
        self.store.update_table_settings(owner, settings)
        self.store = ServerStore(self.path)
        self.assertEqual(owner, self.store.authenticate(token)["guest_id"])
        state, _ = self.store.create_discord_attempt(tab_id=uuid4().hex, link_credential=token)
        previous = self.store.discord_guest(
            DiscordIdentity("9007199254740992", "Discord test"), attempt=self.store.consume_discord_attempt(state),
        )
        for provider, issuer in (("google", self.GOOGLE), ("apple", self.APPLE)):
            current = self.store.account_guest(attempt=self._claim(provider, previous), issuer=issuer, subject="42")
            with self.assertRaises(StoreForbidden):
                self.store.authenticate(previous)
            self.assertEqual(owner, self.store.authenticate(current)["guest_id"])
            previous = current
        linked = self.store.account_guest(attempt=self._claim("email", previous, email=self.EMAIL))
        self.assertEqual(["discord", "google", "apple", "email"], self.store.linked_methods(owner))
        self.store = ServerStore(self.path)
        recovered = self.store.account_guest(attempt=self._claim("email", email="person@EXAMPLE.INVALID"))
        self.store.revoke_session(linked)
        for obsolete in (token, previous, linked):
            with self.assertRaises(StoreForbidden):
                self.store.authenticate(obsolete)
        self.assertEqual(owner, self.store.authenticate(recovered)["guest_id"])
        self.assertEqual(deck.to_dict(), self.store.saved_deck(owner, saved["id"]).to_dict())
        self.assertEqual({"autoPass": False}, self.store.table_settings(owner)["preferences"])
        other, _ = self.store.create_guest(guest["display_name"])
        with self.assertRaises(StoreNotFound):
            self.store.saved_deck(other["guest_id"], saved["id"])

    def test_state_proof_claim_and_expiry_are_bound_and_single_use(self):
        from datetime import datetime, timedelta, timezone
        from server.store_errors import StoreForbidden

        tab = uuid4().hex
        state, proof = self.store.create_account_attempt(
            provider="email", tab_id=tab, link_credential=None, email=self.EMAIL,
        )
        self.assertNotEqual(state, proof)
        self.assertGreaterEqual(len(state), 43)
        self.assertEqual(tab, self.store.account_attempt_tab(state, provider="email"))
        arguments = dict(provider="email", browser_proof=proof, tab_id=tab)
        for changed in ({"provider": "apple"}, {"browser_proof": state}, {"tab_id": uuid4().hex}):
            with self.assertRaises(StoreForbidden):
                self.store.consume_account_attempt(state, **{**arguments, **changed})
        claim = self.store.consume_account_attempt(state, **arguments)
        self.assertIsNone(self.store.account_attempt_tab(state, provider="email"))
        with self.assertRaises(StoreForbidden):
            self.store.consume_account_attempt(state, **arguments)
        with self.store._connection() as db:
            row = db.execute("SELECT * FROM guest_account_attempts").fetchone()
            for private in (state, proof, claim.claim, self.EMAIL):
                self.assertNotIn(private, repr(tuple(row)))
                self.assertNotIn(private, repr(claim))
        with patch("server.account_identities._now", return_value=datetime.now(timezone.utc) + timedelta(minutes=11)):
            with self.assertRaises(StoreForbidden):
                self.store.account_guest(attempt=claim)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=claim)
        tab = uuid4().hex
        state, proof = self.store.create_account_attempt(
            provider="google", tab_id=tab, link_credential=None, config_fingerprint="tenant-a",
        )
        with self.assertRaises(StoreForbidden):
            self.store.consume_account_attempt(state, provider="google", tab_id=tab, browser_proof=proof,
                                               config_fingerprint="tenant-b")
        claim = self.store.consume_account_attempt(state, provider="google", tab_id=tab, browser_proof=proof,
                                                   config_fingerprint="tenant-a")
        fresh = self.store.account_guest(attempt=claim, issuer=self.GOOGLE, subject="42")
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=claim, issuer=self.GOOGLE, subject="42")
        self.assertEqual(["google"], self.store.linked_methods(self.store.authenticate(fresh)["guest_id"]))

    def test_link_rechecks_live_session_and_discord_tab_supersession(self):
        from server.discord_auth import DiscordIdentity
        from server.store_errors import StoreForbidden

        guest, original = self.store.create_guest("Original")
        tab = uuid4().hex
        stale = self._claim("google", original, tab=tab)
        state, _ = self.store.create_discord_attempt(tab_id=tab, link_credential=original)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=stale, issuer=self.GOOGLE, subject="42")
        discord = self.store.consume_discord_attempt(state)
        switched = self._claim("apple", original, tab=tab)
        with self.assertRaises(StoreForbidden):
            self.store.discord_guest(DiscordIdentity("88888", "Other"), attempt=discord)
        self.store.create_guest("New tab player", discord_tab_id=tab)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=switched, issuer=self.APPLE, subject="42")
        active = self._claim("email", original, email=self.EMAIL)
        self.store.revoke_session(original)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=active)
        self.assertEqual([], self.store.linked_methods(guest["guest_id"]))

    def test_distinct_subjects_cannot_acquire_a_player_or_administration(self):
        from server.permissions import effective_permissions
        from server.store_errors import StoreConflict, StoreForbidden

        guest, token = self.store.create_guest("Reserved name")
        owner = guest["guest_id"]
        self.store = ServerStore(self.path, admin_guest_id=owner)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=self._claim("google", token), issuer=self.APPLE, subject="42")
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=self._claim("email", token, email=self.EMAIL), subject="other")
        linked = self.store.account_guest(attempt=self._claim("google", token), issuer=self.GOOGLE, subject="42")
        foreign = self.store.account_guest(attempt=self._claim("apple"), issuer=self.APPLE, subject="42")
        self.assertNotEqual(owner, self.store.authenticate(foreign)["guest_id"])
        with self.assertRaises(StoreConflict):
            self.store.account_guest(attempt=self._claim("google", linked), issuer=self.GOOGLE, subject="24")
        duplicate = self.store.account_guest(attempt=self._claim("google", linked), issuer=self.GOOGLE, subject="42")
        self.assertEqual(owner, self.store.authenticate(duplicate)["guest_id"])
        self.assertEqual(["google"], self.store.linked_methods(owner))
        with self.store._connection(write=True) as db:
            self.assertEqual({"player.pause", "player.resume", "player.rewind"},
                             effective_permissions(db, self.store, owner))
            # A restored legacy primary cannot bypass the newly linked identity.
            db.execute("UPDATE guest_sessions SET token_hash = ?, expires_at = ? WHERE guest_id = ?",
                       (token_hash(token), guest["expires_at"], owner))
        with self.assertRaises(StoreForbidden):
            self.store.authenticate(token)

    def test_racing_link_attempts_have_one_owner_and_keep_both_profiles(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from server.store_errors import StoreConflict, StoreForbidden

        users = [self.store.create_guest("Same name") for _ in range(2)]
        claims = [self._claim("email", token, email=self.EMAIL) for _, token in users]
        stores = [ServerStore(self.path), ServerStore(self.path)]
        barrier = Barrier(2)

        def link(index):
            barrier.wait(timeout=10)
            try:
                return stores[index].account_guest(attempt=claims[index])
            except StoreConflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            issued = list(pool.map(link, range(2)))
        index, = [i for i, token in enumerate(issued) if token]
        winner = users[index][0]["guest_id"]
        loser, original = users[1 - index]
        self.assertEqual(winner, self.store.authenticate(issued[index])["guest_id"])
        self.assertEqual(loser["guest_id"], self.store.authenticate(original)["guest_id"])
        self.assertEqual([], self.store.linked_methods(loser["guest_id"]))
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=claims[1 - index])
        with self.store._connection() as db:
            self.assertEqual(2, db.execute("SELECT COUNT(*) FROM guest_sessions").fetchone()[0])
            self.assertEqual(1, db.execute("SELECT COUNT(*) FROM guest_account_identities").fetchone()[0])

    def test_email_budget_survives_restart_and_expires(self):
        from datetime import datetime, timedelta, timezone
        from server.account_identities import AccountRateLimited

        def reserve(store):
            store.reserve_account_attempt(action="start", client_ip="192.0.2.10", tab_id=uuid4().hex, email=self.EMAIL)

        for _ in range(5):
            reserve(self.store)
        with self.assertRaises(AccountRateLimited):
            reserve(ServerStore(self.path))
        with patch("server.account_identities._now", return_value=datetime.now(timezone.utc) + timedelta(minutes=11)):
            reserve(self.store)

    def test_administrative_revocation_and_erasure_clear_inflight_recovery(self):
        from server.game_recaps import initialize_game_recaps
        from server.game_response_times import initialize_game_response_times
        from server.replay_playlists import initialize_replay_playlists
        from server.store_errors import StoreForbidden
        from server.user_admin import _erase_account, _revoke_credentials

        credential = self.store.account_guest(attempt=self._claim("email", email=self.EMAIL))
        owner = self.store.authenticate(credential)["guest_id"]
        recovery = self._claim("email", email=self.EMAIL)
        linking = self._claim("apple", credential)
        with self.store._connection(write=True) as db:
            for setup in (initialize_profile_social, initialize_room_presence, initialize_game_recaps,
                          initialize_replay_playlists, initialize_game_response_times):
                setup(db)
            _revoke_credentials(db, owner, utc_now())
        with self.assertRaises(StoreForbidden):
            self.store.authenticate(credential)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=recovery)
        with self.assertRaises(StoreForbidden):
            self.store.account_guest(attempt=linking, issuer=self.APPLE, subject="42")
        self.assertEqual(["email"], self.store.linked_methods(owner))
        with self.store._connection(write=True) as db:
            _erase_account(db, owner, utc_now())
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM guest_account_attempts").fetchone()[0])
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM guest_extra_sessions").fetchone()[0])
        self.assertEqual([], self.store.linked_methods(owner))
        fresh = self.store.account_guest(attempt=self._claim("email", email=self.EMAIL))
        self.assertNotEqual(owner, self.store.authenticate(fresh)["guest_id"])
