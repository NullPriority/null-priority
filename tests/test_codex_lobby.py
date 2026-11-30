from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import Event
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from common import DB_PATH
from quorune import parse_deck_text
from server import ServerSettings, create_app
from server.codex_lobby import CodexLobbySettings


_DECK = "Commander:\n1 Yargle and Multani\n\nDeck:\n99 Swamp"
_PROFILE = "Prefer keeping a hand with at least three lands."
_CODE = "isolated-lobby-pairing-sample-" + "x" * 36


class _Provider:
    def __init__(self):
        self.calls = []
        self.id = str(uuid4())
        self.catalog_calls = 0

    def catalog(self):
        self.catalog_calls += 1
        return [{"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "reasoning_efforts": ["low", "high"], "ultrafast": True}]

    def choose(self, **request):
        prompt = json.loads(request["prompt"].splitlines()[-1])
        self.calls.append((request, prompt))
        keep = next(index for index, offer in enumerate(prompt["offers"]) if offer["action"] == "keep")
        return {"action_index": keep, "choices_json": "{}"}, self.id


class CodexLobbyTests(TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory

        root = Path(self.enterContext(TemporaryDirectory()))
        static = root / "static"
        static.mkdir()
        (static / "index.html").write_text("<title>Null Priority Codex seat test</title>", encoding="utf-8")
        self.db = root / "server.sqlite3"
        self.provider = _Provider()
        self.enterContext(patch("server.codex_pilot_provider.CodexPilotProvider", return_value=self.provider))
        settings = ServerSettings(
            card_db=DB_PATH, database=self.db, game_root=root / "games",
            static_dir=static, card_snapshot_dir=root / "snapshots", image_cache=root / "images",
            codex_pilots=CodexLobbySettings(root / "codex.exe", sha256(_CODE.encode("ascii")).digest()),
        )
        self.app = create_app(settings)
        self.client = self.enterContext(TestClient(self.app))
        self.host = self.guest("Host", "1" * 32)
        self.friend = self.guest("Friend", "2" * 32)
        # The two app tabs use their own session cookies and the latest shared CSRF cookie.
        self.host["X-CSRF-Token"] = self.friend["X-CSRF-Token"]
        self.body = {
            "name": "Swamp test", "model": "gpt-6.2-sol", "reasoning_effort": "high",
            "ultrafast": True, "call_limit": 1, "decklist": _DECK, "instructions": _PROFILE,
        }

    def guest(self, name, tab):
        headers = {"X-Commander-Tab": tab}
        response = self.client.post("/api/v1/guests", headers=headers, json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        return {**headers, "X-CSRF-Token": response.json()["csrf_token"]}

    def room(self, seats=2):
        response = self.client.post("/api/v1/rooms", headers=self.host, json={"player_count": seats, "seed": 17})
        self.assertEqual(201, response.status_code, response.text)
        payload = response.json()
        return "/api/v1/rooms/" + payload["room"]["room_id"], payload["invite_code"]

    def connect(self, room):
        response = self.client.post(room + "/codex-seats/authorize", headers=self.host, json={"code": _CODE})
        self.assertEqual(200, response.status_code, response.text)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertEqual("no-store", response.headers["cache-control"])
        self.assertNotIn(_CODE, response.text)

    def start_bot_game(self):
        room, _ = self.room()
        self.connect(room)
        placed = self.client.put(room + "/codex-seats/B", headers=self.host, json=self.body)
        self.assertEqual(200, placed.status_code, placed.text)
        deck = self.client.put(room + "/deck", headers=self.host, json={
            "name": "Host deck", "commander": "Yargle and Multani", "decklist": "99 Swamp",
        })
        self.assertEqual(200, deck.status_code, deck.text)
        response = self.client.post(room + "/start", headers=self.host, json={"first_player": "B"})
        self.assertEqual(200, response.status_code, response.text)
        return "/api/v1/games/" + response.json()["game_id"]

    def wait_for_game(self, url, predicate):
        until = monotonic() + 15
        while monotonic() < until:
            state = self.client.get(url, headers=self.host)
            self.assertEqual(200, state.status_code, state.text)
            game = state.json()["game"]
            if predicate(game):
                return game
            sleep(0.05)
        self.fail(f"The game did not reach its expected lifecycle: {game}")

    def test_only_paired_host_can_assign_and_an_occupied_human_is_preserved(self):
        room, invite = self.room(4)
        route = room + "/codex-seats"
        joined = self.client.post("/api/v1/rooms/join", headers=self.friend, json={"invite_code": invite, "seat": "B"})
        self.assertEqual(200, joined.status_code, joined.text)
        denied = self.client.put(route + "/C", headers=self.host, json=self.body)
        self.assertEqual(403, denied.status_code)
        self.assertEqual(0, self.provider.catalog_calls)
        hidden = self.client.get(route, headers=self.friend)
        self.assertEqual(403, hidden.status_code)
        self.assertEqual(0, self.provider.catalog_calls)
        bad = self.client.post(route + "/authorize", headers=self.host, json={"code": "@" + _CODE})
        self.assertEqual(422, bad.status_code)
        self.assertNotIn(_CODE, bad.text)
        self.connect(room)
        rejected = self.client.put(route + "/B", headers=self.host, json=self.body)
        self.assertEqual(409, rejected.status_code)
        self.assertEqual(0, self.provider.catalog_calls)

        malformed = {**self.body, "reasoning_effort": "none"}
        self.assertEqual(422, self.client.put(route + "/C", headers=self.host, json=malformed).status_code)
        self.assertEqual(1, self.provider.catalog_calls)
        deck = parse_deck_text(_DECK, name="Imported from Archidekt")
        link = "https://archidekt.com/decks/100/test"
        payload = {key: value for key, value in self.body.items() if key != "decklist"}
        with patch("server.codex_lobby.DeckLoader.load", return_value=deck) as load:
            placed = self.client.put(route + "/C", headers=self.host, json={**payload, "source_url": link})
        load.assert_called_once_with(link, commander=None, deck_name="Swamp test")
        self.assertEqual(200, placed.status_code, placed.text)
        seat = placed.json()["room"]["seats"][2]
        self.assertEqual((True, True, None, False), (seat["codex"], seat["ready"], seat["guest_id"], seat["mine"]))
        for headers in (self.host, self.friend):
            visible = self.client.get(room, headers=headers)
            self.assertNotIn(_PROFILE, visible.text)
        self.assertEqual(403, self.client.delete(room + "/seats/C", headers=self.friend).status_code)
        removed = self.client.delete(room + "/seats/C", headers=self.host)
        self.assertEqual(200, removed.status_code, removed.text)
        self.assertNotIn("codex", removed.json()["room"]["seats"][2])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM room_codex_seats").fetchone()[0])

    def test_pasted_deck_plays_through_normal_game_actor_and_persists_usage(self):
        game_url = self.start_bot_game()
        self.wait_for_game(game_url, lambda game: game["commands"] and game["pending_principals"] == ["pilot:A"])
        self.assertEqual(1, len(self.provider.calls))
        request, prompt = self.provider.calls[0]
        self.assertEqual(("gpt-6.2-sol", "high", True, None),
                         (request["model"], request["reasoning_effort"], request["ultrafast"], request["thread_id"]))
        self.assertEqual(("B", _PROFILE), (prompt["seat"], prompt["advisory_profile"]))
        self.assertNotIn("capability", prompt)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual((1, self.provider.id), db.execute("SELECT calls_used, thread_id FROM room_codex_seats").fetchone())

    def test_host_can_change_speed_during_a_call_and_the_next_reservation_uses_it(self):
        starting = Event()
        finish = Event()
        configured_choice = self.provider.choose
        self.body = {**self.body, "ultrafast": False, "call_limit": 3}

        def choose(**configuration):
            starting.set()
            if not finish.wait(10):
                raise RuntimeError("Timed out waiting for host control")
            return configured_choice(**configuration)

        with patch.object(self.provider, "choose", side_effect=choose):
            game_url = self.start_bot_game()
            try:
                self.assertTrue(starting.wait(8))
                path = game_url + "/codex-seats/B/speed"
                forbidden = self.client.patch(path, headers=self.friend, json={"ultrafast": True})
                self.assertIn(forbidden.status_code, {403, 404})
                changed = self.client.patch(path, headers=self.host, json={"ultrafast": True})
                self.assertEqual(200, changed.status_code, changed.text)
                self.assertEqual({"seat": "B", "ultrafast": True}, changed.json())
            finally:
                finish.set()
            game = self.wait_for_game(game_url, lambda item: item["commands"] == 1)
        self.assertFalse(self.provider.calls[0][0]["ultrafast"])
        self.assertEqual([{"seat": "B", "ultrafast": True, "ultrafast_available": True}], game["codex_seats"])
        reserved = self.app.state.runtime.store.reserve_codex_call(game["game_id"], "B")
        self.assertEqual((self.provider.id, 2, True), reserved)

    def test_a_failed_paid_call_can_pause_but_its_exhausted_budget_cannot_be_resumed(self):
        with patch.object(self.provider, "choose", side_effect=RuntimeError("private diagnostic")) as choose:
            game_url = self.start_bot_game()
            paused = self.wait_for_game(game_url, lambda game: game["status"] == "paused")
            self.assertTrue(paused["can_resume"])
            self.assertNotIn("private diagnostic", paused["pause_reason"]["label"])
            resumed = self.client.post(game_url + "/resume", headers=self.host, json={})
            self.assertEqual(200, resumed.status_code, resumed.text)
            exhausted = self.wait_for_game(game_url, lambda game: game["status"] == "paused")
            self.assertEqual("codex_call_budget", exhausted["pause_reason"]["kind"])
            self.assertFalse(exhausted["can_resume"])
            self.assertEqual(409, self.client.post(game_url + "/resume", headers=self.host, json={}).status_code)
        choose.assert_called_once()
