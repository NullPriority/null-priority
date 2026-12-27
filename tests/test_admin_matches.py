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
            response = stream.receive_json()
            self.assertEqual(("terminal", "game_access_lost"), (response["type"], response["code"]))
            self.assertEqual({"type", "code", "message"}, set(response))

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

    def _operator_call(self, suffix="", *, bearer=None, method="GET", extra=(), body=None,
                       client="127.0.0.1", host=b"127.0.0.1:8000", server="127.0.0.1", scheme="http", proxy=False):
        """Synthetic ASGI peer on the fixture's actor loop. No sockets or cookies."""
        import json
        from types import SimpleNamespace

        path, _, query = ("/api/v1/operator/matches" + suffix).partition("?")
        headers = [(b"host", host)]
        if bearer is not None:
            headers.append((b"authorization", b"Bearer " + bearer.encode("ascii")))
        if body is not None:
            headers.extend([(b"content-length", str(len(body)).encode("ascii")), (b"content-type", b"application/json")])
        headers.extend(extra)
        scope = {
            "type": "http", "http_version": "1.1", "method": method, "scheme": scheme,
            "path": path, "raw_path": path.encode("ascii"), "query_string": query.encode("ascii"),
            "headers": headers, "client": (client, 40000), "server": (server, 8000),
            "root_path": "", "asgi": {"version": "3.0", "spec_version": "2.3"}, "state": {},
        }
        messages = []

        async def receive():
            return {"type": "http.request", "body": body or b"", "more_body": False}

        async def send(message):
            messages.append(message)

        async def dispatch():
            from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
            app = ProxyHeadersMiddleware(self.client.app) if proxy else self.client.app
            await app(scope, receive, send)

        self.client.portal.call(dispatch)
        start = messages[0]
        payload = b"".join(message.get("body", b"") for message in messages[1:])
        return SimpleNamespace(status=start["status"], headers=dict(start["headers"]), data=json.loads(payload))

    def _operator_fixture(self):
        from hashlib import sha256
        import secrets
        from unittest.mock import patch

        key = secrets.token_hex(32)
        self.enterContext(patch.dict("os.environ", MTG_MATCH_OPERATOR_SHA256=sha256(key.encode("ascii")).hexdigest()))
        return key

    def test_match_operator_accepts_only_direct_local_service_credentials(self):
        from unittest.mock import patch

        key = self._operator_fixture()
        for bad in ("", "invalid", "A" * 64):
            with patch.dict("os.environ", MTG_MATCH_OPERATOR_SHA256=bad):
                self.assertEqual(404, self._operator_call(bearer=key).status)
        for bad in (None, "", "0" * 64, "a" * 63, "A" * 64):
            self.assertEqual(401, self._operator_call(bearer=bad).status)
        for options in ({"client": "192.0.2.1"}, {"client": "::1"}, {"server": "0.0.0.0"},
                        {"scheme": "https"}, {"host": b"localhost:8000"}, {"host": b"127.0.0.1:1234"}):
            self.assertEqual(403, self._operator_call(bearer=key, **options).status)
        for name in (b"origin", b"cookie", b"x-commander-tab", b"x-csrf-token", b"forwarded", b"via",
                     b"x-forwarded-for", b"cf-connecting-ip", b"x-real-ip", b"true-client-ip",
                     b"proxy-authorization", b"sec-fetch-site", b"referer", b"host", b"authorization"):
            denied = self._operator_call(bearer=key, extra=((name, b""),))
            self.assertEqual(403, denied.status, name)
            self.assertIn(b"no-store", denied.headers[b"cache-control"])
        # Preserve normal HTTPS and client-IP handling on all ordinary routes.
        # Only the service identity requires a raw request without forwarding hints.
        for name, value in ((b"x-forwarded-for", b"127.0.0.1"), (b"x-forwarded-proto", b"http")):
            result = self._operator_call(bearer=key, extra=((name, value),), proxy=True)
            self.assertEqual(403, result.status)
        self.assertEqual(200, self._operator_call(bearer=key, proxy=True).status)
        for suffix in ("?token=synthetic", "?since=invalid", "/abcdefgh/spectate?since=a&since=b"):
            self.assertEqual(403, self._operator_call(suffix, bearer=key).status)
        self.assertEqual(422, self._operator_call(bearer=key, body=b"{}").status)
        for body in (None, b'{"reason":"test"}', b'[]', b"null"):
            self.assertEqual(422, self._operator_call("/abcdefgh/stop", method="POST", body=body, bearer=key).status)
        self.assertEqual(200, self._operator_call(bearer=key).status)
        guest, _ = self.guest("Unprivileged guest")
        self.assertEqual(401, self._operator_call(bearer=guest).status)
        for path in ("/api/v1/me", "/api/v1/admin", "/api/v1/admin/matches"):
            self.assertEqual(401, self.client.get(path, headers=self.auth(key)).status_code)

    def test_match_operator_rechecks_admission_and_uses_ordinary_lifecycle(self):
        import sqlite3
        from unittest.mock import patch
        from server import match_operator

        game_id, _, _ = self.create_ready_game(2)
        runtime = self.client.app.state.runtime
        actor = runtime.manager.get(game_id)
        key = self._operator_fixture()

        def action(name):
            return self._operator_call(f"/{game_id}/{name}", method="POST", body=b"{}", bearer=key)

        with patch.object(match_operator, "_audit", side_effect=sqlite3.OperationalError("synthetic")):
            self.assertEqual(503, action("stop").status)
        self.assertEqual("active", runtime.store.game_row(game_id)["status"])
        pause = actor.pause

        async def revoke_while_queued(*args, **kwargs):
            with patch.dict("os.environ", MTG_MATCH_OPERATOR_SHA256=""):
                return await pause(*args, **kwargs)

        with patch.object(actor, "pause", side_effect=revoke_while_queued):
            self.assertEqual(404, action("stop").status)
        self.assertEqual("active", runtime.store.game_row(game_id)["status"])
        self.assertEqual({"game": {"game_id": game_id, "status": "paused"}}, action("stop").data)
        with patch.object(runtime.rewinds, "pending", return_value=True):
            self.assertEqual(409, action("resume").status)
        with runtime.store._connection(write=True) as db:
            db.execute("UPDATE site_controls SET frozen=1")
        self.assertEqual(409, action("resume").status)
        self.assertEqual("paused", runtime.store.game_row(game_id)["status"])
        with runtime.store._connection(write=True) as db:
            db.execute("UPDATE site_controls SET frozen=0")
        self.assertEqual({"game": {"game_id": game_id, "status": "active"}}, action("resume").data)
        self.assertEqual({"game": {"game_id": game_id, "status": "aborted"}}, action("abandon").data)
        self.assertEqual(409, action("resume").status)
        self.assertEqual("aborted", runtime.store.game_row(game_id)["status"])

    def test_match_operator_uses_public_preview_and_bounded_identity_only_audit(self):
        import json
        from unittest.mock import patch
        from server import match_operator

        game_id, _, _ = self.create_ready_game(2, visibility="invite")
        store = self.client.app.state.runtime.store
        key = self._operator_fixture()
        path = "/" + game_id
        with store._connection() as db:
            members = db.execute("SELECT COUNT(*) FROM room_members").fetchone()[0]
            guests = db.execute("SELECT COUNT(*) FROM guest_sessions").fetchone()[0]
        with patch.object(match_operator, "_AUDIT_LIMIT", 3):
            listing = self._operator_call(bearer=key)
            self.assertEqual(game_id, listing.data["games"][0]["game_id"])
            detail = self._operator_call(path, bearer=key)
            self.assertEqual(["match.abandon", "match.pause", "match.resume"], detail.data["permissions"])
            self.assertTrue(detail.data["game"]["can_spectate"])
            preview = self._operator_call(path + "/spectate", bearer=key)
            self.assertEqual(200, preview.status)
            self.assertEqual(b"private, no-store", preview.headers[b"cache-control"])
            packet = preview.data["packet"]
            self.assertEqual(("spectator", "full", None), (packet["principal"], packet["mode"], packet["decision"]))
            for player in packet["state"]["players"].values():
                self.assertNotIn("hand", player)
                self.assertNotIn("known_top", player)
            again = self._operator_call(path + "/spectate?since=" + preview.data["snapshot_id"], bearer=key)
            self.assertTrue(again.data["unchanged"])
            self.assertNotIn("packet", again.data)
            for game in (listing.data["games"][0], detail.data["game"], preview.data["game"], again.data["game"]):
                self.assertNotIn("online_window_seconds", game)
                self.assertEqual(["A", "B"], [row["seat"] for row in game["participants"]])
                for row in game["participants"]:
                    self.assertNotIn("online", row)
                    self.assertEqual("player", row["kind"])
                    self.assertNotIn("guest_id", row)
        with store._connection() as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM match_operator_events ORDER BY event_id")]
            self.assertEqual(3, len(rows))
            self.assertTrue(all(row["actor"] == "Codex" and row["game_id"] == game_id for row in rows))
            self.assertTrue(all(row["response_status"] == 200 for row in rows))
            self.assertTrue(key not in json.dumps(rows))
            self.assertTrue("Player A" not in json.dumps(rows))
            self.assertEqual(members, db.execute("SELECT COUNT(*) FROM room_members").fetchone()[0])
            self.assertEqual(guests, db.execute("SELECT COUNT(*) FROM guest_sessions").fetchone()[0])
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM access_grants").fetchone()[0])

    def test_local_match_operator_log_drops_paths_and_queries(self):
        from logging import INFO, LogRecord
        from server.__main__ import _CredentialAccessFilter

        for suffix in ("", "/matches", "/matches/invalid", "/matches/invalid/stop"):
            target = "/api/v1/operator" + suffix + "?unexpected=private"
            row = LogRecord("access", INFO, "", 0, "%s %s %s %s %s",
                            ("peer", "GET", target, "HTTP/1.1", 403), None)
            self.assertTrue(_CredentialAccessFilter().filter(row))
            self.assertEqual("/api/v1/operator/[redacted]", row.args[2])
