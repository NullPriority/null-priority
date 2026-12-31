"""Local CPU seats exercise the application boundary, including in-flight pauses."""

from __future__ import annotations

import asyncio
import os
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from common import DB_PATH
from quorune import deck_list_fingerprint, parse_deck_text
from quorune.pilot import PilotResponse
from quorune.protocol import PROTOCOL_VERSION
from server import ServerSettings, create_app
from server.app import ProjectionHub
from server.local_ai import _local_seats, run_local_ai


_DECK = {"name": "Guest test", "commander": "Yargle and Multani", "decklist": "99 Swamp"}


class LocalAIServerTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        static = root / "static"
        static.mkdir()
        (static / "index.html").write_text("<title>Local AI test</title>", encoding="utf-8")
        self.settings = ServerSettings(
            card_db=DB_PATH, database=root / "server.sqlite3", game_root=root / "games",
            static_dir=static, card_snapshot_dir=root / "snapshots", image_cache=root / "images",
        )
        self.enterContext(patch("server.app.prepare_first_duel", new_callable=AsyncMock))
        self.enterContext(patch("server.data.CardImageCache.prefetch", new_callable=AsyncMock))
        for target in (
            "server.codex_pilot_provider.CodexPilotProvider",
            "server.codex_lobby.CodexLobby.require_provider",
            "server.codex_lobby.CodexLobby.catalog",
            "quorune.pilot.SubprocessJsonPilot.decide",
        ):
            stub = self.enterContext(patch(target, side_effect=AssertionError("Unexpected model request")))
            self.addCleanup(stub.assert_not_called)
        self.runtime = self.enterContext(ExitStack())
        self.client = self.runtime.enter_context(TestClient(create_app(self.settings)))
        self.host = self.guest("Host", "1" * 32)

    def guest(self, name, tab):
        headers = {"X-Commander-Tab": tab}
        response = self.client.post("/api/v1/guests", headers=headers, json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        return {**headers, "X-CSRF-Token": response.json()["csrf_token"]}

    def room(self, count):
        response = self.client.post("/api/v1/rooms", headers=self.host, json={
            "seed": 17, "visibility": "invite", "player_count": count,
        })
        self.assertEqual(201, response.status_code, response.text)
        return "/api/v1/rooms/" + response.json()["room"]["room_id"], response.json()["invite_code"]

    def start(self, seats, *, observe=False, levels=None):
        levels = levels or {}
        room, _ = self.room(len(seats) + 1)
        for seat in seats + ("A" if observe else ""):
            placed = self.client.put(room + "/local-ai-seats/" + seat, headers=self.host, json={
                **_DECK, "replace_own_seat": seat == "A",
                **({"difficulty": levels[seat]} if seat in levels else {}),
            })
            self.assertEqual(200, placed.status_code, placed.text)
            view = placed.json()["room"]
            row = next(item for item in view["seats"] if item["seat"] == seat)
            self.assertTrue(row["local_ai"] and row["codex"] and row["ready"])
            self.assertEqual(levels.get(seat, 4), row["local_ai_difficulty"])
            self.assertEqual(f"Local AI {seat}", row["display_name"])
            self.assertIsNone(row["guest_id"])
            self.assertNotIn("codex_speed", row)
        if not observe:
            submitted = self.client.put(room + "/deck", headers=self.host, json=_DECK)
            self.assertEqual(200, submitted.status_code, submitted.text)
        response = self.client.post(room + "/start", headers=self.host, json={"first_player": "B"})
        self.assertEqual(200, response.status_code, response.text)
        return "/api/v1/games/" + response.json()["game_id"]

    def wait_for(self, url, predicate):
        until = monotonic() + 25
        while monotonic() < until:
            response = self.client.get(url + "/state?full=true", headers=self.host)
            self.assertEqual(200, response.status_code, response.text)
            state = response.json()
            if predicate(state["game"]):
                return state
            sleep(.05)
        self.fail(f"Match did not reach the expected boundary: {state['game']}")

    def test_campaign_visibility_is_optional_and_never_changes_direct_entry(self):
        from dataclasses import replace

        with patch.object(os, "environ", {**os.environ, "MTG_SHOW_CAMPAIGN": "1"}):
            self.assertTrue(ServerSettings.from_environment().show_campaign)
        self.assertFalse(self.client.get("/api/v1/system").json()["browser"]["show_campaign"])
        for path in ("/duel", "/duel/"):
            response = self.client.get(path, follow_redirects=False)
            self.assertEqual((307, "/tabletop#/duel"), (response.status_code, response.headers["location"]))
            self.assertEqual(200, self.client.get(path).status_code)
        self.assertEqual("/#/campaign", self.client.get("/campaign", follow_redirects=False).headers["location"])
        self.runtime.close()
        with TestClient(create_app(replace(self.settings, show_campaign=True))) as visible:
            self.assertTrue(visible.get("/api/v1/system").json()["browser"]["show_campaign"])
            self.assertEqual(200, visible.get("/campaign").status_code)

    def test_public_starters_are_anonymous_and_only_supply_deck_choices(self):
        runtime = self.client.app.state.runtime
        with patch.object(runtime.room_rules, "_warm_registered", new_callable=AsyncMock) as warm:
            first = self.client.get("/api/v1/local-ai/decks")
            self.assertEqual(200, first.status_code)
            self.assertEqual(first.json(), self.client.get("/api/v1/local-ai/decks").json())
            rows = first.json()["decks"]
            self.assertGreaterEqual(len(rows), 5)
            self.assertEqual(len(rows), len({d["cid"] for d in rows}))
            for row in rows:
                self.assertEqual(set(row), {"name", "cid", "commander", "style", "plan", "bracket", "list"})
                self.assertEqual(100, parse_deck_text(row["list"], commander=row["commander"]).total_cards())
            deadline = monotonic() + 6
            while not warm.await_count and monotonic() < deadline:
                sleep(.02)
            warm.assert_awaited_once()
            self.assertEqual(2, len(warm.await_args.args[0]))

    def test_repeat_duel_reuses_clean_format_and_programs_but_starts_fresh_games(self):
        from server import app, room_admission, room_rules

        # Deliberate mirror match. The same owner submitted the same frozen
        # list for both seats. Each match must still own its game and record.
        with (patch.object(room_admission, "commander_issues", wraps=room_admission.commander_issues) as validate,
              patch.object(room_rules, "assess_deck", wraps=room_rules.assess_deck) as review,
              patch.object(app, "_deck_format_matches", wraps=app._deck_format_matches) as checked_again,
              patch.object(app, "assess_deck", wraps=app.assess_deck) as analyzed_again):
            one = self.start("B")
            two = self.start("B")
            self.assertNotEqual(one, two)
            self.assertEqual(1, validate.call_count)
            self.assertEqual(1, review.call_count)
            checked_again.assert_not_called()
            analyzed_again.assert_not_called()
        for url in (one, two):
            game = self.client.get(url + "/state?full=true", headers=self.host).json()["game"]
            self.assertEqual("random", game["table_map"])

    def test_changed_stored_deck_under_same_id_is_rechecked_at_start(self):
        from server import app, store
        room, _ = self.room(2)
        self.client.put(room + "/deck", headers=self.host, json=_DECK).raise_for_status()
        self.client.put(room + "/local-ai-seats/B", headers=self.host, json=_DECK).raise_for_status()
        obtain = store.ServerStore.start_spec

        def stale(*args, **kwargs):
            spec = obtain(*args, **kwargs)
            # A source with identical Oracle names can still have a different size.
            spec.decks["A"].entries[-1].quantity += 1
            return spec

        with (patch.object(store.ServerStore, "start_spec", stale),
              patch.object(app, "_deck_format_matches", wraps=app._deck_format_matches) as rechecked):
            denied = self.client.post(room + "/start", headers=self.host, json={"first_player": "A"})
            self.assertEqual(409, denied.status_code, denied.text)
            self.assertIn("new format check", denied.text)
            self.assertGreater(rechecked.call_count, 0)
        self.assertIsNone(self.client.get(room, headers=self.host).json()["room"]["game_id"])

    def test_assignment_requires_host_and_preserves_existing_seats_and_deck_checks(self):
        other = self.guest("Guest", "2" * 32)
        self.host["X-CSRF-Token"] = other["X-CSRF-Token"]
        room, invite = self.room(4)
        joined = self.client.post("/api/v1/rooms/join", headers=other, json={"invite_code": invite, "seat": "B"})
        self.assertEqual(200, joined.status_code, joined.text)
        route = room + "/local-ai-seats/"
        self.assertEqual(403, self.client.put(route + "C", headers=other, json=_DECK).status_code)
        self.assertEqual(409, self.client.put(route + "B", headers=self.host, json=_DECK).status_code)
        self.assertEqual(409, self.client.put(route + "A", headers=self.host, json=_DECK).status_code)
        failed = self.client.put(route + "A", headers=self.host, json={
            **_DECK, "replace_own_seat": True, "decklist": "2 Swamp",
        })
        self.assertEqual(409, failed.status_code, failed.text)
        bad = self.client.put(route + "C", headers=self.host, json={**_DECK, "model": "other"})
        self.assertEqual(422, bad.status_code, bad.text)
        rows = self.client.get(room, headers=self.host).json()["room"]["seats"]
        self.assertTrue(rows[0]["mine"])
        self.assertEqual("Guest", rows[1]["display_name"])
        self.assertFalse(any(row.get("local_ai") for row in rows))
        self.assertFalse(any("local_ai_difficulty" in row for row in rows))

    def test_preload_is_scoped_to_the_submitter_and_host_selected_local_seats(self):
        other = self.guest("Guest", "2" * 32)
        self.host["X-CSRF-Token"] = other["X-CSRF-Token"]
        room, invite = self.room(4)
        path = room + "/artwork/preload"
        self.assertEqual(403, self.client.get(path, headers=other).status_code)
        self.client.post("/api/v1/rooms/join", headers=other,
                         json={"invite_code": invite, "seat": "B"}).raise_for_status()
        self.client.put(room + "/local-ai-seats/C", headers=self.host, json=_DECK).raise_for_status()
        lobby = self.client.get(path, headers=self.host).raise_for_status()
        self.assertEqual("private, no-store", lobby.headers["cache-control"])
        originals = lobby.json()["originals"]
        self.assertEqual(2, len(originals))
        self.assertEqual(sorted(set(originals)), originals)
        self.assertTrue(all(url.endswith("size=png&face=0&preview=true&preview_width=976") for url in originals))
        self.assertEqual([], self.client.get(path, headers=other).json()["originals"])
        self.client.put(room + "/deck", headers=other, json={
            **_DECK, "decklist": "99 Forest", "import_visibility": "session",
        }).raise_for_status()
        other_urls = self.client.get(path, headers=other).json()["originals"]
        self.assertEqual(2, len(other_urls))
        self.assertEqual(1, len(set(other_urls) & set(originals)))
        self.assertEqual(originals, self.client.get(path, headers=self.host).json()["originals"])
        # A later host cannot see the original submitter's bot list just
        # because the room belongs to them now.
        runtime = self.client.app.state.runtime
        with runtime.store._connection(write=True) as db:
            db.execute("UPDATE rooms SET owner_guest_id=(SELECT guest_id FROM room_seats "
                       "WHERE room_id=? AND seat='B') WHERE room_id=?", (room.split("/")[-1],) * 2)
        self.assertEqual([], self.client.get(path, headers=self.host).json()["originals"])
        self.assertEqual(other_urls, self.client.get(path, headers=other).json()["originals"])

    def test_host_selected_public_ai_preload_tracks_the_selected_public_revision(self):
        author = self.guest("Author", "2" * 32)
        self.host["X-CSRF-Token"] = author["X-CSRF-Token"]
        store = self.client.app.state.runtime.store
        owner = self.client.get("/api/v1/me", headers=author).json()["guest"]["guest_id"]
        deck = parse_deck_text(_DECK["decklist"], commander=_DECK["commander"], name="Published")
        saved = store.save_library_deck(
            owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None, public=True,
        )
        room, _ = self.room(2)
        self.client.put(room + "/local-ai-seats/B", headers=self.host, json={
            "name": deck.name, "public_deck_id": saved["id"],
        }).raise_for_status()
        path = room + "/artwork/preload"
        self.assertEqual(2, len(self.client.get(path, headers=self.host).json()["originals"]))
        store.delete_saved_deck(owner, saved["id"])
        self.assertEqual([], self.client.get(path, headers=self.host).json()["originals"])

    def test_difficulty_is_a_strict_local_setting_and_legacy_seats_get_the_default(self):
        room, _ = self.room(2)
        route = room + "/local-ai-seats/B"
        for value in (True, False, 0, 6, "2", 2.0, 2.5, None):
            with self.subTest(difficulty=value):
                denied = self.client.put(route, headers=self.host, json={**_DECK, "difficulty": value})
                self.assertEqual(422, denied.status_code, denied.text)
        placed = self.client.put(route, headers=self.host, json={**_DECK, "difficulty": 2})
        self.assertEqual(200, placed.status_code, placed.text)
        rows = self.client.get(room, headers=self.host).json()["room"]["seats"]
        self.assertNotIn("local_ai_difficulty", rows[0])
        self.assertEqual(2, rows[1]["local_ai_difficulty"])
        self.assertNotIn("reasoning_effort", rows[1])
        # An existing installation stores 'none' in this field on its old Local AI rows.
        store = self.client.app.state.runtime.store
        with store._connection(write=True) as db:
            db.execute("UPDATE room_codex_seats SET reasoning_effort='none' WHERE room_id=? AND seat='B'",
                       (room.rsplit("/", 1)[-1],))
        legacy = self.client.get(room, headers=self.host).json()["room"]["seats"][1]
        self.assertEqual(4, legacy["local_ai_difficulty"])
        self.assertEqual(rows[1]["deck"], legacy["deck"])
        self.assertNotIn("codex_speed", legacy)

    def test_admin_local_accounts_are_distinct_inert_and_grouped_by_difficulty(self):
        game = self.start("BCD", levels={"B": 5, "C": 5, "D": 1}).rsplit("/", 1)[1]
        store = self.client.app.state.runtime.store
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES ('users','View users','[\"admin.manage_roles\",\"account.read\"]')")
            db.execute("""INSERT INTO access_grants(guest_id,role_id)
                SELECT owner_guest_id,'users' FROM rooms WHERE game_id=?""", (game,))
            players = db.execute("""SELECT u.guest_id,u.display_name,u.is_system_account,u.revoked_at
                FROM rooms r JOIN room_seats s USING(room_id)
                JOIN guest_sessions u ON u.guest_id=s.guest_id WHERE r.game_id=? ORDER BY s.seat""", (game,)).fetchall()
        self.assertEqual(len({row[0] for row in players}), 4)
        self.assertEqual([row[1] for row in players], ["Host", "local-ai-5", "local-ai-5", "local-ai-1"])
        self.assertTrue(all(row[2] and row[3] is not None for row in players[1:]))
        response = self.client.get("/api/v1/admin/dashboard", headers=self.host).json()
        self.assertEqual([p["name"] for p in response["users"]], ["Host"])
        self.assertEqual(response["games"][0]["local_ai_seats"], {"B": 5, "C": 5, "D": 1})
        public = self.client.get("/api/v1/admin/matches/" + game, headers=self.host).json()["game"]
        bots = public["participants"][1:]
        self.assertEqual([p["system_account"] for p in bots], ["local-ai-5", "local-ai-5", "local-ai-1"])
        self.assertTrue(all(p["kind"] == "local_ai" and p["online"] is None and "guest_id" not in p for p in bots))

    def test_navigator_uses_separate_local_seats_and_preserves_strategist(self):
        from quorune.local_ai import LocalPilot
        from quorune.local_ai_next import NextPilot
        from server.local_ai import _pilot_for_level

        self.assertIs(type(_pilot_for_level(difficulty=4, cancelled=lambda: False)), LocalPilot)
        calls = []
        choose = NextPilot.decide

        def trace(pilot, observation, decision, memory):
            calls.append((observation["principal"], pilot, "cap" in decision))
            return choose(pilot, observation, decision, memory)

        with patch.object(NextPilot, "decide", trace):
            levels = {"B": 5, "C": 4, "D": 5}
            game = self.start("BCD", levels=levels)
            self.wait_for(game, lambda g: g["pending_principals"] == ["pilot:A"])
        store = self.client.app.state.runtime.store
        self.assertEqual(levels, _local_seats(store, game.split("/")[-1]))
        pilots = {seat: pilot for seat, pilot, _ in calls}
        self.assertEqual({"pilot:B", "pilot:D"}, set(pilots))
        self.assertIsNot(pilots["pilot:B"].history, pilots["pilot:D"].history)
        self.assertFalse(any(cap for _, _, cap in calls))

    def test_guest_plays_real_human_priority_after_three_ai_seats(self):
        game = self.start("BCD")
        state = self.wait_for(game, lambda g: g["pending_principals"] == ["pilot:A"])
        packet = state["packet"]
        decision = packet["decision"]
        self.assertEqual(("pilot:A", "mulligan.declare"), (packet["principal"], decision["kind"]))
        keep = self.client.post(game + "/commands", headers=self.host, json={
            "protocol_version": PROTOCOL_VERSION, "game_id": game.split("/")[-1],
            "command_id": "human-keep", "decision_id": decision["id"], "action_id": "keep",
            "capability": decision["cap"], "expected_view_revision": packet["view_revision"], "choices": {},
        })
        self.assertTrue(keep.json()["receipt"]["ok"], keep.text)
        # The guest keeps the usual priority stops, even on an AI opponent's turn.
        priority = self.wait_for(game, lambda g: g["turn_sequence"] and g["pending_principals"] == ["pilot:A"])
        view = priority["packet"]
        turn = view["decision"]
        self.assertEqual(("priority", "A"), (turn["kind"], turn["actor"]))
        self.assertTrue(priority["game"]["can_stop"])
        self.assertNotIn("codex_seats", priority["game"])
        passed = {
            "protocol_version": PROTOCOL_VERSION, "game_id": game.split("/")[-1],
            "command_id": "human-pass", "decision_id": turn["id"],
            "action_id": next(a["id"] for a in turn["legal_actions"] if a["action"] == "pass"),
            "capability": turn["cap"], "expected_view_revision": view["view_revision"], "choices": {},
        }
        for replayed in (False, True):
            receipt = self.client.post(game + "/commands", headers=self.host, json=passed).json()["receipt"]
            self.assertTrue(receipt["ok"])
            self.assertEqual(replayed, receipt["replayed"])
        with self.client.app.state.runtime.store._connection() as db:
            self.assertEqual([(0, None)] * 3, [
                tuple(row) for row in db.execute("SELECT calls_used, thread_id FROM room_codex_seats")
            ])

    def test_saved_deck_ownership_and_frozen_local_seat_assignment(self):
        other = self.guest("Guest", "2" * 32)
        self.host["X-CSRF-Token"] = other["X-CSRF-Token"]
        store = self.client.app.state.runtime.store
        room, _ = self.room(2)
        route = room + "/local-ai-seats/B"
        deck = parse_deck_text(_DECK["decklist"], commander=_DECK["commander"], name="Unlisted")
        for headers in (other, self.host):
            owner = self.client.get("/api/v1/me", headers=headers).json()["guest"]["guest_id"]
            saved = store.save_library_deck(owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
            placed = self.client.put(route, headers=self.host, json={"name": deck.name, "saved_deck_id": saved["id"]})
            if headers is other:
                self.assertEqual(404, placed.status_code, placed.text)
            else:
                self.assertEqual(200, placed.status_code, placed.text)
                slot = placed.json()["room"]["seats"][1]
                self.assertTrue(slot["local_ai"] and slot["ready"])
                self.assertNotEqual(saved["id"], slot["deck"]["deck_id"])
                self.assertEqual(deck.name, slot["deck"]["name"])
        occupied = self.client.put(route, headers=self.host, json=_DECK)
        self.assertEqual(409, occupied.status_code, occupied.text)

    def test_observer_pause_resume_fences_late_work_at_unchanged_revision(self):
        from quorune.local_ai import LocalPilot

        started, release = Event(), Event()
        calls = []
        definition_counts = []
        levels = {"A": 1, "B": 2, "C": 3, "D": 4}
        decide = LocalPilot.decide

        def delayed(pilot, observation, decision, memory):
            calls.append((observation["principal"], observation["view_revision"], decision["id"], pilot.difficulty))
            definition_counts.append(len(observation.get("defs", ())))
            if len(calls) == 1:
                started.set()
                release.wait(15)
                return PilotResponse(action_id="keep")
            return decide(pilot, observation, decision, memory)

        with patch.object(LocalPilot, "decide", delayed), patch("server.local_ai._WORKER_TIMEOUT", 20):
            game = self.start("BCD", observe=True, levels=levels)
            try:
                self.assertTrue(started.wait(5))
                state = self.wait_for(game, lambda g: g["can_stop"])
                self.assertTrue(state["game"]["owner"] and state["game"]["spectator"])
                self.assertEqual("spectator", state["packet"]["principal"])
                self.assertIsNone(state["packet"]["decision"])
                self.assertEqual(403, self.client.post(game + "/commands", headers=self.host, json={}).status_code)
                paused = self.client.post(game + "/stop", headers=self.host, json={})
                self.assertTrue(paused.json()["game"]["can_resume"], paused.text)
                resumed = self.client.post(game + "/resume", headers=self.host, json={})
                self.assertEqual("active", resumed.json()["game"]["status"])
            finally:
                release.set()
            self.wait_for(game, lambda g: g["commands"] >= 8 and len({c[0] for c in calls}) == 4)
            self.assertEqual(calls[0], calls[1])
            self.assertGreater(definition_counts[0], 0)
            self.assertEqual(definition_counts[0], definition_counts[1])
            self.assertEqual({(f"pilot:{s}", level) for s, level in levels.items()}, {(c[0], c[3]) for c in calls})
            self.assertEqual(200, self.client.post(game + "/stop", headers=self.host, json={}).status_code)

    def test_deliberately_invalid_choices_pause_then_reload_and_resume(self):
        from quorune.local_ai import LocalPilot

        invalid = PilotResponse(action_id="keep", choices={"unrequested": "private field"})
        with patch.object(LocalPilot, "decide", return_value=invalid) as policy:
            game = self.start("B", levels={"B": 2})
            stopped = self.wait_for(game, lambda g: g["status"] == "paused")
            self.assertEqual(2, policy.call_count)
            self.assertEqual("invalid_choices", policy.call_args.args[0]["retry"]["error"])
            self.assertNotIn("cap", policy.call_args.args[1])
            self.assertIn("Local AI B", stopped["game"]["pause_reason"]["label"])
            self.assertNotIn("private field", str(stopped["game"]["pause_reason"]))
            self.assertEqual(0, stopped["game"]["commands"])
        cookies = self.client.cookies
        self.runtime.close()
        self.client = self.runtime.enter_context(TestClient(create_app(self.settings)))
        self.client.cookies.update(cookies)
        restored = []
        decide = LocalPilot.decide

        def remember(pilot, *args):
            restored.append(pilot.difficulty)
            return decide(pilot, *args)

        store = self.client.app.state.runtime.store
        game_id = game.rsplit("/", 1)[-1]
        self.assertEqual({"B": 2}, _local_seats(store, game_id))
        self.assertEqual({}, store.game_codex_seats(game_id))
        with patch.object(LocalPilot, "decide", remember):
            resumed = self.client.post(game + "/resume", headers=self.host, json={})
            self.assertEqual(200, resumed.status_code, resumed.text)
            self.wait_for(game, lambda g: g["commands"] and g["pending_principals"] == ["pilot:A"])
        self.assertEqual({2}, set(restored))


class LocalAIRunnerTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.hub = ProjectionHub()
        self.submitted = []
        self.pauses = []
        self.bound = True
        self.packet = {
            "principal": "pilot:A", "view_revision": 10,
            "state": {"turn": {"seq": 2}, "players": {"A": {}, "B": {}}},
            "decision": {
                "id": "choice", "kind": "priority", "actor": "A", "allow": ["activate", "pass"],
                "cap": "private-grant", "legal_actions": [
                    {"action": "activate", "id": "tap"}, {"action": "pass", "id": "pass"},
                ],
            },
        }
        self.actor = SimpleNamespace(
            game_id="table", inspect=self.inspect, observe=self.observe, command=self.command, pause=self.pause,
            pilot_decision_is_current=AsyncMock(return_value=True), drop_projection_cursor=AsyncMock(),
        )

    async def inspect(self):
        return {"status": "active", "state_revision": self.packet["view_revision"], "pending_principals": ["pilot:A"]}

    async def observe(self, principal, **options):
        return {"lifecycle": await self.inspect(), "packet": self.packet}

    async def command(self, principal, envelope, *, admit):
        admit()
        self.submitted.append(envelope.action_id)
        self.packet["view_revision"] += 1
        self.hub.notify(self.actor.game_id)
        if envelope.action_id == "pass":
            self.bound = False
        return SimpleNamespace(ok=True, state_changed=True, replayed=False)

    async def pause(self, label, *, admit):
        admit()
        self.pauses.append(label)
        self.bound = False
        return {"changed": True}

    async def drive(self, decide, *, enrich=lambda _: None):
        self.pilot_levels = []

        def factory(*, difficulty, cancelled):
            self.pilot_levels.append(difficulty)
            return SimpleNamespace(decide=decide)

        await asyncio.wait_for(run_local_ai(
            self.actor, self.hub, {"A": 2}, factory,
            enrich=enrich, bound=lambda: self.bound,
        ), timeout=3)

    async def test_slow_actor_observation_does_not_consume_the_worker_watchdog(self):
        async def expensive_grant(principal, **options):
            await asyncio.sleep(.18)
            return await self.observe(principal, **options)

        self.actor.observe = expensive_grant
        with patch("server.local_ai._WORKER_TIMEOUT", .12):
            await self.drive(lambda *_: PilotResponse(action_id="pass"))
        self.assertEqual(["pass"], self.submitted)
        self.assertFalse(self.pauses)
        self.assertEqual([2], self.pilot_levels)

    async def test_slow_card_enrichment_does_not_expire_a_fresh_worker(self):
        def busy_catalog(view):
            sleep(.23)
            view["prepared"] = True

        def choose(view, *_):
            self.assertTrue(view["prepared"])
            return PilotResponse(action_id="pass")

        with patch("server.local_ai._WORKER_TIMEOUT", .12):
            await self.drive(choose, enrich=busy_catalog)
        self.assertEqual(["pass"], self.submitted)
        self.assertEqual([2], self.pilot_levels)
        self.assertFalse(self.pauses)

    async def test_preparation_timeout_replaces_owner_before_any_pilot_call(self):
        release = Event()
        invoked = []

        def enrich(_):
            release.wait(2)

        def choose(*args):
            invoked.append(True)
            return PilotResponse(action_id="pass")

        try:
            with patch("server.local_ai._PREPARE_TIMEOUT", .1):
                await self.drive(choose, enrich=enrich)
        finally:
            release.set()
        self.assertEqual([2, 2], self.pilot_levels)
        self.assertTrue(self.pauses)
        self.assertFalse(invoked)
        self.assertFalse(self.submitted)

    async def test_repeated_unchanged_activation_replans_before_submission(self):
        def choose(view, decision, memory):
            retry = view.get("retry", {}).get("error")
            return PilotResponse(action_id="pass" if retry == "repeated activation" else "tap")

        await self.drive(choose)
        self.assertEqual(["tap"] * 3 + ["pass"], self.submitted)
        self.assertFalse(self.pauses)

    async def test_empty_mandatory_catalog_stops_visibly(self):
        self.packet["decision"].update(kind="semantic.choice", allow=["choose"], legal_actions=[])
        await self.drive(lambda *_: self.fail("No choices were issued"))
        self.assertEqual(1, len(self.pauses))
        self.assertIn("decision unavailable", self.pauses[0])
        self.assertNotIn("private-grant", self.pauses[0])
        self.assertFalse(self.submitted)

    async def test_unavailable_grant_is_reobserved_and_bounded(self):
        self.actor.pilot_decision_is_current.return_value = False
        await self.drive(lambda *_: PilotResponse(action_id="pass"))
        self.assertEqual(2, self.actor.pilot_decision_is_current.await_count)
        self.assertFalse(self.submitted)
        self.assertIn("grant unavailable", self.pauses[0])

    async def test_revoked_actor_rejects_command_already_queued_for_admission(self):
        async def revoke(*args, **kwargs):
            self.bound = False
            return await self.command(*args, **kwargs)

        self.actor.command = revoke
        await self.drive(lambda *_: PilotResponse(action_id="pass"))
        self.assertEqual(([], []), (self.submitted, self.pauses))
        self.actor.drop_projection_cursor.assert_awaited_once()

    async def test_watchdog_discards_late_reply_without_blocking_game_owner(self):
        release = Event()

        def late(*_):
            release.wait(2)
            return PilotResponse(action_id="pass")

        try:
            with patch("server.local_ai._WORKER_TIMEOUT", .1):
                await self.drive(late)
        finally:
            release.set()
        self.assertIn("decision timeout", self.pauses[0])
        self.assertFalse(self.submitted)
        self.assertEqual([2, 2], self.pilot_levels)

    async def test_optional_loop_offer_and_consent_use_their_own_ballots(self):
        self.actor.inspect = AsyncMock(return_value={**await self.inspect(), "loop_pending": True})
        for stage, proposer, expected in (("offer", "A", {"cancel": True}), ("consent", "B", {"pass_repeats": 7})):
            self.bound = True
            answers = []

            async def shortcut(principal, response=None, *, admit=None):
                if response is None:
                    return {"id": "ballot", "stage": stage, "proposer": proposer, "target": "A",
                            "revision": 10, "max_repeats": 9, "repeat_count": 7, "opponents": ["A"], "responses": {}}
                admit()
                answers.append((principal, response))
                self.bound = False

            self.actor.loop_shortcut = shortcut
            await self.drive(lambda *_: self.fail("A ballot is independent of normal decisions"))
            self.assertEqual([("pilot:A", {"id": "ballot", **expected})], answers)
            self.assertFalse(self.submitted)

    async def test_delegated_choice_skips_concession_only_grant_and_closes_cursors(self):
        hub, submissions, dropped = ProjectionHub(), [], []

        class Controller:
            def __init__(self, *, cancelled, difficulty):
                self.cancelled = cancelled
                self.difficulty = difficulty

            def decide(self, observation, decision, memory):
                self_identity = observation["principal"], decision["actor"]
                if self_identity != ("pilot:B", "A") or self.difficulty != 3 or self.cancelled() or "cap" in decision:
                    raise AssertionError("Wrong principal or observation")
                return PilotResponse(action_id="pass")

        class Actor:
            game_id = "table"

            async def inspect(self):
                return {"status": "complete" if submissions else "active", "state_revision": 10,
                        "pending_principals": ["pilot:A", "pilot:B"]}

            async def observe(self, principal, *, full, cursor_key, include_lifecycle):
                action = "concede" if principal == "pilot:A" else "pass"
                return {"lifecycle": await self.inspect(), "packet": {
                    "principal": principal, "view_revision": 10, "decision": {
                        "id": "choice", "kind": "priority", "actor": "A", "allow": [action],
                        "cap": f"grant-{principal}", "legal_actions": [{"action": action, "id": action}],
                    },
                }}

            async def command(self, principal, envelope, *, admit):
                admit()
                submissions.append((principal, envelope.action_id, envelope.capability))
                return SimpleNamespace(ok=True, state_changed=True, replayed=False)

            async def drop_projection_cursor(self, cursor):
                dropped.append(cursor)

        await asyncio.wait_for(run_local_ai(
            Actor(), hub, {"A": 1, "B": 3}, Controller, enrich=lambda _: None, bound=lambda: True,
        ), timeout=3)
        self.assertEqual([("pilot:B", "pass", "grant-pilot:B")], submissions)
        self.assertEqual(2, len(set(dropped)))
