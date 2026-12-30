"""Native app continuity through the existing browser room and game routes."""

from __future__ import annotations

import asyncio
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

    def room(self, client, auth, seed: int, *, first_variant: str | None = None) -> str:
        created = client.post(
            "/api/v1/rooms", headers=auth[0],
            json={"seed": seed, "player_count": len(auth), "visibility": "public"},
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
            self.assertNotEqual(pending["decision"]["cap"], resumed["decision"]["cap"])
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

            for name, kind, caption, choice in (
                ("land", "play_land", "Play Mountain", None),
                ("mana", "activate", "Activate Mountain", None),
                ("bolt", "cast", "Cast Lightning Bolt", {"slot-1": ["B"]}),
            ):
                packet = self.observe(client, game, a)
                envelope = self.action(packet, game, kind, name, prefix=caption, choices=choice)
                if kind == "cast":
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
            self.assertNotIn(envelope["capability"].encode(), path.read_bytes())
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
