"""Exercise rollback across record persistence and the room transaction."""
import json
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from server.store_errors import StoreConflict
from tests import test_server_app as rooms


class MultiplayerStartRecoveryTests(unittest.TestCase):
    setUp = rooms.ServerApplicationTests.setUp
    tearDown = rooms.ServerApplicationTests.tearDown
    guest = rooms.ServerApplicationTests.guest
    auth = staticmethod(rooms.ServerApplicationTests.auth)
    _DECK_REVIEW_CACHE = rooms.ServerApplicationTests._DECK_REVIEW_CACHE
    _DECK_REVIEW_CACHE_LOCK = rooms.ServerApplicationTests._DECK_REVIEW_CACHE_LOCK
    _cached_deck_reviews = rooms.ServerApplicationTests._cached_deck_reviews
    create_ready_room = rooms.ServerApplicationTests.create_ready_room

    def test_four_seat_post_write_rollback_retry_and_private_replay(self):
        room, tokens = self.create_ready_room(4)
        runtime = self.client.app.state.runtime
        store = runtime.store
        connect = store._connection
        owner = store.authenticate(tokens[0])["guest_id"]
        roster = store.start_spec(room, owner).roster
        root = self.settings.game_root
        existing = set(root.iterdir()) if root.exists() else set()
        failed = []

        @contextmanager
        def fail_before_commit(**kwargs):
            with connect(**kwargs) as db:
                yield db
                if kwargs.get("write"):
                    row = db.execute(
                        "SELECT game_id FROM rooms WHERE room_id = ? AND status = 'active'",
                        (room,),
                    ).fetchone()
                    if row:
                        game = row["game_id"]
                        self.assertIsNotNone(db.execute(
                            "SELECT 1 FROM games WHERE game_id = ?", (game,)
                        ).fetchone())
                        directory = root / game
                        self.assertNotIn(directory, existing)
                        self.assertTrue((directory / "manifest.json").is_file())
                        failed.append(game)
                        raise StoreConflict("Injected failure before room commit")

        def start():
            return self.client.post(
                f"/api/v1/rooms/{room}/start", headers=self.auth(tokens[0]),
                json={"first_player": "A"},
            )

        with patch.object(store, "_connection", new=fail_before_commit):
            response = start()
        self.assertEqual(409, response.status_code, response.text)
        self.assertEqual(1, len(failed))
        self.assertEqual(roster, store.start_spec(room, owner).roster)
        with connect() as db:
            self.assertIsNone(db.execute(
                "SELECT game_id FROM games WHERE room_id = ?", (room,)
            ).fetchone())
        for token in tokens:
            denied = self.client.get(
                f"/api/v1/games/{failed[0]}/state?full=true", headers=self.auth(token),
            )
            self.assertIn(denied.status_code, (403, 404))
        orphan = root / failed[0]
        with self.subTest(stage="physical rollback"):
            for name in ("manifest.json", "checkpoint.json", "commands.jsonl"):
                self.assertFalse((orphan / name).exists(), name)

        response = start()
        self.assertEqual(200, response.status_code, response.text)
        game = response.json()["game_id"]
        base = f"/api/v1/games/{game}"

        def views(revision):
            packets = {}
            for seat, token in zip("ABCD", tokens, strict=True):
                response = self.client.get(base + "/state?full=true", headers=self.auth(token))
                self.assertEqual(200, response.status_code, response.text)
                packet = response.json()["packet"]
                self.assertEqual(f"pilot:{seat}", packet["principal"])
                self.assertEqual(revision, packet["view_revision"])
                players = packet["state"]["players"]
                self.assertEqual(set("ABCD"), set(players))
                self.assertEqual({seat}, {s for s in players if "hand" in players[s]})
                packets[seat] = packet
            return packets

        initial = views(0)
        decision = initial["A"]["decision"]
        envelope = {
            "protocol_version": "3.0", "game_id": game, "command_id": "keep-after-retry",
            "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
            "expected_view_revision": 0, "choices": {},
        }
        for duplicate in (False, True):
            reply = self.client.post(base + "/commands", headers=self.auth(tokens[0]), json=envelope)
            self.assertEqual(200, reply.status_code, reply.text)
            receipt = reply.json()["receipt"]
            self.assertTrue(receipt["ok"])
            self.assertEqual(duplicate, receipt.get("replayed", False))
            current = views(1)
            for seat in current:
                self.assertEqual(initial[seat]["state"]["players"][seat]["hand"],
                                 current[seat]["state"]["players"][seat]["hand"])
        directory = root / game
        lines = (directory / "commands.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(["keep-after-retry"], [json.loads(line)["client_command_id"] for line in lines])
        database = rooms.CardDatabase(rooms.DB_PATH)
        try:
            self.assertTrue(rooms.replay_record(directory, database, verify=True)["ok"])
        finally:
            database.close()
