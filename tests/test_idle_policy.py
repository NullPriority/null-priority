"""Persistent inactivity limits and life-cycle races in real test rooms."""

import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from server.idle_policy import enforce_idle_policy
from server.user_admin import MATCH_LIMIT_PERMISSIONS
from tests import test_server_app as rooms


CONFIG = "/api/v1/admin/configuration"


def _ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


class IdlePolicyTests(unittest.TestCase):
    setUp = rooms.ServerApplicationTests.setUp
    tearDown = rooms.ServerApplicationTests.tearDown
    restart_client = rooms.ServerApplicationTests.restart_client
    guest = rooms.ServerApplicationTests.guest
    auth = staticmethod(rooms.ServerApplicationTests.auth)
    _DECK_REVIEW_CACHE = rooms.ServerApplicationTests._DECK_REVIEW_CACHE
    _DECK_REVIEW_CACHE_LOCK = rooms.ServerApplicationTests._DECK_REVIEW_CACHE_LOCK
    _cached_deck_reviews = rooms.ServerApplicationTests._cached_deck_reviews
    create_ready_room = rooms.ServerApplicationTests.create_ready_room
    create_ready_game = rooms.ServerApplicationTests.create_ready_game

    @property
    def runtime(self):
        return self.client.app.state.runtime

    def sweep(self):
        self.client.portal.call(enforce_idle_policy, self.runtime)

    def admin(self):
        token, _ = self.guest("Operator")
        headers = self.auth(token)
        self.assertEqual(self.client.get(CONFIG, headers=headers).status_code, 403)
        actor = self.runtime.store.authenticate(token)["guest_id"]
        with self.runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("settings", "Settings", json.dumps(MATCH_LIMIT_PERMISSIONS)))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (actor, "settings"))
        return headers

    def test_configuration_is_private_persistent_strict_and_versioned(self):
        headers = self.admin()
        current = self.client.get(CONFIG, headers=headers)
        self.assertIn("no-store", current.headers["cache-control"])
        self.assertEqual(current.json(), {"lobby_idle_minutes": 60, "game_idle_minutes": 60, "revision": 0})
        edit = dict(current.json(), lobby_idle_minutes=1, game_idle_minutes=10080)
        self.assertEqual(self.client.put(CONFIG, json=edit).status_code, 403)
        for key, value in (("lobby_idle_minutes", 0), ("game_idle_minutes", 10081),
                           ("game_idle_minutes", True), ("revision", "0"), ("unknown", 1)):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.client.put(CONFIG, headers=headers, json={**edit, key: value}).status_code, 422)
        saved = self.client.put(CONFIG, headers=headers, json=edit)
        self.assertEqual(saved.json(), dict(edit, revision=1))
        self.assertEqual(self.client.put(CONFIG, headers=headers, json=current.json()).status_code, 409)
        self.restart_client()
        self.assertEqual(self.client.get(CONFIG, headers=headers).json(), saved.json())
        with self.runtime.store._connection(write=True) as db:
            db.execute("DELETE FROM access_grants WHERE role_id='settings'")
        self.assertEqual(self.client.put(CONFIG, headers=headers, json=saved.json()).status_code, 403)

    def test_lobby_setup_counts_but_a_watching_tab_and_spectators_do_not(self):
        headers = self.admin()
        store = self.runtime.store
        host = store.authenticate(headers["Authorization"].split()[1])["guest_id"]
        watcher = store.authenticate(self.guest("Watcher")[0])["guest_id"]
        before = self.client.get(CONFIG, headers=headers).json()
        saved = self.client.put(CONFIG, headers=headers, json=dict(before, lobby_idle_minutes=10))
        self.assertEqual(saved.status_code, 200)
        stale, code = store.create_room(host, seed=11, player_count=2, visibility="public")
        changed, _ = store.create_room(host, seed=11, player_count=2, visibility="public")
        stale, changed = stale["room_id"], changed["room_id"]
        with store._connection(write=True) as db:
            db.execute("UPDATE rooms SET updated_at=?", (_ago(11),))
            db.execute("UPDATE room_lobby_leases SET expires_at=?", (_ago(-0.5),))
        store.join_spectator(watcher, invite_code=code)
        store.leave_room(stale, watcher)
        self.assertEqual(store.room(stale, host)["status"], "open")
        store.set_table_map(changed, host, "random")
        self.sweep()
        self.assertEqual(store.room(changed, host)["status"], "open")
        self.assertEqual(store.room(stale, host)["status"], "closed")
        with store._connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM room_lobby_leases WHERE room_id=?", (stale,)).fetchone())
        self.sweep()
        self.assertEqual(store.room(stale, host)["status"], "closed")

    def test_installation_gives_existing_lobbies_one_interval_without_touching_their_history(self):
        from server import site_controls
        from server.lobby_lifecycle import close_expired_lobbies

        store = self.runtime.store
        host = store.authenticate(self.guest("Before upgrade")[0])["guest_id"]
        row, _ = store.create_room(host, seed=57)
        room = row["room_id"]
        old = _ago(125)
        with store._connection(write=True) as db:
            db.execute("UPDATE rooms SET created_at=?, updated_at=? WHERE room_id=?", (old, old, room))
            db.execute("UPDATE room_lobby_leases SET expires_at=? WHERE room_id=?", (_ago(-90), room))
            db.execute("DROP TABLE idle_policy")
            close_expired_lobbies(db, datetime.now(timezone.utc))
            site_controls.initialize(db)
            activated = datetime.fromisoformat(db.execute("SELECT activated_at FROM idle_policy").fetchone()[0])
            site_controls.initialize(db)
            close_expired_lobbies(db, activated + timedelta(minutes=59))
            state = db.execute("SELECT status, updated_at FROM rooms WHERE room_id=?", (room,)).fetchone()
            self.assertEqual(tuple(state), ("open", old))
            close_expired_lobbies(db, activated + timedelta(minutes=60))
            self.assertEqual(db.execute("SELECT status FROM rooms WHERE room_id=?", (room,)).fetchone()[0], "closed")

    def test_cold_actor_pauses_before_pilots_restore_and_resumes_same_choice(self):
        game, seats, _ = self.create_ready_game(2)
        url = "/api/v1/games/" + game
        auth = self.auth(seats[0])

        def packet():
            return self.client.get(url + "/state?full=true", headers=auth).json()["packet"]

        before = packet()
        self.restart_client()
        store = self.runtime.store
        with store._connection(write=True) as db:
            db.execute("UPDATE games SET updated_at=? WHERE game_id=?", (_ago(61), game))
        restored = []

        async def observe(_runtime, actor):
            restored.append((await actor.inspect())["status"])

        with patch("server.app.attach_local_ai_runner", side_effect=observe):
            self.sweep()
        self.assertEqual(restored, ["paused"])
        saved = store.game_row(game)
        self.sweep()
        self.assertEqual(store.game_row(game), saved)
        self.assertEqual(saved["state_revision"], before["view_revision"])
        self.assertIn("60 minutes", self.client.get(url, headers=auth).json()["game"]["pause_reason"]["label"])
        self.restart_client()
        self.assertEqual(self.client.get(url, headers=auth).json()["game"]["status"], "paused")
        self.assertEqual(self.client.post(url + "/resume", headers=auth, json={}).status_code, 200)
        self.sweep()
        self.assertEqual(self.runtime.store.game_row(game)["status"], "active")
        self.assertEqual(packet()["decision"]["id"], before["decision"]["id"])

    def test_a_move_or_configuration_change_wins_at_pause_admission(self):
        game, seats, _ = self.create_ready_game(2)
        url = "/api/v1/games/" + game
        auth = self.auth(seats[0])
        runtime = self.runtime
        actor = runtime.manager.get(game)
        pause = actor.pause
        admin = self.admin()
        initial = self.client.get(CONFIG, headers=admin).json()
        packet = self.client.get(url + "/state?full=true", headers=auth).json()["packet"]
        decision = packet["decision"]

        def play():
            return self.client.post(url + "/commands", headers=auth, json={
                "protocol_version": "3.0", "game_id": game, "command_id": "keep-at-idle-limit",
                "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": {},
            }).json()["receipt"]["ok"]

        def change():
            return self.client.put(CONFIG, headers=admin, json=dict(initial, game_idle_minutes=65)).status_code == 200

        for operation in (change, play):
            with self.subTest(operation=operation.__name__):
                with runtime.store._connection(write=True) as db:
                    db.execute("UPDATE games SET updated_at=? WHERE game_id=?", (_ago(70), game))
                results = []

                async def delayed(*args, **kwargs):
                    results.append(await asyncio.to_thread(operation))
                    return await pause(*args, **kwargs)

                with patch.object(actor, "pause", side_effect=delayed):
                    self.sweep()
                self.assertEqual(results, [True])
                self.assertEqual(runtime.store.game_row(game)["status"], "active")
        self.sweep()
        self.assertEqual(runtime.store.game_row(game)["status"], "active")
