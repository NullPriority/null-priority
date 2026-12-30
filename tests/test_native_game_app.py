"""Native app continuity through the existing browser room and game routes."""

from __future__ import annotations

import asyncio
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from typing import Any
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from quorune.native_rules import native
from server import ServerSettings, create_app
from server.duel_decks import practice_lists
from server.request_auth import COOKIE_NAME


NATIVE_APP_INPUTS = bool(
    getattr(native, "NativeGameCatalog", None) is not None
    and os.environ.get("NP_NATIVE_CERT_PACK") and os.environ.get("MTG_CARD_DB")
)


class NativeApplicationFixture:
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.pack = Path(os.environ["NP_NATIVE_CERT_PACK"])
        self.contents = json.loads(self.pack.read_bytes())
        self.catalog = native.NativeGameCatalog(self.pack.read_bytes())
        self.settings = ServerSettings(
            card_db=Path(os.environ["MTG_CARD_DB"]),
            database=root / "server.sqlite3",
            game_root=root / "games",
            card_snapshot_dir=root / "card-snapshots",
            static_dir=root / "browser",
            native_game_pack=self.pack,
        )
        self.enterContext(patch("server.app.prepare_first_duel", new_callable=AsyncMock))

    def guest(self, client, name: str) -> dict[str, str]:
        response = client.post("/api/v1/guests", json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def room(self, client, auth, seed: int, *, first_variant: str | None = None, player_count: int | None = None) -> str:
        created = client.post(
            "/api/v1/rooms", headers=auth[0],
            json={"seed": seed, "player_count": player_count or len(auth), "visibility": "public"},
        )
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()["room"]["room_id"]
        self.invite = created.json()["invite_code"]
        for index, header in enumerate(auth[1:], 1):
            joined = client.post("/api/v1/rooms/join", headers=header, json={
                "invite_code": self.invite, "seat": "ABCD"[index],
            })
            self.assertEqual(200, joined.status_code, joined.text)
        for index, header in enumerate(auth):
            self.register_deck(client, room, header, index, first_variant if index == 0 else None)
        return room

    def register_deck(self, client, room, auth, index, variant=None):
        registered = client.put(f"/api/v1/rooms/{room}/deck", headers=auth, json=self.deck(index, variant))
        self.assertEqual(200, registered.status_code, registered.text)

    def deck(self, index, variant=None, *, replace_basic="Mountain"):
        rows = {row["id"]: row["name"] for row in self.contents["cards"]}
        deck = self.contents["decks"][index % 2]
        commander = rows[deck["commander"]]
        main = {rows[row["card"]]: row["quantity"] for row in deck["main"]}
        if variant:
            main[replace_basic] -= 1
            main[variant] = main.get(variant, 0) + 1
        decklist = "Commander:\n1 " + commander + "\n\nMainboard:\n" + "\n".join(
            f"{quantity} {name}" for name, quantity in main.items()
        )
        return {"name": deck["name"], "commander": commander, "decklist": decklist}

    def observe(self, client, game: str, auth) -> dict[str, Any]:
        response = client.get(f"/api/v1/games/{game}/state?full=true", headers=auth)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["packet"]

    def action(self, packet, game, kind, name, *, prefix=None, choices=None):
        decision = packet["decision"]
        self.assertIsNotNone(decision, packet)
        offer = next(
            (row for row in decision["legal_actions"]
             if row["action"] == kind and (prefix is None or row.get("label") == prefix)),
            None,
        )
        self.assertIsNotNone(offer, (decision["kind"], decision["legal_actions"]))
        command = {
            "protocol_version": "3.0", "game_id": game, "command_id": name,
            "decision_id": decision["id"], "action_id": offer["id"], "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": choices or {},
        }
        return command

    def _pass_or_discard(self, pkt, game: str, name: str):
        decision = pkt["decision"]
        if any(row["action"] == "pass" for row in decision["legal_actions"]):
            return self.action(pkt, game, "pass", name)
        choose = next(row for row in decision["legal_actions"] if row["action"] == "choose")
        field = choose["form"]["fields"][0]
        values = [opt["value"] for opt in field["options"][: field["minimum"]]]
        return self.action(pkt, game, "choose", name, choices={field["name"]: values})

    def submit(self, client, game, auth, command):
        response = client.post(f"/api/v1/games/{game}/commands", headers=auth, json=command)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["receipt"]

    def start(self, client, room, auth, *, priority=False):
        settings = {"backend": "native", "first_player": "A"}
        if priority:
            settings["native_priority_controls"] = True
        response = client.post(f"/api/v1/rooms/{room}/start", headers=auth, json=settings)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["game_id"]

    def local_room(self, client, host, *, observer=False):
        created = client.post("/api/v1/rooms", headers=host, json={
            "seed": 7, "player_count": 4, "visibility": "public",
        })
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()["room"]["room_id"]
        for seat in "BCD" + ("A" if observer else ""):
            assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/{seat}", headers=host, json={
                **self.deck(ord(seat) % 2), "replace_own_seat": seat == "A",
            })
            self.assertEqual(200, assigned.status_code, assigned.text)
        if not observer:
            self.register_deck(client, room, host, 0)
        return room, created.json()["invite_code"]

    def wait_for_packet(self, client, game, auth, predicate):
        until = monotonic() + 12
        while True:
            packet = self.observe(client, game, auth)
            if predicate(packet):
                return packet
            if monotonic() >= until:
                self.fail(f"Native Local AI did not reach the expected boundary at revision {packet['view_revision']}")
            sleep(0.05)


@unittest.skipUnless(NATIVE_APP_INPUTS, "requires the native-game extension, approved pack and its pinned card database")
class NativeApplicationTests(NativeApplicationFixture, unittest.TestCase):
    def test_native_priority_controls_and_local_ai_restart_keep_room_authority(self):
        with TestClient(create_app(self.settings)) as client:
            host = self.guest(client, "Native host")
            observer = self.guest(client, "Native observer")
            room, invite = self.local_room(client, host)
            game = self.start(client, room, host, priority=True)
            state = f"/api/v1/games/{game}/state"
            controls = f"/api/v1/games/{game}/priority-holds"
            original = self.observe(client, game, host)
            self.assertEqual("pilot:A", original["principal"])
            self.assertEqual(set("ABCD"), set(original["state"]["players"]))
            self.assertIn("hand", original["state"]["players"]["A"])
            self.assertTrue(all("hand" not in original["state"]["players"][seat] for seat in "BCD"))
            before = client.get(controls, headers=host)
            self.assertEqual(200, before.status_code, before.text)
            edit = {"steps": ["combat"], "seat_steps": {"B": ["upkeep"]}, "preserve_empty": True,
                    "policy": {"version": 1, "expected_revision": before.json()["policy"]["revision"],
                               "request_id": "1" * 32}}
            self.assertEqual(403, client.get(controls, headers=observer).status_code)
            watch = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": invite})
            self.assertEqual(200, watch.status_code, watch.text)
            self.assertEqual(403, client.put(controls, headers=observer, json=edit).status_code)
            public = self.observe(client, game, observer)
            self.assertEqual("spectator", public["principal"])
            self.assertIsNone(public["decision"])
            self.assertTrue(all("hand" not in row for row in public["state"]["players"].values()))

            updated = client.put(controls, headers=host, json=edit)
            self.assertEqual(200, updated.status_code, updated.text)
            accepted = updated.json()
            self.assertEqual("A", accepted["policy"]["seat"])
            self.assertEqual(original["view_revision"], accepted["policy"]["applies_after"]["state_revision"])
            self.assertEqual({"B": ["upkeep"]}, accepted["holds"]["seat_steps"])
            self.assertEqual(accepted, client.put(controls, headers=host, json=edit).json())
            stale = {**edit, "policy": {**edit["policy"], "request_id": "2" * 32}}
            self.assertEqual(409, client.put(controls, headers=host, json=stale).status_code)
            self.assertEqual(original["decision"], self.observe(client, game, host)["decision"])
            self.assertTrue(self.submit(client, game, host, self.action(original, game, "keep", "four-keep"))["ok"])
            pending = self.wait_for_packet(client, game, host, lambda packet: (
                packet["view_revision"] >= original["view_revision"] + 4 and packet["decision"] is not None
            ))
            self.assertEqual("A", pending["decision"]["actor"])
            disk = self.settings.game_root / ".native-games" / game / "native-match.json"
            saved = json.loads(disk.read_bytes())
            self.assertTrue(saved["policy_checkpoint"])
            self.assertEqual("bounded-tactics-v3", saved["pilot_version"])
            self.assertEqual(["B", "C", "D"], saved["local_ai"])
            self.assertNotIn("policy_checkpoint", client.get(state, headers=host).text)

        with TestClient(create_app(self.settings)) as client:
            reopened = client.get(state, headers=host).json()
            self.assertFalse(reopened["game"]["native_pilot_recovery_required"])
            self.assertTrue(reopened["game"]["native_priority_controls"])
            self.assertEqual(pending["view_revision"], reopened["packet"]["view_revision"])
            self.assertEqual(pending["decision"]["id"], reopened["packet"]["decision"]["id"])
            self.assertNotEqual(pending["decision"]["cap"], reopened["packet"]["decision"]["cap"])
            self.assertEqual(accepted["policy"], client.get(controls, headers=host).json()["policy"])

        # The fixture removes only ancillary strategy state from the private save.
        # Reopening must preserve the durable game and put automated play into recovery.
        saved.pop("policy_checkpoint")
        disk.write_text(json.dumps(saved), encoding="utf-8")
        with TestClient(create_app(self.settings)) as client:
            recovery = client.get(state, headers=host).json()
            self.assertTrue(recovery["game"]["native_pilot_recovery_required"])
            self.assertEqual(pending["decision"]["id"], recovery["packet"]["decision"]["id"])
            refused = client.post(f"/api/v1/games/{game}/stop", headers=observer, json={"reason": "No authority"})
            self.assertEqual(403, refused.status_code, refused.text)
            stopped = client.post(f"/api/v1/games/{game}/stop", headers=host, json={"reason": "Recover Local AI"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            resumed = client.post(f"/api/v1/games/{game}/resume", headers=host, json={})
            self.assertEqual(409, resumed.status_code, resumed.text)

    def test_native_local_ai_observer_has_no_pilot_control(self):
        with TestClient(create_app(self.settings)) as client:
            host = self.guest(client, "Observer host")
            room, _ = self.local_room(client, host, observer=True)
            game = self.start(client, room, host, priority=True)
            packet = self.wait_for_packet(client, game, host, lambda packet: packet["view_revision"] >= 1)
            self.assertEqual("spectator", packet["principal"])
            self.assertIsNone(packet["decision"])
            self.assertTrue(all("hand" not in row for row in packet["state"]["players"].values()))
            self.assertEqual(403, client.get(f"/api/v1/games/{game}/priority-holds", headers=host).status_code)
            stopped = client.post(f"/api/v1/games/{game}/stop", headers=host, json={"reason": "Observer fixture"})
            self.assertEqual("paused", stopped.json()["game"]["status"])

    def assert_revoked_waiter(self, client, game, auth, envelope):
        runtime = client.app.state.runtime
        owner = runtime.native_games
        locked, waiting, unlock = Event(), Event(), Event()
        original = owner._run

        async def hold_owner():
            async with owner._locks[game]:
                locked.set()
                await asyncio.to_thread(unlock.wait, 5)

        async def reached_admission(*args, **kwargs):
            waiting.set()
            return await original(*args, **kwargs)

        holder = client.portal.start_task_soon(hold_owner)
        with patch.object(owner, "_run", new=reached_admission), ThreadPoolExecutor(max_workers=1) as pool:
            try:
                self.assertTrue(locked.wait(5))
                queued = pool.submit(client.post, f"/api/v1/games/{game}/commands", headers=auth, json=envelope)
                self.assertTrue(waiting.wait(5))
                runtime.store.revoke_session(auth["Authorization"].removeprefix("Bearer "))
            finally:
                unlock.set()
            refused = queued.result(5)
            self.assertEqual(403, refused.status_code, refused.text)
        holder.result(5)

    def bolt_seed(self) -> int:
        players = [
            {"label": label, "commanders": [deck["commander"]], "library": [
                entry["card"] for entry in deck["main"] for _ in range(entry["quantity"])
            ]}
            for label, deck in zip("AB", self.contents["decks"])
        ]
        for seed in range(1, 128):
            handle = self.catalog.create(json.dumps({
                "game_id": "native_seed_witness", "first_player": 0, "seed": seed,
                "players": players, "config": {},
            }).encode())
            hand = json.loads(handle.observe(0))["state"]["players"]["A"]["hand"]
            if {"Mountain", "Lightning Bolt"} <= {card["n"] for card in hand}:
                return seed
        self.fail("No bounded opening seed provides Mountain and Lightning Bolt")

    def test_active_match_reopens_private_decision_and_cast_resolves_through_http(self):
        own_note = "Fixture-only stack note" if self.contents["schema_version"] >= 6 else None
        with TestClient(create_app(self.settings)) as client:
            a, b, outsider = [self.guest(client, label) for label in ("A", "B", "Outside")]
            room = self.room(client, [a, b], self.bolt_seed())
            game = self.start(client, room, a)
            first = self.observe(client, game, a)
            self.assertIn("hand", first["state"]["players"]["A"])
            self.assertNotIn("hand", first["state"]["players"]["B"])
            self.assertEqual(403, client.get(f"/api/v1/games/{game}/state", headers=outsider).status_code)
            watched = client.post("/api/v1/rooms/watch", headers=outsider, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            public = self.observe(client, game, outsider)
            self.assertEqual("spectator", public["principal"])
            self.assertIsNone(public["decision"])
            self.assertTrue(all("hand" not in row for row in public["state"]["players"].values()))
            command = self.action(first, game, "keep", "native-keep-a")
            foreign = self.submit(client, game, b, command)
            self.assertEqual("unauthorized_capability", foreign["code"])
            cookie = COOKIE_NAME + "=" + a["Authorization"].removeprefix("Bearer ")
            before_http = client.get(f"/api/v1/games/{game}/state", headers=a).json()["game"]
            persistence_keys = {
                "pending", "pending_seconds", "last_total_seconds",
                "last_authoritative_seconds", "last_derived_review_seconds",
            }
            self.assertEqual(persistence_keys, set(before_http["persistence"]))
            with client.websocket_connect(f"/api/v1/games/{game}/stream", headers={"cookie": cookie}) as stream:
                opened = stream.receive_json()
                opening = opened["packet"]
                self.assertEqual(
                    {key: before_http[key] for key in ("commands", "decisions", "events", "persistence")},
                    {key: opened["game"][key] for key in ("commands", "decisions", "events", "persistence")},
                )
                self.assertEqual(("full", "pilot:A", 1), (
                    opening["mode"], opening["principal"], opening["pkt"],
                ))
                self.assertEqual(first["state"], opening["state"])
                self.assertEqual(first["decision"]["id"], opening["decision"]["id"])
                self.assertEqual("pilot", opening["decision"]["role"])
                self.assertTrue(first["decision"]["cap"] != opening["decision"]["cap"])
                self.assertEqual("unauthorized_capability", self.submit(client, game, a, command)["code"])
                invalid = self.action(opening, game, "keep", "native-invalid-opening", choices={"unissued": ["unknown"]})
                self.assertEqual("invalid_choices", self.submit(client, game, a, invalid)["code"])
                same = self.observe(client, game, a)
                self.assertEqual(opening["view_revision"], same["view_revision"])
                self.assertTrue(opening["decision"]["cap"] == same["decision"]["cap"])
                command = self.action(opening, game, "keep", "native-keep-a")
                self.assertTrue(self.submit(client, game, a, command)["ok"])
                next_packet = stream.receive_json()["packet"]
                self.assertGreater(next_packet["view_revision"], opening["view_revision"])
                self.assertIsNone(next_packet["decision"])
            pending = self.observe(client, game, b)
            self.assertEqual((), client.app.state.runtime.manager.game_ids)
            self.assertFalse((self.settings.game_root / game).exists())

        with TestClient(create_app(self.settings)) as client:
            resumed = self.observe(client, game, b)
            self.assertEqual(pending["state"], resumed["state"])
            self.assertEqual(pending["decision"]["id"], resumed["decision"]["id"])
            self.assertTrue(pending["decision"]["cap"] != resumed["decision"]["cap"])
            self.assertTrue(self.submit(client, game, a, command)["replayed"])
            stale = self.action(pending, game, "keep", "old-grant")
            self.assertEqual("unauthorized_capability", self.submit(client, game, b, stale)["code"])
            self.assertTrue(self.submit(client, game, b, self.action(resumed, game, "keep", "native-keep-b"))["ok"])

            for index in range(8):
                packet = self.observe(client, game, a)
                if packet["state"]["turn"]["phase"] == "precombat_main":
                    break
                for auth in (a, b):
                    packet = self.observe(client, game, auth)
                    if packet["decision"] and packet["state"]["turn"]["phase"] != "precombat_main":
                        envelope = self.action(packet, game, "pass", f"opening-pass-{index}-{packet['principal']}")
                        self.assertTrue(self.submit(client, game, auth, envelope)["ok"])
            else:
                self.fail("Both pilots passing did not open the first main phase")

            for name, kind, caption in (
                ("land", "play_land", "Play Mountain"),
                ("mana", "activate", "Activate Mountain"),
                ("bolt", "cast", "Cast Lightning Bolt"),
            ):
                packet = self.observe(client, game, a)
                envelope = self.action(packet, game, kind, name, prefix=caption)
                if kind == "cast":
                    offered = next(row for row in packet["decision"]["legal_actions"] if row["id"] == envelope["action_id"])
                    [target] = [field for field in offered["form"]["fields"]
                                if any(option["value"] == "B" for option in field.get("options", []))]
                    envelope["choices"][target["name"]] = ["B"]
                    if own_note is not None:
                        [field] = [row for row in offered["form"]["fields"] if row["name"] == "note"]
                        self.assertEqual(("text", False), (field["control"], field["required"]))
                        envelope["choices"]["note"] = own_note
                    preview = {key: value for key, value in envelope.items() if key != "command_id"}
                    quote_route = f"/api/v1/games/{game}/mana-preview"
                    foreign = client.post(quote_route, headers=b, json=preview)
                    self.assertEqual(403, foreign.status_code, foreign.text)
                    stale = client.post(quote_route, headers=a, json={
                        **preview, "expected_view_revision": max(0, preview["expected_view_revision"] - 1),
                    })
                    self.assertEqual("stale_revision", stale.json()["code"])
                    quote = client.post(quote_route, headers=a, json=preview)
                    self.assertEqual(200, quote.status_code, quote.text)
                    self.assertTrue(quote.json()["native_quote"]["can_finish"], quote.text)
                    self.assertEqual({"generic": "0", "colored": [0, 0, 0, 1, 0, 0]}, quote.json()["native_quote"]["price"])
                    self.assertEqual(packet["state"], self.observe(client, game, a)["state"])
                result = self.submit(client, game, a, envelope)
                self.assertTrue(result["ok"], (name, packet))
            cast_events = set(result["event_ids"])

            self.assertEqual("Lightning Bolt", self.observe(client, game, b)["state"]["stack"][-1]["n"])
            if own_note is not None:
                self.assertEqual(own_note, self.observe(client, game, a)["state"]["stack"][-1]["notes"])
                for viewer in (b, outsider):
                    self.assertNotIn("notes", self.observe(client, game, viewer)["state"]["stack"][-1])
                save = self.settings.game_root / ".native-games" / game / "native-match.json"
                checkpoint = json.loads(save.read_bytes())
                restored = self.catalog.restore(b64decode(checkpoint["snapshot"], validate=True))
                self.assertEqual(own_note, json.loads(restored.observe(0))["state"]["stack"][-1]["notes"])
                [private_note] = [row for row in json.loads(restored._trace_activity(0, 0, 200, False))["events"]
                                  if row["code"] == "decision.note"]
                self.assertEqual((own_note, True), (private_note["note"], private_note["private"]))
                for viewer in (1, None):
                    capture = json.loads(restored.observe(viewer))
                    self.assertNotIn("notes", capture["state"]["stack"][-1])
                    trace = json.loads(restored._trace_activity(viewer, 0, 200, False))
                    self.assertFalse(any(row["id"] == private_note["id"] for row in trace["events"]))
            for index in range(2):
                for auth in (a, b):
                    packet = self.observe(client, game, auth)
                    if packet["decision"] and packet["state"]["stack"]:
                        envelope = self.action(packet, game, "pass", f"native-pass-{index}-{packet['principal']}")
                        self.assertTrue(self.submit(client, game, auth, envelope)["ok"])
            after = self.observe(client, game, a)
            self.assertFalse(after["state"]["stack"])
            self.assertEqual(37, after["state"]["players"]["B"]["life"])
            self.assertIn("Lightning Bolt", [row["n"] for row in after["state"]["players"]["A"]["gy"]])
            self.assertEqual((), client.app.state.runtime.manager.game_ids)
            route = f"/api/v1/games/{game}/events"
            events = client.get(route, headers=outsider)
            self.assertEqual(200, events.status_code, events.text)
            history = events.json()
            cast = next(event for event in history["events"] if event["code"] == "stack.cast")
            self.assertIn(cast["id"], cast_events)
            self.assertEqual("A", cast["actor"])
            self.assertTrue(any(event["code"] == "damage.dealt" and "3 damage" in event["summary"]
                                for event in history["events"]))
            self.assertNotIn('"incarnation"', events.text)
            self.assertNotIn('"physical"', events.text)

        with TestClient(create_app(self.settings)) as client:
            reopened = client.get(route, headers=outsider)
            self.assertEqual(200, reopened.status_code, reopened.text)
            self.assertEqual(history, reopened.json())
            latest = client.get(route + "/history?limit=1", headers=b).json()
            self.assertTrue(latest["has_more"])
            older = client.get(route + f"/history?limit=1&before={latest['next_before']}", headers=b).json()
            self.assertLess(older["next_before"], latest["next_before"])

        with TestClient(create_app(replace(self.settings, native_game_pack=None))) as client:
            unavailable = client.get(f"/api/v1/games/{game}/state", headers=a)
            self.assertEqual(503, unavailable.status_code, unavailable.text)
            self.assertEqual((), client.app.state.runtime.manager.game_ids)

    def test_configured_private_trace_reopens_without_a_bearer_or_foreign_event(self):
        players = [
            {"label": seat, "commanders": [deck["commander"]],
             "library": [entry["card"] for entry in deck["main"] for _ in range(entry["quantity"])]}
            for seat, deck in zip("AB", self.contents["decks"][:2], strict=True)
        ]
        game = self.catalog.create(json.dumps({
            "game_id": "trace-authority-fixture", "seed": 11, "first_player": 0, "players": players,
            "config": {"priority_controls": True, "trace_level": "debug"},
        }).encode())
        before = json.loads(game.observe(0, True, "fixture-principal-a"))
        self.assertEqual("pilot", before["decision"]["role"])
        control = json.loads(game._priority_holds(0, ["A", "B"], None, "b" * 32))
        edit = {"steps": ["upkeep"], "preserve_empty": True,
                "policy": {"version": 1, "expected_revision": control["receipt"]["policy"]["revision"],
                           "request_id": "a" * 32}}
        result, issued = game._priority_holds_recorded(0, ["A", "B"], json.dumps(edit).encode(), "b" * 32)
        self.assertTrue(json.loads(result)["changed"])
        self.assertIsNotNone(issued)
        unchanged = json.loads(game.observe(0, True, "fixture-principal-a"))
        self.assertTrue(unchanged["decision"]["cap"] == before["decision"]["cap"])

        trace = json.loads(game._trace_activity(0, 0, 100, False))
        [entry] = [row for row in trace["events"] if row["code"] == "priority.settings"]
        self.assertEqual(("A", True, 0), (entry["actor"], entry["private"], entry["importance"]))
        for viewer in (1, None):
            outsider = json.loads(game._trace_activity(viewer, 0, 100, False))
            self.assertFalse(any(row["id"] == entry["id"] for row in outsider["events"]))
        live = json.loads(game.activity(0, 0, 100, False))
        self.assertFalse(any(row["id"] == entry["id"] for row in live["events"]))
        snapshot = game._snapshot()
        self.assertTrue(before["decision"]["cap"].encode() not in snapshot)
        self.assertTrue(b"fixture-principal-a" not in snapshot)
        restored = self.catalog.restore(snapshot)
        self.assertEqual(trace, json.loads(restored._trace_activity(0, 0, 100, False)))
        reopened = json.loads(restored.observe(0, True, "fixture-principal-a"))
        self.assertEqual(unchanged["decision"]["id"], reopened["decision"]["id"])
        self.assertTrue(unchanged["decision"]["cap"] != reopened["decision"]["cap"])

    def test_failed_commit_rolls_back_or_recovers_one_receipt(self):
        with TestClient(create_app(self.settings)) as client:
            a, b = [self.guest(client, label) for label in ("A", "B")]
            room = self.room(client, [a, b], 7, first_variant="Snow-Covered Mountain")
            unsupported = client.post(f"/api/v1/rooms/{room}/start", headers=a, json={
                "backend": "native", "first_player": "A",
            })
            self.assertEqual(409, unsupported.status_code, unsupported.text)
            self.assertFalse((self.settings.game_root / ".native-games").exists())
            self.register_deck(client, room, a, 0, "Forest")
            game = self.start(client, room, a)
            first = self.observe(client, game, a)
            envelope = self.action(first, game, "keep", "fault-keep")
            path = self.settings.game_root / ".native-games" / game / "native-match.json"
            before = path.read_bytes()
            runtime = client.app.state.runtime
            route = f"/api/v1/games/{game}/commands"

            with patch.object(runtime.native_games, "_write", side_effect=OSError("failed checkpoint staging")):
                denied = client.post(route, headers=a, json=envelope)
            self.assertEqual(503, denied.status_code, denied.text)
            self.assertEqual(before, path.read_bytes())
            restored = self.observe(client, game, a)
            self.assertEqual(first["state"], restored["state"])
            self.assertNotEqual(first["decision"]["cap"], restored["decision"]["cap"])
            envelope["capability"] = restored["decision"]["cap"]

            with patch.object(runtime.store, "update_game_state", side_effect=OSError("failed index sync")):
                uncertain = client.post(route, headers=a, json=envelope)
            self.assertEqual(503, uncertain.status_code, uncertain.text)
            receipt = self.submit(client, game, a, envelope)
            self.assertTrue(receipt["ok"] and receipt["replayed"], receipt)
            saved = json.loads(path.read_bytes())
            self.assertEqual(receipt["state_revision"], saved["revision"])
            self.assertEqual(1, len(saved["receipts"]))
            self.assertTrue(envelope["capability"].encode() not in path.read_bytes())
            pending = self.observe(client, game, b)
            b_move = self.action(pending, game, "keep", "held-keep")
            stopped = client.post(f"/api/v1/games/{game}/stop", headers=a, json={"reason": "Fixture pause"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            self.assertIsNone(self.observe(client, game, b)["decision"])
            self.assertEqual("game_paused", self.submit(client, game, b, b_move)["code"])
            resumed = client.post(f"/api/v1/games/{game}/resume", headers=a, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])
            resumed_decision = self.observe(client, game, b)["decision"]
            self.assertEqual(pending["decision"]["id"], resumed_decision["id"])
            self.assertNotEqual(pending["decision"]["cap"], resumed_decision["cap"])
            b_move["capability"] = resumed_decision["cap"]
            self.assert_revoked_waiter(client, game, b, b_move)
            self.assertEqual(receipt["state_revision"], self.observe(client, game, a)["view_revision"])

    def _keep_all(self, client, game, pilots, prefix="keep"):
        for index, auth in enumerate(pilots):
            packet = self.observe(client, game, auth)
            if packet["decision"] and packet["decision"]["kind"] == "mulligan.declare":
                self.assertTrue(self.submit(client, game, auth, self.action(packet, game, "keep", f"{prefix}-{index}"))["ok"])

    def _assert_no_face_down_leaks(self, packet, seat: str | None):
        hidden_keys = {"n", "name", "cid", "printing", "notes", "trace"}
        for label, pdata in packet["state"]["players"].items():
            if label != seat:
                self.assertNotIn("hand", pdata)
            for zone in ("hand", "bf", "gy", "ex", "cmd"):
                for card in pdata.get(zone, ()):
                    if isinstance(card, dict) and (card.get("fd") == 1 or card.get("fd") is True or card.get("face_down") is True):
                        authorized = seat is not None and (card.get("ctl") == seat or card.get("owner") == seat) and card.get("n") != "?"
                        if not authorized:
                            for key in hidden_keys:
                                if key == "n" and card.get("n") == "?":
                                    continue
                                self.assertNotIn(key, card)
        for item in packet["state"].get("stack", ()):
            if isinstance(item, dict) and (item.get("fd") == 1 or item.get("fd") is True or item.get("n") == "?"):
                if seat is None or item.get("ctl") != seat or item.get("n") == "?":
                    for key in hidden_keys:
                        self.assertNotIn(key, item)

    def test_http_auth_foreign_pilot_redaction_and_stale_revision_denial(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, outsider, watcher = [self.guest(client, label) for label in ("Auth A", "Auth B", "Outsider", "Watcher")]
            room = self.room(client, [a, b], 7)
            game = self.start(client, room, a, priority=True)
            base = f"/api/v1/games/{game}"
            opening = self.observe(client, game, a)
            keep_a = self.action(opening, game, "keep", "auth-keep-a")

            # Unauthenticated access is rejected across game routes.
            # self.guest(...) populates the TestClient cookie jar with the last
            # created guest's cookie; clear it so these requests are truly anonymous.
            client.cookies.clear()
            for route in (f"{base}/state", f"{base}/priority-holds", f"{base}/rewind"):
                self.assertEqual(401, client.get(route).status_code)
            self.assertEqual(401, client.post(f"{base}/commands", json=keep_a).status_code)
            self.assertEqual(401, client.post(f"{base}/stop", json={"reason": "anon"}).status_code)
            self.assertEqual(401, client.post(f"{base}/resume", json={}).status_code)

            # Non-member outsider is forbidden from reading or mutating match state.
            for route in (f"{base}/state", f"{base}/priority-holds", f"{base}/rewind"):
                self.assertEqual(403, client.get(route, headers=outsider).status_code)
            self.assertEqual(403, client.post(f"{base}/commands", headers=outsider, json=keep_a).status_code)
            self.assertEqual(403, client.post(f"{base}/stop", headers=outsider, json={"reason": "outsider"}).status_code)
            self.assertEqual(403, client.post(f"{base}/resume", headers=outsider, json={}).status_code)

            # Public spectator receives redacted state with no decision or pilot controls.
            watched = client.post("/api/v1/rooms/watch", headers=watcher, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            public = self.observe(client, game, watcher)
            self.assertEqual("spectator", public["principal"])
            self.assertIsNone(public["decision"])
            self._assert_no_face_down_leaks(public, None)
            self.assertEqual(403, client.post(f"{base}/commands", headers=watcher, json=keep_a).status_code)
            self.assertEqual(403, client.get(f"{base}/priority-holds", headers=watcher).status_code)
            self.assertEqual(403, client.get(f"{base}/rewind", headers=watcher).status_code)
            self.assertEqual(403, client.post(f"{base}/stop", headers=watcher, json={"reason": "watcher"}).status_code)

            # Foreign pilot B cannot see A's hand/decision or use A's capability.
            view_b = self.observe(client, game, b)
            self.assertEqual("pilot:B", view_b["principal"])
            self.assertIsNone(view_b["decision"])
            self._assert_no_face_down_leaks(view_b, "B")
            foreign = self.submit(client, game, b, keep_a)
            self.assertFalse(foreign["ok"])
            self.assertEqual("unauthorized_capability", foreign["code"])

            # Stale view revision is rejected before advancing, and after advancing.
            stale_rev = {**keep_a, "command_id": "stale-before-commit", "expected_view_revision": max(0, opening["view_revision"] - 1)}
            if stale_rev["expected_view_revision"] != opening["view_revision"]:
                stale_receipt = self.submit(client, game, a, stale_rev)
                self.assertEqual("stale_view", stale_receipt["code"])
            self.assertTrue(self.submit(client, game, a, keep_a)["ok"])
            after_a = self.observe(client, game, b)
            stale_after = self.action(after_a, game, "keep", "stale-after-commit")
            stale_after["expected_view_revision"] = opening["view_revision"]
            self.assertEqual("stale_view", self.submit(client, game, b, stale_after)["code"])

            # Revoked session loses access immediately.
            client.app.state.runtime.store.revoke_session(outsider["Authorization"].removeprefix("Bearer "))
            self.assertEqual(401, client.get(f"{base}/state", headers=outsider).status_code)

    def test_eliminated_seat_is_downgraded_from_pilot_controls_and_hand_view(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, c = [self.guest(client, label) for label in ("Survive A", "Elim B", "Survive C")]
            room = self.room(client, [a, b, c], 17, player_count=3)
            game = self.start(client, room, a, priority=True)
            base = f"/api/v1/games/{game}"
            self._keep_all(client, game, (a, b, c), prefix="elim-keep")

            # Advance until seat B can concede via its ordinary legal action menu.
            conceded = False
            for step in range(40):
                packet_b = self.observe(client, game, b)
                if packet_b["decision"]:
                    offer = next((row for row in packet_b["decision"]["legal_actions"] if row["action"] == "concede"), None)
                    if offer is not None:
                        field = next(f for f in offer["form"]["fields"] if f["name"] == "concede")
                        command = self.action(
                            packet_b, game, "concede", f"elim-concede-{step}",
                            choices={"concede": [field["options"][0]["value"]]},
                        )
                        self.assertTrue(self.submit(client, game, b, command)["ok"])
                        conceded = True
                        break
                    kind = next((row["action"] for row in packet_b["decision"]["legal_actions"] if row["action"] == "pass"), None)
                    if kind:
                        self.assertTrue(self.submit(client, game, b, self.action(packet_b, game, kind, f"elim-pass-b-{step}"))["ok"])
                        continue
                for label, auth in (("A", a), ("C", c)):
                    pkt = self.observe(client, game, auth)
                    if pkt["decision"]:
                        self.assertTrue(self.submit(client, game, auth, self._pass_or_discard(pkt, game, f"elim-pass-{label}-{step}"))["ok"])
                        break
            if not conceded:
                self.skipTest("Cert pack did not offer a concede legal action during opening turns")

            elim = self.observe(client, game, b)
            self.assertEqual(0, elim["state"]["players"]["B"]["in"])
            self.assertEqual(1, elim["state"]["players"]["A"]["in"])
            self.assertEqual(1, elim["state"]["players"]["C"]["in"])
            self.assertIsNone(elim["decision"])
            self.assertNotIn("hand", elim["state"]["players"]["A"])
            self.assertNotIn("hand", elim["state"]["players"]["C"])
            self.assertIn(client.get(f"{base}/rewind", headers=b).status_code, (403, 409))
            controls_b = client.get(f"{base}/priority-holds", headers=b)
            if controls_b.status_code == 200:
                bad_edit = {
                    "steps": ["upkeep"], "preserve_empty": True,
                    "policy": {"version": 1, "expected_revision": controls_b.json()["policy"]["revision"], "request_id": "3" * 32},
                }
                self.assertIn(client.put(f"{base}/priority-holds", headers=b, json=bad_edit).status_code, (403, 409))
            else:
                self.assertIn(controls_b.status_code, (403, 409))

    def test_pause_resume_and_priority_yield_expiry(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, watcher = [self.guest(client, label) for label in ("Pause A", "Pause B", "Pause watcher")]
            room = self.room(client, [a, b], 19)
            watched = client.post("/api/v1/rooms/watch", headers=watcher, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a, priority=True)
            base = f"/api/v1/games/{game}"
            self._keep_all(client, game, (a, b), prefix="yield-keep")

            current = self.observe(client, game, a)
            controls = client.get(f"{base}/priority-holds", headers=a)
            self.assertEqual(200, controls.status_code, controls.text)
            rev = controls.json()["policy"]["revision"]

            # concede_on_return requires resume_turn_after.
            invalid_yield = {
                "steps": [], "preserve_empty": True, "concede_on_return": True,
                "policy": {"version": 1, "expected_revision": rev, "request_id": "4" * 32},
            }
            self.assertIn(client.put(f"{base}/priority-holds", headers=a, json=invalid_yield).status_code, (409, 422))

            # Pause hides active decisions and rejects commands with game_paused.
            pending = next((pkt for pkt in (self.observe(client, game, a), self.observe(client, game, b)) if pkt["decision"]), None)
            self.assertIsNotNone(pending)
            pending_auth = a if pending["decision"]["actor"] == "A" else b
            held_cmd = self.action(pending, game, "pass", "held-during-pause")
            stopped = client.post(f"{base}/stop", headers=a, json={"reason": "Yield pause check"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            self.assertIsNone(self.observe(client, game, pending_auth)["decision"])
            self.assertEqual("game_paused", self.submit(client, game, pending_auth, held_cmd)["code"])
            self.assertEqual(403, client.post(f"{base}/resume", headers=watcher, json={}).status_code)

            # Resume restores the same decision with a rotated capability.
            resumed = client.post(f"{base}/resume", headers=a, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])
            reopened = self.observe(client, game, pending_auth)
            self.assertEqual(pending["decision"]["id"], reopened["decision"]["id"])
            self.assertNotEqual(pending["decision"]["cap"], reopened["decision"]["cap"])
            self.assertEqual("unauthorized_capability", self.submit(client, game, pending_auth, held_cmd)["code"])

            # Configure a turn-limited yield for the current turn (window.rs
            # enforces 1 <= resume_turn_after <= current_turn); it expires after
            # the next turn begins.
            yield_after = current["state"]["turn"]["number"]
            yield_edit = {
                "steps": [], "preserve_empty": True, "resume_turn_after": yield_after,
                "policy": {"version": 1, "expected_revision": rev, "request_id": "5" * 32},
            }
            applied = client.put(f"{base}/priority-holds", headers=a, json=yield_edit)
            self.assertEqual(200, applied.status_code, applied.text)
            self.assertEqual(yield_after, applied.json()["holds"]["resume_turn_after"])

            for step in range(80):
                pkt_a = self.observe(client, game, a)
                if pkt_a["state"]["turn"]["number"] > yield_after and pkt_a["state"]["turn"]["active"] == "A":
                    break
                for label, auth in (("A", a), ("B", b)):
                    pkt = self.observe(client, game, auth)
                    if pkt["decision"]:
                        self.assertTrue(self.submit(client, game, auth, self._pass_or_discard(pkt, game, f"yield-pass-{label}-{step}"))["ok"])
                        break
            else:
                self.fail(f"Did not advance to Seat A's next turn after yield expiry turn {yield_after}")

            after_controls = client.get(f"{base}/priority-holds", headers=a)
            self.assertEqual(200, after_controls.status_code, after_controls.text)
            # Gameplay yield expiry: Seat A receives priority again on turn 3
            # (per window.rs: turn > resume_after_turn && active == seat). Note:
            # policies.rs::view_holds currently retains the stored resume_turn_after
            # value until fork_timeline or an explicit settings edit clears it.
            self.assertEqual("A", self.observe(client, game, a)["state"]["turn"]["active"])
            self.assertEqual(yield_after, after_controls.json()["holds"].get("resume_turn_after"))

    def test_rewind_across_more_than_64_commands_crosses_page_and_reopens(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, watcher = [self.guest(client, label) for label in ("Long A", "Long B", "Long watcher")]
            room = self.room(client, [a, b], 23)
            watched = client.post("/api/v1/rooms/watch", headers=watcher, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a, priority=True)
            base = f"/api/v1/games/{game}"
            self._keep_all(client, game, (a, b), prefix="long-keep")

            submitted = 2
            while submitted < 68:
                moved = False
                for label, auth in (("A", a), ("B", b)):
                    pkt = self.observe(client, game, auth)
                    if pkt["decision"]:
                        cmd = self._pass_or_discard(pkt, game, f"long-step-{submitted}-{label}")
                        self.assertTrue(self.submit(client, game, auth, cmd)["ok"])
                        submitted += 1
                        moved = True
                        break
                self.assertTrue(moved, f"No player had a decision after {submitted} commands")

            boundary = self.observe(client, game, a)
            stopped = client.post(f"{base}/stop", headers=a, json={"reason": "Long rewind page check"})
            self.assertEqual("paused", stopped.json()["game"]["status"])

            page0 = client.get(f"{base}/rewind?offset=0", headers=a)
            page1 = client.get(f"{base}/rewind?offset=60", headers=a)
            self.assertEqual(200, page0.status_code, page0.text)
            self.assertEqual(200, page1.status_code, page1.text)
            recent = page0.json()["targets"]
            older = page1.json()["targets"]
            self.assertTrue(recent)
            self.assertTrue(older)
            self.assertGreater(recent[-1]["command"], older[0]["command"])

            old_target = next(row for row in older if row["revision"] < boundary["view_revision"])
            proposed = client.post(f"{base}/rewind", headers=a, json={
                "revision": boundary["view_revision"], "command": old_target["command"],
            })
            self.assertEqual(200, proposed.status_code, proposed.text)
            proposal = proposed.json()["proposal"]
            self.assertEqual(403, client.post(f"{base}/rewind/vote", headers=watcher, json={"proposal_id": proposal["id"], "approve": True}).status_code)
            voted = client.post(f"{base}/rewind/vote", headers=b, json={"proposal_id": proposal["id"], "approve": True})
            self.assertEqual(200, voted.status_code, voted.text)
            until = monotonic() + 15
            while True:
                restored = client.get(f"{base}/state?full=true", headers=a).json()
                if restored["game"]["rewind"]["status"] in {"complete", "failed"} or monotonic() >= until:
                    break
                sleep(0.05)
            self.assertEqual("complete", restored["game"]["rewind"]["status"], restored["game"])
            self.assertEqual("paused", restored["game"]["status"])
            self.assertEqual(proposal["id"], restored["game"]["timeline_id"])
            self.assertEqual(old_target["revision"], restored["packet"]["view_revision"])

        with TestClient(create_app(self.settings)) as client:
            reopened = client.get(f"{base}/state?full=true", headers=watcher).json()
            self.assertEqual(proposal["id"], reopened["game"]["timeline_id"])
            self.assertEqual(old_target["revision"], reopened["packet"]["view_revision"])
            self.assertEqual("spectator", reopened["packet"]["principal"])
            self.assertTrue(all("hand" not in row for row in reopened["packet"]["state"]["players"].values()))
            resumed = client.post(f"{base}/resume", headers=a, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])


class NativeSanitizationUnitTests(unittest.TestCase):
    def test_private_hand_and_face_down_redaction_rules(self):
        from server.native_game import _sanitize_decision, _sanitize_observation_state

        raw_state = {
            "players": {
                "A": {
                    "hand": [{"id": "h1", "n": "Lightning Bolt"}],
                    "bf": [{"id": "m1", "fd": 1, "ctl": "A", "owner": "A", "n": "Secret Morph", "cid": "c1", "notes": "note"}],
                    "ex": [{"id": "e1", "fd": 1, "ctl": "B", "owner": "B", "n": "?", "cid": "secret"}],
                    "gy": [],
                    "cmd": [],
                },
                "B": {
                    "hand": [{"id": "h2", "n": "Counterspell"}],
                    "bf": [{"id": "m2", "face_down": True, "ctl": "B", "owner": "B", "n": "Hidden Beast", "printing": "p1"}],
                    "gy": [],
                    "ex": [],
                    "cmd": [],
                },
            },
            "stack": [{"id": "s1", "fd": 1, "ctl": "A", "n": "Secret Spell", "notes": "private"}],
        }
        import copy
        for_a, hidden_a, _ = _sanitize_observation_state(copy.deepcopy(raw_state), "A")
        self.assertIn("hand", for_a["players"]["A"])
        self.assertNotIn("hand", for_a["players"]["B"])
        self.assertEqual("Secret Morph", for_a["players"]["A"]["bf"][0]["n"])
        self.assertNotIn("n", for_a["players"]["B"]["bf"][0])
        self.assertNotIn("printing", for_a["players"]["B"]["bf"][0])
        self.assertEqual("?", for_a["players"]["A"]["ex"][0]["n"])
        self.assertNotIn("cid", for_a["players"]["A"]["ex"][0])
        self.assertEqual("Secret Spell", for_a["stack"][0]["n"])
        self.assertIn("m2", hidden_a)

        for_spec, hidden_spec, _ = _sanitize_observation_state(copy.deepcopy(raw_state), None)
        self.assertNotIn("hand", for_spec["players"]["A"])
        self.assertNotIn("hand", for_spec["players"]["B"])
        self.assertNotIn("n", for_spec["players"]["A"]["bf"][0])
        self.assertNotIn("notes", for_spec["players"]["A"]["bf"][0])
        self.assertNotIn("n", for_spec["stack"][0])
        self.assertEqual("Face-down spell", for_spec["stack"][0]["label"])
        self.assertIn("m1", hidden_spec)
        self.assertIn("m2", hidden_spec)

        decision = {"id": "d1", "actor": "A", "legal_actions": []}
        self.assertIs(_sanitize_decision(decision, "A", hidden_a, {}), decision)
        self.assertIsNone(_sanitize_decision(decision, "B", hidden_a, {}))
        self.assertIsNone(_sanitize_decision(decision, None, hidden_spec, {}))


@unittest.skipUnless(NATIVE_APP_INPUTS, "requires the approved Forest power pack and packaged adapter")
class NativePrintedPowerApplicationTests(NativeApplicationFixture, unittest.TestCase):
    def deck(self, index, variant=None, *, replace_basic="Mountain"):
        commander = "Goreclaw, Terror of Qal Sisma"
        return {"name": "Forest power review", "commander": commander,
                "decklist": f"Commander:\n1 {commander}\n\nMainboard:\n97 Forest\n1 Coiling Woodworm\n1 Beast Within"}

    @staticmethod
    def _forests(packet, label):
        return [card for card in packet["state"]["players"][label]["bf"] if card["n"] == "Forest"]

    @staticmethod
    def _visible(packet, label, card_name):
        return next((card for card in packet["state"]["players"][label]["bf"] if card["n"] == card_name), None)

    def _drive(self, client, game, pilots, stop):
        for _ in range(120):
            for auth in pilots:
                packet = self.observe(client, game, auth)
                if packet["decision"]:
                    break
            else:
                self.fail("No authenticated player has the ordinary choice")
            if stop(packet):
                return packet
            issued = packet["decision"]["legal_actions"]
            forest = next((offer for offer in issued if offer["action"] == "play_land" and offer["label"] == "Play Forest"), None)
            kind = "play_land" if forest else next((action for action in ("pass", "attack", "block")
                                                    if any(offer["action"] == action for offer in issued)), None)
            self.assertIsNotNone(kind, packet["decision"])
            answer = self.action(packet, game, kind, f"forest-step-{packet['view_revision']}",
                                 prefix="Play Forest" if forest else None)
            result = self.submit(client, game, auth, answer)
            self.assertTrue(result["ok"], result)
        self.fail("The ordinary room did not reach the authorized Forest position")

    def _at_main(self, packet, label, forests):
        turn = packet["state"]["turn"]
        return (packet["decision"]["actor"] == label and turn["active"] == label and turn["phase"] == "precombat_main"
                and sum(card["tap"] == 0 for card in self._forests(packet, label)) >= forests)

    def _price(self, client, game, auth, packet, command):
        preview = {key: value for key, value in command.items() if key != "command_id"}
        response = client.post(f"/api/v1/games/{game}/mana-preview", headers=auth, json=preview)
        self.assertEqual(200, response.status_code, response.text)
        self.assertTrue(response.json()["native_quote"]["can_finish"], response.text)
        self.assertEqual(packet["state"], self.observe(client, game, auth)["state"])
        return response.json()["native_quote"]["price"], preview

    def test_ordinary_forest_power_prices_woodworm_then_tracks_opposing_forest_after_commit(self):
        self.assertEqual({"Forest", "Coiling Woodworm", "Beast Within", "Goreclaw, Terror of Qal Sisma"},
                         {card["name"] for card in self.contents["cards"]})
        commander = "Goreclaw, Terror of Qal Sisma"
        woodworm = "Coiling Woodworm"
        with TestClient(create_app(self.settings)) as client:
            a, b, observer = [self.guest(client, label) for label in ("Forest pilot", "Other Forest pilot", "Observer")]
            room = self.room(client, [a, b], 3691417)
            watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a)
            for auth, seat, needed in ((a, "A", woodworm), (b, "B", "Beast Within")):
                owned = self.observe(client, game, auth)
                self.assertIn(needed, [card["n"] for card in owned["state"]["players"][seat]["hand"]])
                self.assertTrue(self.submit(client, game, auth, self.action(owned, game, "keep", f"forest-keep-{seat}"))["ok"])

            ordinary = self._drive(client, game, (a, b), lambda packet: self._at_main(packet, "A", 3))
            before = self.action(ordinary, game, "cast", "woodworm-printed", prefix=f"Cast {woodworm}")
            printed, preview = self._price(client, game, a, ordinary, before)
            self.assertEqual({"generic": "2", "colored": [0, 0, 0, 0, 1, 0]}, printed)
            for viewer in (b, observer):
                self.assertEqual(403, client.post(f"/api/v1/games/{game}/mana-preview", headers=viewer, json=preview).status_code)
                self.assertNotIn("hand", self.observe(client, game, viewer)["state"]["players"]["A"])

            ready = self._drive(client, game, (a, b), lambda packet: self._at_main(packet, "A", 4))
            cast_commander = self.action(ready, game, "cast", "actual-goreclaw", prefix=f"Cast {commander}")
            self.assertTrue(self.submit(client, game, a, cast_commander)["ok"])
            discount = self._drive(client, game, (a, b), lambda packet: self._at_main(packet, "A", 1)
                                   and self._visible(packet, "A", commander) is not None)
            self.assertGreater(len(self._forests(discount, "B")), 0)
            command = self.action(discount, game, "cast", "woodworm-discounted", prefix=f"Cast {woodworm}")
            reduced, _ = self._price(client, game, a, discount, command)
            self.assertEqual({"generic": "0", "colored": [0, 0, 0, 0, 1, 0]}, reduced)
            tap_count = sum(card["tap"] for card in self._forests(discount, "A"))
            self.assertTrue(self.submit(client, game, a, command)["ok"])
            paid = self.observe(client, game, a)
            self.assertEqual(tap_count + 1, sum(card["tap"] for card in self._forests(paid, "A")))

            ready_b = self._drive(client, game, (a, b), lambda packet: self._at_main(packet, "B", 3)
                                  and self._visible(packet, "A", woodworm) is not None)
            before_count = sum(len(self._forests(ready_b, seat)) for seat in "AB")
            public_woodworm = self._visible(ready_b, "A", woodworm)
            self.assertEqual(before_count, public_woodworm["p"])
            forest = self._forests(ready_b, "B")[0]
            offer = next(action for action in ready_b["decision"]["legal_actions"] if action["label"] == "Cast Beast Within")
            [target_field] = [field for field in offer["form"]["fields"]
                              if any(option["value"] == forest["id"] for option in field.get("options", []))]
            answer = self.action(ready_b, game, "cast", "forest-beast", prefix="Cast Beast Within",
                                 choices={target_field["name"]: [forest["id"]]})
            self.assertTrue(self.submit(client, game, b, answer)["ok"])
            after = self._drive(client, game, (a, b), lambda packet: all(card["id"] != forest["id"]
                                for card in self._forests(packet, "B")))
            self.assertEqual(before_count - 1, self._visible(after, "A", woodworm)["p"])
            watched = self.observe(client, game, observer)
            self.assertEqual(self._visible(after, "A", woodworm), self._visible(watched, "A", woodworm))
            self.assertIsNone(watched["decision"])
            self.assertTrue(all("hand" not in row for row in watched["state"]["players"].values()))


@unittest.skipUnless(NATIVE_APP_INPUTS, "requires the approved original-registration pack and packaged adapter")
class NativeOriginalRegistrationApplicationTests(NativeApplicationFixture, unittest.TestCase):
    ORIGINALS = ("The Runebinder", "The Wild Stampede", "The Cinder Choir", "The Living Tide")

    def deck(self, index, variant=None, *, replace_basic="Mountain"):
        row = next(deck for deck in practice_lists() if deck["name"] == self.ORIGINALS[index])
        commander = row["commander"]
        return {"name": row["name"], "commander": commander,
                "decklist": f"Commander:\n1 {commander}\n\nMainboard:\n{row['list']}"}

    def _assert_registered_opening(self, game, count):
        self.assertGreaterEqual(self.contents["schema_version"], 6)
        directory = self.settings.game_root / ".native-games" / game
        envelope = json.loads((directory / "native-match.json").read_bytes())
        state = json.loads(b64decode(envelope["snapshot"], validate=True))["state"]
        catalog = {deck["name"]: deck for deck in self.contents["registered_decks"]}
        self.assertEqual([catalog[name]["id"] for name in self.ORIGINALS[:count]], state["registration"]["seats"])
        for index, name in enumerate(self.ORIGINALS[:count]):
            expected = [(entry["slot"], copy, entry["card"]) for entry in catalog[name]["entries"]
                        for copy in range(entry["quantity"])]
            physical = [(card["registered_copy"]["slot"], card["registered_copy"]["copy"], card["definition"])
                        for card in state["cards"].values() if card["owner"] == index]
            self.assertEqual(100, len(expected))
            self.assertEqual(expected, sorted(physical))
        return envelope

    def _reopen_original(self, count, seed):
        with TestClient(create_app(self.settings)) as client:
            a, b, viewer = [self.guest(client, label) for label in ("Original host", "Original other", "Observer")]
            room = self.room(client, [a, b], seed, player_count=count)
            for index, seat in enumerate("CD"[:count - 2], 2):
                assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/{seat}", headers=a, json=self.deck(index))
                self.assertEqual(200, assigned.status_code, assigned.text)
            watched = client.post("/api/v1/rooms/watch", headers=viewer, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a)
            checkpoint = self._assert_registered_opening(game, count)
            if count == 4:
                self.assertEqual(["C", "D"], checkpoint["local_ai"])
                self.assertTrue(checkpoint["policy_checkpoint"])
            opening = self.observe(client, game, a)
            public = self.observe(client, game, viewer)
            self.assertEqual("A", opening["state"]["turn"]["active"])
            self.assertEqual([40] * count, [row["life"] for row in public["state"]["players"].values()])
            self.assertEqual("spectator", public["principal"])
            self.assertTrue(all("hand" not in row for row in public["state"]["players"].values()))
            old = self.action(opening, game, "keep", "original-old-capability")
            self.assertEqual("unauthorized_capability", self.submit(client, game, b, old)["code"])

        with TestClient(create_app(self.settings)) as client:
            restored = self.observe(client, game, a)
            self.assertEqual((opening["state"], opening["decision"]["id"]), (restored["state"], restored["decision"]["id"]))
            self.assertNotEqual(opening["decision"]["cap"], restored["decision"]["cap"])
            self.assertEqual("unauthorized_capability", self.submit(client, game, a, old)["code"])
            for auth, seat in ((a, "A"), (b, "B")):
                packet = self.observe(client, game, auth)
                receipt = self.submit(client, game, auth, self.action(packet, game, "keep", f"original-keep-{seat}"))
                self.assertTrue(receipt["ok"], receipt)
            if count == 4:
                self.wait_for_packet(client, game, a, lambda packet: packet["view_revision"] >= 4 and bool(packet["decision"]))
            self.assertEqual("spectator", self.observe(client, game, viewer)["principal"])

    def test_original_sram_and_goreclaw_registered_duel_reopens_and_keeps(self):
        self._reopen_original(count=2, seed=6173001)

    def test_original_sram_goreclaw_torbran_tatyova_registered_pod_reopens_and_pilots(self):
        self._reopen_original(count=4, seed=6173002)
