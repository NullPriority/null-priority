from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import partial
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
from quorune import deck_list_fingerprint, parse_deck_text
from quorune.carddb import CardDatabase
from quorune.record import replay_record
from server import ServerSettings, create_app
from server.codex_lobby import CodexLobbySettings
from server.codex_pilot_provider import PILOT_INSTRUCTIONS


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

    def retire_game(self, game_id):
        pass

    def close(self):
        pass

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

    def test_absolute_pairing_file_supplies_the_project_parent(self):
        pairing = self.db.parent / "pairing.txt"
        pairing.write_text(_CODE, encoding="ascii")
        configured = CodexLobbySettings.from_environment({
            "QUORUNE_CODEX_PILOT_EXECUTABLE": str(self.db.parent / "codex.exe"),
            "QUORUNE_CODEX_PILOT_PAIRING_CODE_FILE": str(pairing),
        })
        self.assertEqual(pairing.parent, configured.project_parent)
        self.assertIsNone(CodexLobbySettings(configured.binary, configured.pairing_key).project_parent)

    def test_deck_review_and_primer_jobs_run_independently_with_selected_settings(self):
        runtime = self.app.state.runtime
        with runtime.store._connection(write=True) as database:
            owner = database.execute("SELECT guest_id FROM guest_sessions WHERE display_name=?", ("Host",)).fetchone()["guest_id"]
            database.execute("INSERT INTO access_roles VALUES (?, ?, ?)", (
                "test-deck-advice", "Deck advice", '["deck.codex_review", "deck.codex_primer"]',
            ))
            database.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (owner, "test-deck-advice"))
        release = Event()
        calls = []
        primer = ("## Piloting\n\n" + "Play a land first. " * 1500 + "\n\n"
                  "## Tutor targets\n\nNo tutors.\n\n"
                  "## Card roles\n\n### Commander\n\n- Yargle and Multani wins with combat damage.\n\n"
                  "### Lands\n\n- Swamp pays for early plays.")

        def choose(**request):
            calls.append(request)
            assert release.wait(5)
            if "review" in request["schema"]["properties"]:
                result = {"brief": "Fixture review", "thesis": "Develop a board.", "findings": [], "packages": [],
                          "engine": dict.fromkeys(("commander", "supply", "conversion", "replenishment", "support", "finish"),
                                                  "Use the cards in the deck.")}
                return {"review": json.dumps(result)}, str(uuid4())
            return {"markdown": primer}, str(uuid4())

        base = "/api/v1/me/deck-editor/codex/"
        queue = {**self.host, "Prefer": "respond-async"}
        body = {"name": "Deck advice fixture", "entries": [
            {"name": "Yargle and Multani", "board": "commander", "quantity": 1},
            {"name": "Swamp", "board": "mainboard", "quantity": 99},
        ]}
        settings = {"review": {"model": "gpt-6.2-sol", "reasoning_effort": "high"},
                    "primer": {"model": "fixture-primer", "reasoning_effort": "medium"}}
        models = self.provider.catalog() + [
            {"id": "fixture-primer", "label": "Primer model", "reasoning_efforts": ["medium"], "ultrafast": False},
        ]
        with patch.object(self.provider, "choose", side_effect=choose), patch.object(self.provider, "catalog", return_value=models):
            config = self.client.get(base + "models", headers=self.host).json()
            self.assertEqual({"model": "gpt-6.2-sol", "reasoning_effort": "low"}, config["defaults"])
            invalid = self.client.post(base + "primer", headers=self.host,
                                       json={**body, "model": "fixture-primer", "reasoning_effort": "high"})
            self.assertEqual(422, invalid.status_code, invalid.text)
            saved = self.client.post("/api/v1/me/decks/draft", headers=self.host, json=body)
            self.assertEqual(200, saved.status_code, saved.text)
            deck_id = saved.json()["deck"]["id"]
            active = base + "jobs/active?deck_id=" + deck_id
            primer_path = f"/api/v1/me/decks/{deck_id}/primer"
            empty_private = {"markdown": "", "visibility": "private"}
            self.assertEqual(200, self.client.put(primer_path, headers=self.host, json=empty_private).status_code)
            draft = {**body, "previous_id": deck_id}
            jobs = []
            try:
                for instance in ("a" * 32, "b" * 32):
                    editor = {**queue, "X-Deck-Editor-Instance": instance}
                    started = []
                    for purpose, choice in settings.items():
                        response = self.client.post(base + purpose, headers=editor, json={**draft, **choice})
                        self.assertEqual(202, response.status_code, response.text)
                        job = response.json()["job_id"]
                        started.append({"job_id": job, "purpose": purpose})
                        self.assertEqual(404, self.client.get(base + "jobs/" + job, headers=self.friend).status_code)
                        self.assertEqual({"status": "pending"}, self.client.get(base + "jobs/" + job, headers=self.host).json())
                        self.assertEqual(409, self.client.post(base + purpose, headers=editor, json=draft).status_code)
                    self.assertEqual({"jobs": started}, self.client.get(active, headers=editor).json())
                    jobs.extend(started)
                self.assertEqual({"jobs": []}, self.client.get(active, headers=self.host).json())
                self.assertEqual({"jobs": []}, self.client.get(active, headers=self.friend).json())
            finally:
                release.set()
            saved_primers = []
            for item in jobs:
                job, purpose = item["job_id"], item["purpose"]
                deadline = monotonic() + 5
                while (status := self.client.get(base + "jobs/" + job, headers=self.host).json())["status"] == "pending":
                    self.assertLess(monotonic(), deadline)
                    sleep(.02)
                self.assertEqual("complete", status["status"])
                self.assertIn("thesis" if purpose == "review" else "markdown", status["result"])
                if purpose == "primer":
                    self.assertEqual(primer, status["result"]["markdown"])
                    if committed := status["result"].get("saved_primer"):
                        saved_primers.append(committed)
            expected = {"markdown": primer, "visibility": "private"}
            self.assertEqual([expected], saved_primers)
            self.assertEqual(expected, self.client.get(primer_path, headers=self.host).json())
            self.assertEqual({"jobs": []}, self.client.get(active, headers=self.host).json())
            changed = self.client.post(base + "primer", headers=self.host, json={
                **draft, **settings["primer"], "name": "Unsaved changed deck",
            })
            self.assertEqual(200, changed.status_code, changed.text)
            self.assertNotIn("saved_primer", changed.json())
            self.assertEqual(expected, self.client.get(primer_path, headers=self.host).json())
        self.assertEqual(4, len({item["job_id"] for item in jobs}))
        self.assertEqual(5, len(calls))
        self.assertTrue(all(request["deck_task"] and request["thread_id"] is None for request in calls))
        self.assertEqual(4, sum(request["background"] for request in calls))
        for request in calls:
            purpose = "review" if "review" in request["schema"]["properties"] else "primer"
            self.assertEqual(settings[purpose]["model"], request["model"])
            self.assertEqual(settings[purpose]["reasoning_effort"], request["reasoning_effort"])

    def guest(self, name, tab):
        headers = {"X-Commander-Tab": tab}
        response = self.client.post("/api/v1/guests", headers=headers, json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        return {**headers, "X-CSRF-Token": response.json()["csrf_token"]}

    def room(self, seats=2, *, visibility="invite"):
        response = self.client.post(
            "/api/v1/rooms", headers=self.host, json={"player_count": seats, "seed": 17, "visibility": visibility},
        )
        self.assertEqual(201, response.status_code, response.text)
        payload = response.json()
        return "/api/v1/rooms/" + payload["room"]["room_id"], payload["invite_code"]

    def grant_host_codex_access(self):
        host_id = self.client.get("/api/v1/me", headers=self.host).json()["guest"]["guest_id"]
        store = self.app.state.runtime.store
        role_id = uuid4().hex
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)",
                       (role_id, "Codex host", json.dumps(["match.codex"])))
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (host_id, role_id))

    def start_bot_game(self):
        room, _ = self.room()
        self.grant_host_codex_access()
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

    def test_only_authorized_host_can_assign_and_an_occupied_human_is_preserved(self):
        watcher = self.guest("Invited watcher", "3" * 32)
        self.host["X-CSRF-Token"] = self.friend["X-CSRF-Token"] = watcher["X-CSRF-Token"]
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
        ungranted = self.client.get(route, headers=self.host)
        self.assertFalse(ungranted.json()["enabled"])
        self.assertNotIn(_CODE, ungranted.text)
        self.assertNotIn("set-cookie", ungranted.headers)
        self.grant_host_codex_access()
        rejected = self.client.put(route + "/B", headers=self.host, json=self.body)
        self.assertEqual(409, rejected.status_code)
        self.assertEqual(409, self.client.put(
            route + "/B", headers=self.host, json={**self.body, "replace_own_seat": True},
        ).status_code)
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
        submitted = self.client.put(room + "/deck", headers=self.host, json={
            "name": "Host deck", "commander": "Yargle and Multani", "decklist": "99 Swamp",
        })
        self.assertEqual(200, submitted.status_code, submitted.text)
        watched = self.client.post("/api/v1/rooms/watch", headers=watcher, json={"invite_code": invite})
        self.assertEqual(403, watched.status_code, watched.text)
        self.assertEqual(403, self.client.get(room, headers=watcher).status_code)
        for viewer, headers in (("owner", self.host), ("peer", self.friend)):
            with self.subTest(viewer=viewer):
                visible = self.client.get(room, headers=headers)
                self.assertEqual(200, visible.status_code, visible.text)
                for private in (_PROFILE, _CODE, _DECK):
                    self.assertNotIn(private, visible.text)
                payload = visible.json()["room"]
                self.assertEqual("invite", payload["visibility"])
                human, bot = (payload["seats"][seat]["deck"] for seat in (0, 2))
                self.assertEqual(("Host deck", "Imported from Archidekt"), (human["name"], bot["name"]))
                if viewer == "owner":
                    self.assertRegex(human["deck_list_fingerprint"], r"^[0-9a-f]{64}$")
                    self.assertEqual(deck_list_fingerprint(deck), bot["deck_list_fingerprint"])
                else:
                    self.assertNotIn("deck_list_fingerprint", human)
                    self.assertNotIn("deck_list_fingerprint", bot)
        self.assertEqual(403, self.client.delete(room + "/seats/C", headers=self.friend).status_code)
        removed = self.client.delete(room + "/seats/C", headers=self.host)
        self.assertEqual(200, removed.status_code, removed.text)
        self.assertNotIn("codex", removed.json()["room"]["seats"][2])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM room_codex_seats").fetchone()[0])

    def test_host_can_assign_only_an_owned_saved_deck_to_codex(self):
        room, _ = self.room()
        self.grant_host_codex_access()
        store = self.app.state.runtime.store

        def save(headers, name):
            owner = self.client.get("/api/v1/me", headers=headers).json()["guest"]["guest_id"]
            deck = parse_deck_text(_DECK, name=name)
            return store.save_library_deck(
                owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
            )["id"]

        owned = save(self.host, "Host library draft")
        foreign = save(self.friend, "Other account library draft")
        setup = {key: value for key, value in self.body.items() if key not in {"name", "decklist"}}
        endpoint = room + "/codex-seats/B"
        denied = self.client.put(endpoint, headers=self.host, json={**setup, "saved_deck_id": foreign})
        self.assertEqual(404, denied.status_code, denied.text)
        mixed = self.client.put(endpoint, headers=self.host, json={
            **setup, "saved_deck_id": owned, "decklist": _DECK,
        })
        self.assertEqual(422, mixed.status_code, mixed.text)
        self.assertIsNone(self.client.get(room, headers=self.host).json()["room"]["seats"][1]["guest_id"])

        assigned = self.client.put(endpoint, headers=self.host, json={**setup, "saved_deck_id": owned})
        self.assertEqual(200, assigned.status_code, assigned.text)
        seat = assigned.json()["room"]["seats"][1]
        self.assertTrue(seat["codex"])
        self.assertTrue(seat["ready"])
        self.assertEqual("Host library draft", seat["deck"]["name"])
        self.assertNotEqual(owned, seat["deck"]["deck_id"])
        self.assertEqual(200, self.client.get("/api/v1/me/decks/" + owned, headers=self.host).status_code)

    def test_shared_deck_picker_uses_public_cards_without_copying_or_following(self):
        room, _ = self.room(4)
        self.grant_host_codex_access()
        store = self.app.state.runtime.store
        host = self.client.get("/api/v1/me", headers=self.host).json()["guest"]["guest_id"]
        owner = self.client.get("/api/v1/me", headers=self.friend).json()["guest"]["guest_id"]
        deck = parse_deck_text(_DECK, name="Public draft")
        deck.metadata["private_notes"] = "Private draft notes"
        deck.entries[0].tags.append("Owner tag")
        revision = store.save_library_deck(
            owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None, public=True,
        )["id"]
        setup = {key: value for key, value in self.body.items() if key not in {"name", "decklist"}}

        def assign(seat, **source):
            return self.client.put(room + "/codex-seats/" + seat, headers=self.host, json={**setup, **source})

        for invalid in ({"saved_deck_id": revision}, {"name": "Rename"}, {"backfill": True}):
            self.assertEqual(422, assign("B", public_deck_id=revision, **invalid).status_code)
        self.assertEqual(404, assign("B", followed_deck_id=revision).status_code)
        submitted = self.client.put(room + "/deck", headers=self.host, json={
            "name": "Client name", "public_deck_id": revision,
        })
        self.assertEqual(200, submitted.status_code, submitted.text)
        self.assertEqual(404, self.client.get(room + "/deck", headers=self.host).status_code)
        discovered = assign("B", public_deck_id=revision)
        self.assertEqual(200, discovered.status_code, discovered.text)
        self.assertTrue(discovered.json()["room"]["seats"][0]["deck"]["discovered"])
        self.assertEqual([], store.followed_decks(host))
        self.assertEqual([], store.followed_decks(host, liked=True))
        store.set_public_deck_like(host, revision, liked=True)
        liked = assign("C", liked_deck_id=revision)
        self.assertEqual(200, liked.status_code, liked.text)
        store.set_public_deck_follow(host, revision, following=True)
        followed = assign("D", followed_deck_id=revision)
        self.assertEqual(200, followed.status_code, followed.text)
        self.assertEqual([], store.saved_decks(host))
        self.assertNotIn(revision, followed.text)
        for seat in followed.json()["room"]["seats"]:
            self.assertTrue(seat["ready"])
            self.assertEqual("Public draft", seat["deck"]["name"])
            if not seat["mine"]:
                self.assertTrue(seat["codex"])
                for marker in ("discovered", "liked", "followed"):
                    self.assertNotIn(marker, seat["deck"])
        frozen = store.start_spec(room.rsplit("/", 1)[1], host).decks
        for definition in frozen.values():
            self.assertNotIn("private_notes", definition.metadata)
            self.assertNotIn("Owner tag", definition.entries[0].tags)

    def test_public_deck_withdrawn_during_review_does_not_replace_host(self):
        room, _ = self.room()
        self.grant_host_codex_access()
        runtime = self.app.state.runtime
        owner = self.client.get("/api/v1/me", headers=self.friend).json()["guest"]["guest_id"]
        deck = parse_deck_text(_DECK, name="Withdrawn deck")
        revision = runtime.store.save_library_deck(
            owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None, public=True,
        )["id"]
        setup = {key: value for key, value in self.body.items() if key not in {"name", "decklist"}}
        original = runtime.room_rules.review_submission

        async def withdraw(*args, **kwargs):
            result = await original(*args, **kwargs)
            runtime.store.delete_saved_deck(owner, revision)
            return result

        with patch.object(runtime.room_rules, "review_submission", side_effect=withdraw):
            rejected = self.client.put(room + "/codex-seats/A", headers=self.host, json={
                **setup, "replace_own_seat": True, "public_deck_id": revision,
            })
        self.assertEqual(404, rejected.status_code, rejected.text)
        current = self.client.get(room, headers=self.host).json()["room"]
        self.assertFalse(current["spectator"])
        self.assertTrue(current["seats"][0]["mine"])
        self.assertIsNone(current["seats"][0]["deck"])

    def test_codex_precon_uses_the_catalog_and_normal_deck_checks(self):
        room, _ = self.room()
        self.grant_host_codex_access()
        setup = {key: value for key, value in self.body.items() if key not in {"name", "decklist"}}
        endpoint = room + "/codex-seats/B"
        payload = {**setup, "precon_id": "commander_test"}
        self.assertEqual(404, self.client.put(endpoint, headers=self.host, json=payload).status_code)
        invalid = parse_deck_text(_DECK.replace("99", "12"), name="Incomplete list")
        valid = parse_deck_text(_DECK, name="Catalog list")
        with patch.object(self.app.state.runtime.precons, "deck_for_play", side_effect=[invalid, valid]) as resolve:
            self.assertEqual(409, self.client.put(endpoint, headers=self.host, json=payload).status_code)
            placed = self.client.put(endpoint, headers=self.host, json=payload)
            resolve.assert_called_with("commander_test", None)
        self.assertEqual(200, placed.status_code, placed.text)
        seat = placed.json()["room"]["seats"][1]
        self.assertTrue(seat["codex"] and seat["ready"])
        self.assertEqual("Catalog list", seat["deck"]["name"])
        self.assertEqual([], self.client.get("/api/v1/me/decks", headers=self.host).json()["decks"])

    def test_vacancy_decks_validate_independently_and_an_arriving_player_keeps_the_seat(self):
        room, invite = self.room(4, visibility="public")
        store = self.app.state.runtime.store
        host_id = self.client.get("/api/v1/me", headers=self.host).json()["guest"]["guest_id"]
        options = {key: value for key, value in self.body.items() if key not in {"name", "decklist"}}

        def saved(name):
            deck = parse_deck_text(_DECK, name=name)
            return store.save_library_deck(
                host_id, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
            )["id"]

        slower, faster = saved("Slower review"), saved("Faster review")

        def assign(seat, deck_id):
            return self.client.put(room + "/codex-seats/" + seat, headers=self.host, json={
                **options, "saved_deck_id": deck_id, "backfill": True,
            })

        self.assertEqual(403, assign("B", slower).status_code)
        self.grant_host_codex_access()
        slow_started, release_slow = Event(), Event()
        original_review = self.app.state.runtime.room_rules.review_deck

        def review(deck, **options):
            if deck.name == "Slower review":
                slow_started.set()
                if not release_slow.wait(30):
                    raise RuntimeError("The test did not release the pending review.")
            return original_review(deck, **options)

        with patch.object(self.app.state.runtime.room_rules, "review_deck", side_effect=review):
            with ThreadPoolExecutor(max_workers=2) as workers:
                pending = workers.submit(assign, "B", slower)
                try:
                    self.assertTrue(slow_started.wait(6))
                    completed = workers.submit(assign, "C", faster).result(timeout=25)
                    self.assertEqual(200, completed.status_code, completed.text)
                    self.assertTrue(completed.json()["room"]["seats"][2]["codex_replaceable"])
                    self.assertFalse(pending.done())

                    joined = self.client.post("/api/v1/rooms/join", headers=self.friend,
                                              json={"invite_code": invite, "seat": "D"})
                    self.assertEqual(200, joined.status_code, joined.text)
                    self.assertTrue(joined.json()["room"]["seats"][1]["mine"])
                finally:
                    release_slow.set()
                reserved = pending.result(timeout=25)

        self.assertEqual(200, reserved.status_code, reserved.text)
        self.assertEqual("Friend", reserved.json()["room"]["seats"][1]["display_name"])
        self.assertFalse(reserved.json()["room"]["seats"][1].get("codex", False))

        left = self.client.delete(room + "/membership", headers=self.friend)
        self.assertEqual(200, left.status_code, left.text)
        restored = self.client.get(room, headers=self.host).json()["room"]["seats"][1]
        self.assertTrue(restored["ready"] and restored["codex_replaceable"])
        self.assertEqual("Slower review", restored["deck"]["name"])
        filled = assign("D", faster)
        self.assertEqual(200, filled.status_code, filled.text)
        directory = self.client.get("/api/v1/public/rooms", headers=self.friend).json()["rooms"]
        listing = next(row for row in directory if row["room_id"] == room.rsplit("/", 1)[-1])
        self.assertEqual(4, listing["occupied"])
        self.assertTrue(listing["joinable"])

        joined = self.client.post("/api/v1/public/rooms/" + room.rsplit("/", 1)[-1] + "/join",
                                  headers={**self.friend, "Origin": "http://testserver"}, json={})
        self.assertEqual(200, joined.status_code, joined.text)
        self.assertTrue(joined.json()["room"]["seats"][1]["mine"])
        self.assertFalse(joined.json()["room"]["seats"][1].get("codex", False))
        with store._connection(write=True) as db:
            self.assertEqual(["C", "D"], [row[0] for row in db.execute(
                "SELECT seat FROM room_codex_seats WHERE room_id = ? ORDER BY seat",
                (room.rsplit("/", 1)[-1],),
            )])
            db.execute("DELETE FROM access_grants WHERE guest_id = ?", (host_id,))
        left = self.client.delete(room + "/membership", headers=self.friend)
        self.assertEqual(200, left.status_code, left.text)
        self.assertIsNone(self.client.get(room, headers=self.host).json()["room"]["seats"][1]["guest_id"])
        self.assertFalse(self.client.get(room, headers=self.host).json()["room"]["seats"][1].get("codex", False))
        self.assertEqual([], self.provider.calls)

    def test_host_watches_and_controls_a_native_game_with_four_codex_seats(self):
        room, invite = self.room(4, visibility="public")
        room_id = room.rsplit("/", 1)[-1]
        route = room + "/codex-seats"
        self.grant_host_codex_access()
        self.assertEqual(409, self.client.put(route + "/A", headers=self.host, json=self.body).status_code)
        self.assertEqual(409, self.client.put(route + "/B", headers=self.host,
                                            json={**self.body, "replace_own_seat": True}).status_code)
        switched = self.client.put(route + "/A", headers=self.host, json={**self.body, "replace_own_seat": True})
        self.assertEqual(200, switched.status_code, switched.text)
        payload = switched.json()["room"]
        self.assertTrue(payload["spectator"])
        self.assertTrue(payload["owner_guest_id"])
        self.assertTrue(payload["seats"][0]["codex"])
        self.assertFalse(any(seat["mine"] for seat in payload["seats"]))
        self.assertEqual(200, self.client.get(route, headers=self.host).status_code)
        for seat in "BCD":
            response = self.client.put(route + "/" + seat, headers=self.host, json=self.body)
            self.assertEqual(200, response.status_code, response.text)
        response = self.client.patch(route + "/A/speed", headers=self.host, json={"ultrafast": False})
        self.assertEqual(200, response.status_code, response.text)

        watched = self.client.post("/api/v1/rooms/watch", headers=self.friend, json={"invite_code": invite})
        self.assertEqual(200, watched.status_code, watched.text)
        self.assertEqual("", watched.json()["room"]["owner_guest_id"])
        soon = (datetime.now(timezone.utc) + timedelta(seconds=25)).isoformat()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE room_lobby_leases SET expires_at = ? WHERE room_id = ?", (soon, room_id))
        self.assertEqual(200, self.client.get(room, headers=self.friend).status_code)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(soon, db.execute(
                "SELECT expires_at FROM room_lobby_leases WHERE room_id = ?", (room_id,)
            ).fetchone()[0])
        self.assertEqual(200, self.client.get(room, headers=self.host).status_code)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertGreater(db.execute(
                "SELECT expires_at FROM room_lobby_leases WHERE room_id = ?", (room_id,)
            ).fetchone()[0], soon)
            self.assertEqual(list("ABCD"), [r[0] for r in db.execute(
                "SELECT seat FROM room_codex_seats WHERE room_id = ? ORDER BY seat", (room_id,),
            )])
            self.assertEqual([], db.execute("PRAGMA foreign_key_check").fetchall())

        used_seats = set()
        entered = Event()
        finish = Event()

        def choose(**request):
            prompt = json.loads(request["prompt"].splitlines()[-1])
            seat = prompt["seat"]
            if prompt["decision_kind"] == "mulligan.declare":
                used_seats.add(seat)
                keep = next(i for i, option in enumerate(prompt["offers"]) if option["action"] == "keep")
                return {"action_index": keep, "choices_json": "{}"}, "fixture-thread-" + seat
            entered.set()
            if not finish.wait(12):
                raise RuntimeError("Stopped while the owner checked the running game")
            return {"action_index": 0, "choices_json": "{}"}, "fixture-thread-" + seat

        with patch.object(self.provider, "choose", side_effect=choose):
            started = self.client.post(room + "/start", headers=self.host, json={"first_player": "A", "starting_life": 35})
            try:
                self.assertEqual(200, started.status_code, started.text)
                self.assertTrue(entered.wait(12))
                self.assertEqual(set("ABCD"), used_seats)
                game_url = "/api/v1/games/" + started.json()["game_id"]
                snapshot = self.client.get(game_url + "/state?full=true", headers=self.host)
                self.assertEqual(200, snapshot.status_code, snapshot.text)
                data = snapshot.json()
                self.assertTrue(data["game"]["owner"] and data["game"]["can_stop"])
                self.assertTrue(data["game"]["spectator"])
                self.assertIsNone(data["game"]["seat"])
                self.assertEqual("spectator", data["packet"]["principal"])
                self.assertIsNone(data["packet"]["decision"])
                self.assertEqual(403, self.client.post(game_url + "/commands", headers=self.host, json={}).status_code)
                self.assertEqual(403, self.client.post(game_url + "/stop", headers=self.friend, json={}).status_code)
                paused = self.client.post(game_url + "/stop", headers=self.host, json={})
                self.assertEqual(200, paused.status_code, paused.text)
                self.assertTrue(paused.json()["game"]["can_resume"])
                resumed = self.client.post(game_url + "/resume", headers=self.host, json={})
                self.assertEqual(200, resumed.status_code, resumed.text)
                self.assertEqual("active", resumed.json()["game"]["status"])
            finally:
                finish.set()

    def test_pasted_deck_plays_through_normal_game_actor_and_persists_usage(self):
        game_url = self.start_bot_game()
        self.wait_for_game(game_url, lambda game: game["commands"] and game["pending_principals"] == ["pilot:A"])
        self.assertEqual(1, len(self.provider.calls))
        request, prompt = self.provider.calls[0]
        self.assertEqual(("gpt-6.2-sol", "high", True, None),
                         (request["model"], request["reasoning_effort"], request["ultrafast"], request["thread_id"]))
        self.assertEqual(("B", _PROFILE), (prompt["seat"], prompt["advisory_profile"]))
        self.assertEqual({"commanders": ["Yargle and Multani"], "main": [["Swamp", 99]]}, prompt["starting_deck"])
        self.assertNotIn("capability", prompt)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual((1, self.provider.id), db.execute("SELECT calls_used, thread_id FROM room_codex_seats").fetchone())

    def test_pilot_context_rotates_by_last_request_and_preserves_accounting(self):
        from server.admin_dashboard import record_usage
        game_url = self.start_bot_game()
        game = self.wait_for_game(game_url, lambda game: game["commands"] == 1)
        gid = game["game_id"]
        store = self.app.state.runtime.store
        def report(total, last):
            record_usage(store, (gid, "B", 0), self.provider.id, {"totalTokens": total}, 100,
                         model="fixture", effort="low", fast=False, kind="game", context_size=last)

        report(500000, 63999)
        old, used, _, generation = store.reserve_codex_call(gid, "B")
        self.assertEqual(self.provider.id, old)
        report(564000, 64000)
        fresh, calls, _, next_generation = store.reserve_codex_call(gid, "B")
        self.assertIsNone(fresh)
        self.assertEqual((used + 1, generation + 1), (calls, next_generation))
        with store._connection() as db:
            self.assertEqual(564000, db.execute("SELECT SUM(measured) FROM pilot_usage WHERE game_id=?", (gid,)).fetchone()[0])

    def test_a_failed_resume_only_retires_its_own_current_thread_reservation(self):
        from server.store import StoreConflict

        game_url = self.start_bot_game()
        game = self.wait_for_game(game_url, lambda game: game["commands"] == 1)
        game_id = game["game_id"]
        store = self.app.state.runtime.store
        old_id = self.provider.id
        new_id = "019b0000-0000-7000-8000-000000000007"
        _, used, _, generation = store.reserve_codex_call(game_id, "B")
        with store._connection(write=True):
            store.remember_codex_thread(game_id, "B", old_id, used, generation)
            store.remember_codex_thread(game_id, "B", old_id, used, generation, bind_if_missing=False)
            with self.assertRaises(StoreConflict):
                store.remember_codex_thread(game_id, "B", new_id, used, generation)
            with self.assertRaises(StoreConflict):
                store.remember_codex_thread(game_id, "B", old_id, used - 1, generation)
        store.forget_codex_thread(game_id, "B", old_id, used - 1, generation)
        store.forget_codex_thread(game_id, "B", new_id, used, generation)
        self.assertEqual((old_id, used + 1, True, generation), store.reserve_codex_call(game_id, "B"))
        store.forget_codex_thread(game_id, "B", old_id, used + 1, generation)
        self.assertEqual((None, used + 2, True, generation + 1), store.reserve_codex_call(game_id, "B"))
        with self.assertRaises(StoreConflict):
            store.remember_codex_thread(game_id, "B", old_id, used + 2, generation + 1, bind_if_missing=False)
        with self.assertRaises(StoreConflict):
            store.remember_codex_thread(game_id, "B", old_id, used + 2, generation)
        store.remember_codex_thread(game_id, "B", new_id, used + 2, generation + 1)
        store.forget_codex_thread(game_id, "B", old_id, used + 2, generation)
        self.assertEqual((new_id, used + 3, True, generation + 1), store.reserve_codex_call(game_id, "B"))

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
        self.assertEqual((self.provider.id, 2, True, 0), reserved)

    def test_malformed_response_retries_with_fresh_projection_past_the_old_limit(self):
        first = True
        configured_choice = self.provider.choose

        def choose(**request):
            nonlocal first
            if first:
                first = False
                self.assertIsNone(request["thread_id"])
                return {"action_index": -1, "choices_json": "{}"}, self.provider.id
            self.assertEqual(self.provider.id, request["thread_id"])
            return configured_choice(**request)

        with patch.object(self.provider, "choose", side_effect=choose) as provider:
            game_url = self.start_bot_game()
            result = self.wait_for_game(game_url, lambda game: game["commands"] == 1)
        self.assertEqual("active", result["status"])
        self.assertEqual(2, provider.call_count)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual((1, 2, self.provider.id, 0), db.execute(
                "SELECT call_limit, calls_used, thread_id, thread_generation FROM room_codex_seats"
            ).fetchone())

    def test_seated_nonhost_rejoins_and_resumes_codex_in_a_new_thread(self):
        from server.store import StoreConflict

        from server.store import StoreConflict

        watcher = self.guest("Public observer", "3" * 32)
        self.host["X-CSRF-Token"] = self.friend["X-CSRF-Token"] = watcher["X-CSRF-Token"]
        room, invite = self.room(4, visibility="public")
        joined = self.client.post(
            "/api/v1/rooms/join", headers=self.friend, json={"invite_code": invite, "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        self.grant_host_codex_access()
        placed = self.client.put(room + "/codex-seats/C", headers=self.host, json=self.body)
        self.assertEqual(200, placed.status_code, placed.text)
        for headers in (self.host, self.friend):
            submitted = self.client.put(room + "/deck", headers=headers, json={
                "name": "Resume deck", "commander": "Yargle and Multani", "decklist": "99 Swamp",
            })
            self.assertEqual(200, submitted.status_code, submitted.text)

        entered, finish = Event(), Event()
        old_id, new_id = "old-seat-resume-fixture-chat", "fresh-seat-resume-fixture-chat"
        calls = []
        choose_keep = self.provider.choose

        def choose(**request):
            calls.append(request)
            if len(calls) == 1:
                entered.set()
                if not finish.wait(12):
                    raise RuntimeError("fixture waited for the player resume")
                answer, _ = choose_keep(**request)
                return answer, old_id
            answer, _ = choose_keep(**request)
            return answer, new_id

        with patch.object(self.provider, "choose", side_effect=choose):
            started = self.client.post(room + "/start", headers=self.host, json={"first_player": "C"})
            try:
                self.assertEqual(200, started.status_code, started.text)
                game_id = started.json()["game_id"]
                url = "/api/v1/games/" + game_id
                self.assertTrue(entered.wait(8))
                store = self.app.state.runtime.store
                store.remember_codex_thread(game_id, "C", old_id, 1, 0)
                stopped = self.client.post(url + "/stop", headers=self.host, json={"reason": "Fixture pause"})
                self.assertEqual(200, stopped.status_code, stopped.text)
                room_listing = "/api/v1/public/games/" + game_id
                self.assertTrue(self.client.get(room_listing, headers=self.friend).json()["games"][0]["can_rejoin"])
                self.assertFalse(self.client.get(room_listing, headers=watcher).json()["games"][0]["can_rejoin"])
                friend = self.client.get(url, headers=self.friend).json()["game"]
                self.assertEqual(("paused", "B", True, False), (
                    friend["status"], friend["seat"], friend["can_resume"], friend["owner"],
                ))
                watched = self.client.post(room_listing + "/watch", headers=watcher, json={})
                self.assertEqual(200, watched.status_code, watched.text)
                spectator = self.client.get(url, headers=watcher).json()["game"]
                self.assertTrue(spectator["spectator"])
                self.assertFalse(spectator["can_resume"])
                denied = self.client.post(url + "/resume", headers=watcher, json={})
                self.assertEqual(403, denied.status_code, denied.text)
                self.assertEqual(1, len(calls))

                resumed = self.client.post(url + "/resume", headers=self.friend, json={})
                self.assertEqual(200, resumed.status_code, resumed.text)
                game = resumed.json()["game"]
                self.assertEqual(("active", "B", False), (game["status"], game["seat"], game["can_stop"]))
                denied_stop = self.client.post(url + "/stop", headers=self.friend, json={"reason": "Not the host"})
                self.assertEqual(403, denied_stop.status_code, denied_stop.text)
                repeated = self.client.post(url + "/resume", headers=self.host, json={})
                self.assertEqual(200, repeated.status_code, repeated.text)
                with self.assertRaises(StoreConflict):
                    store.remember_codex_thread(game_id, "C", old_id, 1, 0)
                with closing(sqlite3.connect(self.db)) as db:
                    self.assertEqual((None, 1), db.execute(
                        "SELECT thread_id, thread_generation FROM room_codex_seats WHERE seat='C'"
                    ).fetchone())
            finally:
                finish.set()
            self.wait_for_game(url, lambda game: game["commands"] == 1)

        self.assertEqual(2, len(calls))
        self.assertEqual([None, None], [call["thread_id"] for call in calls])
        for call in calls:
            self.assertIn(PILOT_INSTRUCTIONS, call["prompt"])
            self.assertNotIn("warm_prompt", call)
            prompt = json.loads(call["prompt"].splitlines()[-1])
            self.assertEqual("C", prompt["seat"])
            self.assertEqual(_PROFILE, prompt["advisory_profile"])
            self.assertIn("players", prompt["game"])
            self.assertTrue(prompt["offers"])
            self.assertNotIn("capability", prompt)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual((new_id, 1), db.execute(
                "SELECT thread_id, thread_generation FROM room_codex_seats WHERE seat='C'"
            ).fetchone())

    def test_unusable_choices_pause_and_resume_the_exact_record_with_a_new_chat(self):
        calls = []
        choose_keep = self.provider.choose
        first_thread, retry_thread, resumed_thread = "first-pilot-chat", "retry-pilot-chat", "resumed-pilot-chat"

        def choose(**request):
            calls.append(request)
            if len(calls) <= 3:
                return {"action_index": -1, "choices_json": "{}"}, (first_thread if len(calls) < 3 else retry_thread)
            answer, _ = choose_keep(**request)
            return answer, resumed_thread

        with patch.object(self.provider, "choose", side_effect=choose):
            game_url = self.start_bot_game()
            game_id = game_url.rsplit("/", 1)[-1]
            paused = self.wait_for_game(game_url, lambda game: game["status"] == "paused")
            self.assertTrue(paused["can_resume"])
            self.assertEqual(0, paused["commands"])
            self.assertEqual({
                "kind": "codex_pilot",
                "label": "Codex seat B paused because Codex did not return a usable choice after 3 attempts.",
            }, paused["pause_reason"])
            with closing(sqlite3.connect(self.db)) as db:
                record_path = Path(db.execute("SELECT record_path FROM games WHERE game_id=?", (game_id,)).fetchone()[0])
                self.assertEqual((1, 3, retry_thread, 1), db.execute(
                    "SELECT call_limit, calls_used, thread_id, thread_generation FROM room_codex_seats"
                ).fetchone())
            manifest = json.loads((record_path / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual({
                "kind": "administrative_stop", "source": "codex_pilot", "label": paused["pause_reason"]["label"],
            }, manifest["pause_reason"])
            with CardDatabase(DB_PATH) as catalog:
                replay = replay_record(record_path, catalog, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(replay["expected_state_hash"], replay["final_state_hash"])

            resumed = self.client.post(game_url + "/resume", headers=self.host, json={})
            self.assertEqual(200, resumed.status_code, resumed.text)
            self.wait_for_game(game_url, lambda game: game["commands"] == 1)

        self.assertEqual([None, first_thread, None, None], [call["thread_id"] for call in calls])
        self.assertNotIn("retry", json.loads(calls[-1]["prompt"].splitlines()[-1]))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual((1, 4, resumed_thread, 2), db.execute(
                "SELECT call_limit, calls_used, thread_id, thread_generation FROM room_codex_seats"
            ).fetchone())

    def test_owner_resumes_legacy_pause_with_new_thread_and_fences_the_old_reservation(self):
        from server.store import StoreConflict

        entered = Event()
        finish = Event()
        old_id, new_id = "old-fixture-chat", "new-fixture-chat"
        requests = []
        configured_choice = self.provider.choose

        def choose(**request):
            requests.append(request)
            first = len(requests) == 1
            if first:
                entered.set()
                if not finish.wait(10):
                    raise RuntimeError("fixture waited for cutover")
            answer, _thread = configured_choice(**request)
            return answer, old_id if first else new_id

        with patch.object(self.provider, "choose", side_effect=choose):
            game_url = self.start_bot_game()
            try:
                self.assertTrue(entered.wait(8))
                game_id = game_url.rsplit("/", 1)[-1]
                runtime = self.app.state.runtime
                runtime.store.remember_codex_thread(game_id, "B", old_id, 1, 0)
                actor = self.client.portal.call(runtime.actor, game_id)
                self.client.portal.call(partial(actor.pause, "Legacy Codex budget stop", kind="codex_call_budget"))
                paused = self.wait_for_game(game_url, lambda game: game["status"] == "paused")
                self.assertTrue(paused["can_resume"])
                forbidden = self.client.post(game_url + "/resume", headers=self.friend, json={})
                self.assertIn(forbidden.status_code, {403, 404})
                resumed = self.client.post(game_url + "/resume", headers=self.host, json={})
                self.assertEqual(200, resumed.status_code, resumed.text)
                self.assertEqual("active", resumed.json()["game"]["status"])
                with self.assertRaises(StoreConflict):
                    runtime.store.remember_codex_thread(game_id, "B", old_id, 1, 0)
                runtime.store.release_codex_call(game_id, "B", 1, 0)
                with closing(sqlite3.connect(self.db)) as db:
                    self.assertEqual((1, None, 1), db.execute(
                        "SELECT calls_used, thread_id, thread_generation FROM room_codex_seats"
                    ).fetchone())
            finally:
                finish.set()
            self.wait_for_game(game_url, lambda game: game["commands"] == 1)
        self.assertEqual(2, len(requests))
        self.assertEqual([None, None], [request["thread_id"] for request in requests])
        for request in requests:
            prompt = json.loads(request["prompt"].splitlines()[-1])
            self.assertEqual("B", prompt["seat"])
            self.assertNotIn("capability", prompt)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual((2, new_id, 1), db.execute(
                "SELECT calls_used, thread_id, thread_generation FROM room_codex_seats"
            ).fetchone())
