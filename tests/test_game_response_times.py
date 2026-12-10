"""Private timing persistence, authorization, and normal Game Record replay."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from common import DB_PATH
from quorune import CardDatabase
from quorune.game_response_time import GameResponseTime, GameResponseWindowClock
from quorune.record import replay_record
from server import ServerSettings, create_app
from server.game_response_times import (
    GameResponseTimes, initialize_game_response_times, response_time_breakdown, response_time_games,
)
from server.store import ServerStore


class ResponseWindowStreamTests(unittest.TestCase):
    def test_stream_timing_belongs_to_the_current_decision_and_sending_tab(self):
        now = 100
        clock = GameResponseWindowClock(lambda: now)
        session = SimpleNamespace(
            state=SimpleNamespace(pending_decision=SimpleNamespace(decision_id="first"), turn_sequence=1),
            engine=SimpleNamespace(permissions=SimpleNamespace(pending_capabilities=lambda: [
                SimpleNamespace(role="pilot", principal="pilot:A", actor="A", allowed_actions=("pass",)),
            ])),
        )
        clock.refresh(session, active=True, origin="decision")
        now = 150
        clock.mark_stream_send("pilot:A", "first", "tab-one")
        now = 170
        clock.mark_stream_send("pilot:A", "first", "tab-two")
        now = 190
        clock.refresh(session, active=True, origin="decision")
        clock.mark_stream_send("pilot:A", "first", "tab-one")
        self.assertEqual(150, clock.receive("pilot:A", "first", 200, 3, tab_id="tab-one").stream_sent_at_ns)
        self.assertEqual(170, clock.receive("pilot:A", "first", 200, 3, tab_id="tab-two").stream_sent_at_ns)
        self.assertIsNone(clock.receive("pilot:A", "first", 140, 3, tab_id="tab-one").stream_sent_at_ns)
        self.assertIsNone(clock.receive("pilot:A", "first", 200, 3, tab_id="other").stream_sent_at_ns)

        session.state.pending_decision.decision_id = "next"
        clock.refresh(session, active=True, origin="decision")
        clock.mark_stream_send("pilot:A", "first", "tab-one")
        self.assertIsNone(clock.receive("pilot:A", "next", 200, 4, tab_id="tab-one").stream_sent_at_ns)

    def test_stream_stages_exclude_observations_started_before_the_decision(self):
        now = 100_000_000
        clock = GameResponseWindowClock(lambda: now)
        session = SimpleNamespace(
            state=SimpleNamespace(pending_decision=SimpleNamespace(decision_id="first"), turn_sequence=1),
            engine=SimpleNamespace(permissions=SimpleNamespace(pending_capabilities=lambda: [
                SimpleNamespace(role="pilot", principal="pilot:A", actor="A", allowed_actions=("pass",)),
            ])),
        )
        clock.refresh(session, active=True, origin="decision")
        now = 150_000_000
        clock.mark_stream_send("pilot:A", "first", "normal", started_at_ns=110_000_000, actor_observation_ns=30_000_000)
        clock.mark_stream_send("pilot:A", "first", "early", started_at_ns=95_000_000, actor_observation_ns=45_000_000)
        clock.mark_stream_send("pilot:A", "first", "invalid", started_at_ns=110_000_000, actor_observation_ns=45_000_000)
        receive = lambda tab: clock.receive("pilot:A", "first", 165_000_000, 3, tab_id=tab).stream_timing_ms()
        self.assertEqual({"server_to_stream_ms": 50, "stream_schedule_ms": 10,
                          "stream_observation_ms": 30, "stream_preparation_ms": 10}, receive("normal"))
        self.assertEqual({"server_to_stream_ms": 50}, receive("early"))
        self.assertEqual({"server_to_stream_ms": 50}, receive("invalid"))
        self.assertEqual({}, receive("unmatched"))


class ResponseTimeStorageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.store = ServerStore(root / "server.sqlite3")
        self.owner, _ = self.store.create_guest("Timing owner")
        with self.store._connection(write=True) as connection:
            initialize_game_response_times(connection)
            initialize_game_response_times(connection)

    def index_game(self, game_id, revision):
        room, _ = self.store.create_room(self.owner["guest_id"], seed=1, player_count=2)
        with self.store._connection(write=True) as connection:
            connection.execute("""
                INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)
                VALUES (?, ?, 'complete', 'fixture', ?, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')
            """, (game_id, room["room_id"], revision))

    async def test_paged_turns_and_already_saved_games_keep_only_captured_samples(self):
        game_id, prior_game = "a" * 32, "b" * 32
        self.index_game(game_id, 25)
        self.index_game(prior_game, 2)
        writer = GameResponseTimes(self.store)
        owner = self.owner["guest_id"]
        for turn in range(19):
            writer.observe(owner, GameResponseTime(game_id, "A", turn + 1, turn + 1, turn, "pass", turn * 100, "decision"))
        writer.observe(owner, GameResponseTime(game_id, "A", 19, 19, 18, "pass", 9_999, "recovered"))
        writer.observe(owner, GameResponseTime(game_id, "A", 20, 26, 19, "pass", 17, "decision"))
        writer.observe(owner, GameResponseTime(game_id, "B", 21, 21, 19, "pass", 17, "decision"))
        await writer.close()

        self.assertEqual({game_id: 19, prior_game: 0}, {
            game["id"]: game["sampled_actions"] for game in response_time_games(self.store, owner)
        })
        newest = response_time_breakdown(self.store, owner, game_id)
        self.assertEqual(list(range(18, 2, -1)), [row["turn"] for row in newest["turns"]])
        self.assertEqual([{
            "action": "pass", "count": 1, "total_ms": 1800, "longest_ms": 1800, "resumed": 0, "recovered": 0,
        }], newest["turns"][0]["actions"])
        older = response_time_breakdown(self.store, owner, game_id, before_turn=newest["next_before_turn"])
        self.assertEqual([2, 1, 0], [row["turn"] for row in older["turns"]])
        self.assertIsNone(older["next_before_turn"])
        self.assertEqual({"turns": [], "next_before_turn": None}, response_time_breakdown(self.store, owner, prior_game))

    async def test_queued_response_cannot_be_reassigned_to_replacement_seat_owner(self):
        game_id = "c" * 32
        self.index_game(game_id, 4)
        replacement, _ = self.store.create_guest("Replacement fixture")
        writer = GameResponseTimes(self.store)
        writer.observe(self.owner["guest_id"], GameResponseTime(game_id, "A", 1, 1, 1, "pass", 950, "decision"))
        with self.store._connection(write=True) as connection:
            connection.execute("""
                UPDATE room_seats SET guest_id=? WHERE seat='A'
                  AND room_id=(SELECT room_id FROM games WHERE game_id=?)
            """, (replacement["guest_id"], game_id))
        await writer.close()
        self.assertEqual({"turns": [], "next_before_turn": None},
                         response_time_breakdown(self.store, replacement["guest_id"], game_id))
        with self.store._connection() as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM game_response_times").fetchone()[0])


class ResponseTimeApplicationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        browser = root / "browser"
        browser.mkdir()
        (browser / "index.html").write_text("<title>Response time test</title>", encoding="utf-8")
        self.settings = ServerSettings(
            card_db=DB_PATH, database=root / "server.sqlite3", game_root=root / "games",
            card_snapshot_dir=root / "catalog-snapshots", static_dir=browser,
            image_cache=root / "images", bulk_dir=root / "bulk",
        )

    def request(self, method, path, *, player=None, body=None, expected=200):
        token = player or "unknown-test-principal"
        response = self.client.request(method, "/api/v1" + path, headers={"Authorization": "Bearer " + token}, json=body)
        self.assertEqual(expected, response.status_code, response.text)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response.json()

    def guest(self, name):
        response = self.client.post("/api/v1/guests", json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["access_token"]

    def command(self, game_id, player, action, **choices):
        path = "/games/" + game_id
        packet = self.request("GET", path + "/state?full=true", player=player)["packet"]
        decision = packet["decision"]
        reply = self.request("POST", path + "/commands", player=player, body={
            "protocol_version": "3.0", "game_id": game_id, "command_id": "timing-" + action + "-" + packet["principal"],
            "decision_id": decision["id"], "action_id": action, "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": choices,
        })
        self.assertTrue(reply["receipt"]["ok"], reply)

    def actions(self, path, player):
        reply = self.request("GET", path, player=player)
        return {(turn["turn"], action["action"]): action for turn in reply["turns"] for action in turn["actions"]}

    def wait_for_action(self, path, player, key):
        deadline = time.monotonic() + 8
        while key not in (rows := self.actions(path, player)) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIn(key, rows)
        return rows

    def test_actual_commands_are_visible_only_to_their_account_and_survive_restart(self):
        with TestClient(create_app(self.settings)) as self.client:
            host, other, outsider = (self.guest(name) for name in ("Timing host", "Timing guest", "Timing observer"))
            room = self.request("POST", "/rooms", player=host, expected=201, body={
                "player_count": 2, "visibility": "public", "seed": 82477,
            })
            room_id, invite = room["room"]["room_id"], room["invite_code"]
            self.request("POST", "/rooms/join", player=other, body={"invite_code": invite, "seat": "B"})
            self.request("POST", "/rooms/watch", player=outsider, body={"invite_code": invite})
            for player, name in ((host, "Own deck"), (other, "Opponent deck")):
                self.request("PUT", "/rooms/" + room_id + "/deck", player=player, body={
                    "name": name, "commander": "Yargle and Multani", "decklist": "99 Swamp",
                })
            game_id = self.request("POST", "/rooms/" + room_id + "/start", player=host,
                                   body={"first_player": "A"})["game_id"]
            history = "/me/response-times"
            detail = history + "/" + game_id
            self.assertEqual(0, self.request("GET", history, player=host)["games"][0]["sampled_actions"])
            self.assertEqual({}, self.actions(detail, host))
            writer_entered, release_writer = Event(), Event()
            save = GameResponseTimes._save

            def delayed_save(writer, samples):
                writer_entered.set()
                if release_writer.wait(10):
                    save(writer, samples)

            with patch.object(GameResponseTimes, "_save", delayed_save):
                try:
                    self.command(game_id, host, "keep")
                    self.assertTrue(writer_entered.wait(5))
                    self.assertEqual({}, self.actions(detail, host))
                finally:
                    release_writer.set()
            self.command(game_id, other, "keep")
            self.request("POST", "/games/" + game_id + "/stop", player=host, body={"reason": "Timing fixture"})
            self.request("POST", "/games/" + game_id + "/resume", player=host, body={})
            self.command(game_id, host, "pass")

            actions = self.wait_for_action(detail, host, (1, "pass"))
            self.assertEqual({(0, "keep"), (1, "pass")}, set(actions))
            self.assertEqual(1, actions[(1, "pass")]["resumed"])
            self.assertEqual(0, actions[(1, "pass")]["recovered"])
            self.assertEqual({(0, "keep")}, set(self.actions(detail, other)))
            self.assertEqual({"games": []}, self.request("GET", history, player=outsider))
            self.request("GET", detail, player=outsider, expected=404)
            self.request("GET", detail, expected=401)
            listed = self.request("GET", history, player=host)["games"][0]
            self.assertEqual((game_id, 2), (listed["id"], listed["sampled_actions"]))
            text = json.dumps(self.request("GET", detail, player=host))
            for value in (room_id, invite, "Swamp", "Timing guest", "concede-A", "pilot:", "capability"):
                self.assertNotIn(value, text)
            directory = self.settings.game_root / game_id
            files = [directory / name for name in ("manifest.json", "checkpoint.json", "commands.jsonl")]
            before = [file.read_bytes() for file in files]
            self.assertNotIn(b'"elapsed_ms"', before[-1])

        with TestClient(create_app(self.settings)) as self.client:
            self.assertEqual(actions, self.actions(detail, host))
            self.assertEqual({(0, "keep")}, set(self.actions(detail, other)))
            self.assertEqual(before, [file.read_bytes() for file in files])
            self.command(game_id, other, "concede", confirm_concede=True)
            other_actions = self.wait_for_action(detail, other, (1, "concede"))
            self.assertEqual({(0, "keep"), (1, "concede")}, set(other_actions))
            self.assertEqual(0, other_actions[(1, "concede")]["resumed"])
            self.assertEqual(1, other_actions[(1, "concede")]["recovered"])
            self.assertEqual(actions, self.actions(detail, host))
        with CardDatabase(DB_PATH) as database:
            replay = replay_record(directory, database, semantics_path=directory / "semantics.json", verify=True)
        self.assertTrue(replay["ok"], replay)


if __name__ == "__main__":
    unittest.main()
