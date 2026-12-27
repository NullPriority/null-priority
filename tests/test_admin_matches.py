"""Administration exposes one public board without a seat or a game write."""

import unittest
from unittest.mock import patch

from server.app import COOKIE_NAME
from server.store import utc_now
from tests import test_server_app as rooms


class AdminMatchTests(unittest.TestCase):
    setUp = rooms.ServerApplicationTests.setUp
    tearDown = rooms.ServerApplicationTests.tearDown
    restart_client = rooms.ServerApplicationTests.restart_client
    guest = rooms.ServerApplicationTests.guest
    auth = staticmethod(rooms.ServerApplicationTests.auth)
    set_existing_cookie = rooms.ServerApplicationTests.set_existing_cookie
    _DECK_REVIEW_CACHE = rooms.ServerApplicationTests._DECK_REVIEW_CACHE
    _DECK_REVIEW_CACHE_LOCK = rooms.ServerApplicationTests._DECK_REVIEW_CACHE_LOCK
    _cached_deck_reviews = rooms.ServerApplicationTests._cached_deck_reviews
    create_ready_room = rooms.ServerApplicationTests.create_ready_room
    create_ready_game = rooms.ServerApplicationTests.create_ready_game

    def _match_dashboard_viewer(self):
        token, _ = self.guest("Dashboard observer")
        store = self.client.app.state.runtime.store
        viewer = store.authenticate(token)["guest_id"]
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)",
                       ("dashboard-reader", "Dashboard", '["admin.manage_roles","account.read"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (viewer, "dashboard-reader"))
        return viewer, self.auth(token)

    def test_admin_match_preview_is_public_read_only_and_revocable(self):
        game_id, tokens, room_id = self.create_ready_game(2, visibility="invite")
        viewer, headers = self._match_dashboard_viewer()
        runtime = self.client.app.state.runtime
        actor = runtime.manager.get(game_id)
        store = runtime.store
        path = "/api/v1/admin/matches/" + game_id
        preview = path + "/spectate"
        game_path = "/api/v1/games/" + game_id
        self.assertEqual(403, self.client.get(preview, headers=self.auth(tokens[0])).status_code)
        self.assertEqual(403, self.client.get(game_path + "/state?full=true", headers=headers).status_code)
        self.assertEqual(403, self.client.post(game_path + "/stop", headers=headers, json={}).status_code)
        self.assertEqual(403, self.client.post(game_path + "/commands", headers=headers, json={}).status_code)
        self.assertEqual(403, self.client.post(game_path + "/rewind/vote", headers=headers, json={
            "approve": True, "proposal_id": "a" * 32,
        }).status_code)
        with self.client.websocket_connect(game_path + "/stream", headers={
            **headers, "origin": "http://testserver",
        }) as stream:
            self.assertEqual("game_access_lost", stream.receive_json()["type"])

        def footprint():
            with store._connection() as db:
                return (
                    tuple(db.execute("SELECT status, state_revision, updated_at FROM games WHERE game_id=?", (game_id,)).fetchone()),
                    tuple(db.execute("SELECT last_seen FROM dashboard_activity WHERE guest_id=?", (viewer,)).fetchone()),
                    tuple(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in (
                        "room_members", "room_player_presence", "game_spectator_requests", "game_spectator_shares",
                    )),
                    frozenset(actor.service.session.cursors),
                    len(actor.service.session.commands), len(actor.service.session.decisions),
                )

        before = footprint()
        detail = self.client.get(path, headers=headers).json()
        self.assertEqual([], detail["permissions"])
        self.assertTrue(detail["game"]["can_spectate"])
        with patch.object(runtime.turn_clocks, "observe", side_effect=AssertionError("Clock changed")):
            response = self.client.get(preview, headers=headers)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("private, no-store", response.headers["cache-control"])
        payload = response.json()
        packet = payload["packet"]
        self.assertEqual(("full", "spectator", None), (packet["mode"], packet["principal"], packet["decision"]))
        self.assertEqual(detail["game"]["state_revision"], packet["view_revision"])
        self.assertEqual({"A", "B"}, set(packet["state"]["players"]))
        for player in packet["state"]["players"].values():
            self.assertGreater(player["hand_n"], 0)
            self.assertNotIn("hand", player)
            self.assertNotIn("known_top", player)
        for secret in ("guest_id", "record_path", "capability", "pending_principals", "events", "history",
                       "known_hand", "pause_reason", "room_id", "provider_id", "deck_id"):
            self.assertNotIn(f'"{secret}"', response.text)
        self.assertNotIn(viewer, response.text)
        self.assertNotIn(room_id, response.text)
        with patch.object(actor, "capture_delayed_spectator", side_effect=AssertionError("Redundant capture")):
            same = self.client.get(preview, headers=headers, params={"since": payload["snapshot_id"]}).json()
            self.assertTrue(same["unchanged"])
            self.assertNotIn("packet", same)
        self.assertEqual(before, footprint())
        self.assertEqual(403, self.client.get(game_path + "/state?full=true", headers=headers).status_code)

        original = actor.capture_delayed_spectator

        async def revoke_during_projection():
            capture = await original()
            with store._connection(write=True) as db:
                db.execute("UPDATE access_roles SET permissions_json=? WHERE role_id='dashboard-reader'",
                           ('["admin.manage_roles"]',))
            return capture

        with patch.object(actor, "capture_delayed_spectator", side_effect=revoke_during_projection):
            denied = self.client.get(preview, headers=headers)
        self.assertEqual(403, denied.status_code)
        self.assertNotIn("packet", denied.json())
        self.assertIn("no-store", denied.headers["cache-control"])
        self.assertEqual(403, self.client.get(preview, headers=headers, params={"since": payload["snapshot_id"]}).status_code)
        self.assertEqual(403, self.client.get(path, headers=headers).status_code)

    def test_admin_matches_preserve_departed_tutorial_seats_and_classify_practice(self):
        game_id, tokens, room_id = self.create_ready_game(2, visibility="invite")
        _, headers = self._match_dashboard_viewer()
        store = self.client.app.state.runtime.store
        host, opponent = (store.authenticate(token)["guest_id"] for token in tokens)
        with store._connection(write=True) as db:
            db.execute("""
                INSERT INTO practice_setups(setup_id,owner_guest_id,name,source_deck_id,definition_json,
                    catalog_hash,seed,first_player,opponent_recipe,created_at)
                SELECT 'setup', ?, 'Private deck name', deck_id, '{}', 'fixture', 1, 'A', 'meridian-duel-v2', ?
                FROM room_seats WHERE room_id=? AND seat='A'
            """, (host, utc_now(), room_id))
            db.execute("""INSERT INTO practice_rooms(room_id,setup_id,owner_guest_id,opponent_guest_id)
                          VALUES (?, 'setup', ?, ?)""", (room_id, host, opponent))
            db.execute("UPDATE guest_sessions SET is_system_account=1,revoked_at=? WHERE guest_id=?", (utc_now(), opponent))
            db.execute("INSERT INTO game_room_departures(game_id, guest_id) VALUES (?, ?)", (game_id, host))
            db.execute("DELETE FROM room_members WHERE room_id=?", (room_id,))
        path = "/api/v1/admin/matches"
        response = self.client.get(path, headers=headers)
        self.assertEqual("private, no-store", response.headers["cache-control"])
        game = response.json()["games"][0]
        self.assertEqual(("tutorial", "Duel"), (game["kind"], game["topic"]))
        self.assertEqual(("A", "Player A", "guest", True, True), tuple(
            game["participants"][0][key] for key in ("seat", "name", "kind", "host", "departed")))
        self.assertEqual("system", game["participants"][1]["kind"])
        self.assertIsNone(game["participants"][1]["online"])
        self.assertNotIn("Private deck name", response.text)
        self.assertTrue(game["created_at"] and game["updated_at"])
        for recipe, kind, topic in (("academy-types-v1", "tutorial", "Permanent types"), ("passing-v1", "practice", None)):
            with store._connection(write=True) as db:
                db.execute("UPDATE practice_setups SET opponent_recipe=?", (recipe,))
            detail = self.client.get(path + "/" + game_id, headers=headers).json()["game"]
            self.assertEqual((kind, topic), (detail["kind"], detail["topic"]))

    def test_admin_match_preview_reads_cold_records_without_starting_an_actor(self):
        game_id, tokens, room_id = self.create_ready_game(2)
        _, headers = self._match_dashboard_viewer()
        path = "/api/v1/admin/matches/" + game_id + "/spectate"
        original = self.client.get(path, headers=headers).json()
        for status in ("active", "paused"):
            if status == "paused":
                stopped = self.client.post(f"/api/v1/games/{game_id}/stop", headers=self.auth(tokens[0]),
                                           json={"reason": "Private table break"})
                self.assertEqual(200, stopped.status_code, stopped.text)
            self.restart_client()
            runtime = self.client.app.state.runtime
            self.assertIsNone(runtime._game_actor(game_id))
            directory = runtime.records.game_directory(game_id)
            before = {file: file.stat().st_mtime_ns for file in directory.rglob("*")}
            with (
                patch.object(runtime, "actor", side_effect=AssertionError("Loaded a live actor")),
                patch.object(runtime.records, "load", side_effect=AssertionError("Used a repairing loader")),
                patch.object(runtime.store, "update_game_state", side_effect=AssertionError("Changed game index")),
            ):
                response = self.client.get(path, headers=headers)
            self.assertEqual(200, response.status_code, response.text)
            self.assertEqual(status, response.json()["game"]["status"])
            self.assertEqual(original["packet"], response.json()["packet"])
            self.assertNotIn("Private table break", response.text)
            self.assertIsNone(runtime._game_actor(game_id))
            self.assertEqual(before, {file: file.stat().st_mtime_ns for file in directory.rglob("*")})
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO room_spectator_delay VALUES (?, 10)", (room_id,))
        self.assertEqual(409, self.client.get(path, headers=headers).status_code)
        with runtime.store._connection(write=True) as db:
            db.execute("DELETE FROM room_spectator_delay WHERE room_id=?", (room_id,))
        with patch("server.admin_matches.verify_record_integrity", return_value={"ok": False}):
            self.assertEqual(409, self.client.get(path, headers=headers).status_code)
        self.assertIsNone(runtime._game_actor(game_id))

    def test_admin_match_public_card_preview_omits_hidden_identity_and_record_fields(self):
        from server.admin_matches import _card

        fields = {"id": "secret", "printing": {"scryfall_id": "secret"}, "cid": "12345678",
                  "n": "Public creature", "p": 2, "q": 1, "tap": 1, "activation_rows": ["secret"]}
        self.assertEqual({"n": "?", "fd": 1, "tap": 1}, _card({**fields, "fd": 1}, {}))
        self.assertEqual({"n": "Public creature", "cid": "12345678", "p": 2, "q": 1, "tap": 1, "t": "Creature"},
                         _card(fields, {"12345678": {"t": "Creature", "o": "secret"}}))

    def test_moderating_a_single_match_confers_no_access_to_the_public_board(self):
        game_id, _, _ = self.create_ready_game(2, visibility="invite")
        token, _ = self.guest("Scoped moderator")
        store = self.client.app.state.runtime.store
        guest = store.authenticate(token)["guest_id"]
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("pause", "Pause only", '["match.pause"]'))
            db.execute("INSERT INTO access_grants VALUES (?,?,?)", (guest, "pause", game_id))
        path = "/api/v1/admin/matches/" + game_id
        response = self.client.get(path, headers=self.auth(token))
        self.assertEqual(200, response.status_code)
        self.assertEqual({"game_id", "status"}, set(response.json()["game"]))
        self.assertEqual(403, self.client.get(path + "/spectate", headers=self.auth(token)).status_code)
