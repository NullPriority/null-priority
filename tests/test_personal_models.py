"""Exercise the real browser/MCP boundary without starting Codex or contacting Discord."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from base64 import b64decode, b64encode
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import logging
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from common import DB_PATH
from artwork_authorization import grant_artwork
from quorune import deck_list_fingerprint, parse_deck_text
from server import ServerSettings, create_app
from server.codex_artwork_auth import CodexArtworkPairing
from server.deck_artwork_routes import register_deck_artwork_routes
from server.personal_models import SeatBinding
from server.personal_pilot import pilot
from server.store import token_hash

_BASE = "/api/v1/me/personal-models"
_MCP = "/api/v1/mcp"


def _auth(token):
    return {"Authorization": "Bearer " + token}


class PersonalModelTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        static = root / "static"
        static.mkdir()
        app = create_app(ServerSettings(
            card_db=DB_PATH, database=root / "server.sqlite3", game_root=root / "games",
            static_dir=static, card_snapshot_dir=root / "snapshots", image_cache=root / "images",
        ))
        self.client = self.enterContext(TestClient(app))
        self.runtime = app.state.runtime
        self.store = self.runtime.store
        self.owner, self.browser = self.player("Red October", "123456789012345678")
        self.other, self.friend = self.player("Player two", "223456789012345678")

    def player(self, name, discord):
        guest, token = self.store.create_guest(name)
        owner = guest["guest_id"]
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO guest_discord_identities VALUES (?, ?)", (discord, owner))
        self.issue(owner, token)
        return owner, _auth(token)

    def issue(self, owner, token):
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO guest_extra_sessions VALUES (?, ?, ?)",
                       (token_hash(token), owner, (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()))
        return _auth(token)

    def save(self, owner):
        deck = parse_deck_text("Commander:\n1 Yargle and Multani\n\nDeck:\n99 Swamp", name="Personal deck")
        return self.store.save_library_deck(
            owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
        )["id"]

    def rpc(self, method, params, headers=None):
        return self.client.post(_MCP, headers=headers or self.model,
                                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})

    def tool(self, name, *, bad=False, **args):
        response = self.rpc("tools/call", {"name": name, "arguments": args})
        self.assertEqual(200, response.status_code)
        result = response.json()["result"]
        self.assertEqual(bad, result["isError"], result["content"][0]["text"] if result["isError"] else name)
        if not bad:
            return json.loads(result["content"][0]["text"])

    def begin(self):
        response = self.client.post(_BASE, headers=self.browser, json={"name": "Personal client"})
        self.assertEqual(200, response.status_code)
        self.assertIn("no-store", response.headers["cache-control"])
        self.model = _auth(response.json()["credential"])
        self.id = response.json()["id"]
        return _BASE + "/" + self.id + "/confirm"

    def pair(self):
        path = self.begin()
        code = self.tool("connect")["confirmation_code"]
        response = self.client.post(path, headers=self.browser, json={"code": code})
        self.assertEqual(200, response.status_code)

    def pair_as(self, browser):
        setup = self.client.post(_BASE, headers=browser, json={"name": "Player model"})
        self.assertEqual(200, setup.status_code)
        model = _auth(setup.json()["credential"])
        result = self.rpc("tools/call", {"name": "connect", "arguments": {}}, model)
        code = json.loads(result.json()["result"]["content"][0]["text"])["confirmation_code"]
        confirmed = self.client.post(_BASE + "/" + setup.json()["id"] + "/confirm", headers=browser, json={"code": code})
        self.assertEqual(200, confirmed.status_code)
        return model

    def lobby(self, count=2):
        room, invite = self.store.create_room(self.owner, seed=17, player_count=count, visibility="invite")
        self.store.join_room(self.other, invite_code=invite, seat="B")
        return room["room_id"], invite

    def delegate(self, browser, room_id, seat, deck):
        return self.client.post(_BASE + "/seats", headers=browser, json={
            "room_id": room_id, "seat": seat, "deck_id": deck, "replace_own_seat": True,
        })

    def test_two_players_pilot_distinct_private_seats_and_cannot_read_each_others_offers(self):
        host_model = self.pair_as(self.browser)
        player_model = self.pair_as(self.friend)
        room, _ = self.lobby()
        first = self.delegate(self.browser, room, "A", self.save(self.owner))
        second = self.delegate(self.friend, room, "B", self.save(self.other))
        self.assertEqual(200, first.status_code, first.text)
        self.assertEqual(200, second.status_code, second.text)
        host_view = self.store.room(room, self.owner)
        other_view = self.store.room(room, self.other)
        self.assertTrue(other_view["spectator"])
        for view, mine in ((host_view, 0), (other_view, 1)):
            self.assertTrue(view["seats"][mine]["personal_mine"])
            self.assertTrue(view["seats"][mine]["personal_delegated"])
            foreign = view["seats"][1 - mine]
            self.assertNotIn("personal_mine", foreign)
            self.assertNotIn("deck_list_fingerprint", foreign["deck"] or {})
            self.assertNotIn("previous_deck", json.dumps(view))
            self.assertNotIn("assignment", json.dumps(view))
        start = self.client.post("/api/v1/rooms/" + room + "/start", headers=self.browser, json={"first_player": "B"})
        self.assertEqual(200, start.status_code, start.text)
        game = start.json()["game_id"]
        self.assertEqual({}, self.store.game_codex_seats(game))
        self.assertEqual("spectator", self.store.game_membership(game, self.other)["role"])
        self.assertIsNone(self.store.game_membership(game, self.other)["seat"])
        from server.ai_match_history import _history, _winning_deck
        history = _history(self.store, self.store.path.parent, self.other, None, 1, verify_availability=False)
        self.assertEqual([game], [match["game_id"] for match in history["matches"]])
        with self.store._connection() as db:
            winning = db.execute("""
                SELECT c.room_id, r.owner_guest_id, c.model AS winning_model, c.source_deck_id,
                       d.deck_id AS winning_deck_id, d.deck_list_fingerprint AS winning_fingerprint,
                       d.name, json_extract(d.definition_json, '$.commanders') AS commanders
                FROM room_codex_seats c JOIN rooms r USING(room_id)
                JOIN room_seats s USING(room_id, seat) JOIN decks d ON d.deck_id=s.deck_id
                WHERE c.room_id=? AND c.seat='B'
            """, (room,)).fetchone()
            self.assertIsNone(_winning_deck(db, winning, self.owner))
            self.assertEqual("Personal deck", _winning_deck(db, winning, self.other)["name"])
        a, b = first.json()["ticket"], second.json()["ticket"]
        self.model = host_model
        self.tool("next_task", ticket=b, bad=True)
        self.model = player_model
        self.tool("next_task", ticket=a, bad=True)
        for model, ticket, seat in ((player_model, b, "B"), (host_model, a, "A")):
            self.model = model
            state = self.tool("next_task", ticket=ticket)
            self.assertEqual(seat, state["position"]["seat"])
            index = next(offer["action_index"] for offer in state["position"]["offers"] if offer["action"] == "keep")
            self.assertEqual("accepted", self.tool(
                "play", ticket=ticket, turn=state["turn"], action_index=index, choices_json="{}",
            )["status"])
        result = self.client.post(_BASE + "/reclaim", headers=self.friend, json={
            "room_id": room, "seat": "B", "submitted": other_view["seats"][1]["deck"]["deck_id"],
        })
        self.assertEqual(409, result.status_code)

    def test_only_own_position_and_owned_deck_can_be_delegated_then_reclaimed(self):
        self.pair_as(self.browser)
        self.model = self.pair_as(self.friend)
        room, invite = self.lobby(4)
        host_deck, own_deck = self.save(self.owner), self.save(self.other)
        args = {"room_id": room, "seat": "C", "deck_id": own_deck}
        self.assertEqual(403, self.client.post(_BASE + "/seats", headers=self.friend, json=args).status_code)
        self.assertEqual(403, self.delegate(self.friend, room, "A", own_deck).status_code)
        self.assertEqual(403, self.delegate(self.browser, room, "B", host_deck).status_code)
        self.assertEqual(404, self.delegate(self.friend, room, "B", host_deck).status_code)
        submitted = self.client.put("/api/v1/rooms/" + room + "/deck", headers=self.friend, json={
            "name": "Original", "commander": "Yargle and Multani", "decklist": "99 Swamp",
        })
        self.assertEqual(200, submitted.status_code, submitted.text)
        before = self.store.room(room, self.other)["seats"][1]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.delegate(self.friend, room, "B", own_deck), (1, 2)))
        self.assertEqual(1, sum(r.status_code == 200 for r in results))
        self.assertTrue(all(r.status_code in (200, 403, 409) for r in results))
        placed = next(r.json() for r in results if r.status_code == 200)
        self.assertEqual([], self.client.get(_BASE, headers=self.browser).json()["recoverable"])
        self.assertEqual(["B"], [r["seat"] for r in self.client.get(_BASE, headers=self.friend).json()["recoverable"]])
        from server.store import StoreConflict
        with self.assertRaises(StoreConflict):
            self.store.join_room(self.other, invite_code=invite, seat="C")
        seat = {"room_id": room, "seat": "B"}
        reclaim = {**seat, "submitted": placed["room"]["seats"][1]["deck"]["deck_id"]}
        self.assertEqual(404, self.client.post(_BASE + "/reconnect", headers=self.browser, json=seat).status_code)
        self.assertEqual(404, self.client.post(_BASE + "/reclaim", headers=self.browser, json=reclaim).status_code)
        self.assertEqual(404, self.client.post(_BASE + "/reclaim", headers=self.friend,
                                               json={**reclaim, "submitted": own_deck}).status_code)
        response = self.client.post(_BASE + "/reclaim", headers=self.friend, json=reclaim)
        self.assertEqual(200, response.status_code, response.text)
        restored = response.json()["room"]["seats"][1]
        self.assertTrue(restored["mine"] and restored["ready"])
        self.assertEqual(before["deck"]["deck_id"], restored["deck"]["deck_id"])
        self.tool("next_task", ticket=placed["ticket"], bad=True)
        self.assertIsNone(self.client.get(_BASE, headers=self.friend).json()["ticket"])
        self.assertEqual(404, self.client.post(_BASE + "/reclaim", headers=self.friend, json=reclaim).status_code)

    def test_restart_logout_and_host_replacement_do_not_transfer_delegation(self):
        from server.personal_models import PersonalModels
        room, invite = self.lobby(4)
        successor, third = self.player("New host", "323456789012345678")
        self.store.join_room(successor, invite_code=invite, seat="C")
        self.pair_as(self.browser)
        self.model = self.pair_as(self.friend)
        source = self.save(self.other)
        placed = self.delegate(self.friend, room, "B", source).json()
        self.store.delete_saved_deck(self.other, source)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE rooms SET owner_guest_id=? WHERE room_id=?", (successor, room))
        self.store.personal_models = PersonalModels(self.store)
        self.assertEqual(401, self.rpc("ping", {}).status_code)
        seat = {"room_id": room, "seat": "B"}
        self.pair_as(third)
        self.assertEqual(404, self.client.post(_BASE + "/reconnect", headers=third, json=seat).status_code)
        self.model = self.pair_as(self.friend)
        reconnected = self.client.post(_BASE + "/reconnect", headers=self.friend, json=seat)
        self.assertEqual(200, reconnected.status_code, reconnected.text)
        self.assertNotEqual(placed["ticket"], reconnected.json()["ticket"])
        self.tool("next_task", ticket=placed["ticket"], bad=True)
        self.client.post("/api/v1/auth/logout", headers=self.friend)
        self.assertEqual(401, self.rpc("ping", {}).status_code)
        self.friend = self.issue(self.other, uuid4().hex)
        self.assertEqual(403, self.client.post(_BASE + "/reconnect", headers=self.friend, json=seat).status_code)
        self.model = self.pair_as(self.friend)
        self.assertEqual(200, self.client.post(_BASE + "/reconnect", headers=self.friend, json=seat).status_code)
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM guest_discord_identities WHERE guest_id=?", (self.other,))
        self.assertEqual(401, self.rpc("ping", {}).status_code)

    def test_host_removal_and_voluntary_departure_release_the_personal_seat(self):
        from server.store import StoreForbidden
        self.model = self.pair_as(self.friend)
        deck = self.save(self.other)
        for removed in (True, False):
            room, _ = self.lobby()
            placed = self.delegate(self.friend, room, "B", deck).json()
            if removed:
                host = self.store.room(room, self.owner)
                self.store.remove_seat(room, self.owner, "B", expected_token=host["seats"][1]["removal_token"])
            else:
                self.store.leave_room(room, self.other)
            with self.assertRaises(StoreForbidden):
                self.store.room(room, self.other)
            self.assertFalse(self.store.room(room, self.owner)["seats"][1].get("codex"))
            self.tool("next_task", ticket=placed["ticket"], bad=True)
            self.assertEqual([], self.client.get(_BASE, headers=self.friend).json()["recoverable"])
            self.assertEqual(404, self.client.post(_BASE + "/reconnect", headers=self.friend,
                                                   json={"room_id": room, "seat": "B"}).status_code)

    def test_legacy_source_proof_and_changed_attribution_fail_closed(self):
        from server.personal_models import PersonalModels
        self.model = self.pair_as(self.browser)
        room, _ = self.lobby()
        source = self.save(self.owner)
        placed = self.delegate(self.browser, room, "A", source).json()
        frozen = placed["room"]["seats"][0]["deck"]["deck_id"]
        seat = {"room_id": room, "seat": "A"}
        with self.store._connection(write=True) as db:
            db.execute("UPDATE decks SET preflight_json = json_remove(preflight_json, '$.personal_seat') WHERE deck_id=?",
                       (frozen,))
        self.assertEqual([], self.client.get(_BASE, headers=self.browser).json()["recoverable"])
        with self.store._connection(write=True) as db:
            db.execute("UPDATE room_codex_seats SET reasoning_effort='personal' WHERE room_id=?", (room,))
        self.store.personal_models = PersonalModels(self.store)
        self.model = self.pair_as(self.browser)
        result = self.client.post(_BASE + "/reconnect", headers=self.browser, json=seat)
        self.assertEqual(200, result.status_code, result.text)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE room_codex_seats SET source_deck_id=NULL WHERE room_id=?", (room,))
        self.tool("next_task", ticket=result.json()["ticket"], bad=True)
        self.assertEqual([], self.client.get(_BASE, headers=self.browser).json()["recoverable"])

    def test_replaced_controller_cannot_claim_current_system_participant(self):
        from server.match_artwork import room_artwork_decks
        room, _ = self.lobby()
        self.pair_as(self.browser)
        self.model = self.pair_as(self.friend)
        deck = self.save(self.other)
        placed = self.delegate(self.friend, room, "B", deck).json()
        self.assertEqual(self.other, room_artwork_decks(self.store, room)["B"].owner)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE decks SET owner_guest_id=? WHERE deck_id=?", (self.owner, deck))
        self.tool("next_task", ticket=placed["ticket"], bad=True)
        self.assertEqual([], self.client.get(_BASE, headers=self.browser).json()["recoverable"])
        self.assertEqual(404, self.client.post(_BASE + "/reconnect", headers=self.browser,
                                               json={"room_id": room, "seat": "B"}).status_code)
        self.assertNotEqual(self.owner, room_artwork_decks(self.store, room)["B"].owner)

    def test_interleaved_personal_room_turnover_selects_one_snapshot(self):
        from server.store_rooms import room_seat_rows

        room, _ = self.lobby()
        host_model = self.pair_as(self.browser)
        original_model = self.pair_as(self.friend)
        host_deck = self.save(self.owner)
        placed = self.delegate(self.friend, room, "B", self.save(self.other)).json()
        prior = placed["room"]["seats"][1]
        # Allow an independent writer to finish between the two reads. The
        # WAL is confined to this test's disposable database.
        with self.store._connection() as db:
            self.assertEqual("wal", db.execute("PRAGMA journal_mode=WAL").fetchone()[0])
        changed = False

        def turn_over(db, selected):
            nonlocal changed
            rows = room_seat_rows(db, selected)
            if not changed:
                changed = True
                self.store.remove_seat(room, self.owner, "B")
                assigned = self.client.post(_BASE + "/seats", headers=self.browser, json={
                    "room_id": room, "seat": "B", "deck_id": host_deck,
                })
                self.assertEqual(200, assigned.status_code, assigned.text)
            return rows

        with patch("server.store_rooms.room_seat_rows", side_effect=turn_over):
            old = self.store.room(room, self.owner)["seats"][1]
        self.assertTrue(changed and old["personal_delegated"])
        self.assertEqual(prior["deck"]["deck_id"], old["deck"]["deck_id"])
        self.assertNotIn("personal_mine", old)
        self.assertNotIn("deck_list_fingerprint", old["deck"])
        current = self.store.room(room, self.owner)["seats"][1]
        self.assertTrue(current["personal_mine"])
        self.assertNotEqual(prior["deck"]["deck_id"], current["deck"]["deck_id"])
        self.assertIn("deck_list_fingerprint", current["deck"])
        self.model = original_model
        self.tool("next_task", ticket=placed["ticket"], bad=True)
        self.assertIsNone(self.client.get(_BASE, headers=self.friend).json()["ticket"])
        other_session = self.issue(self.owner, uuid4().hex)
        self.pair_as(other_session)
        occupied = self.client.post(_BASE + "/reconnect", headers=other_session, json={"room_id": room, "seat": "B"})
        self.assertEqual(409, occupied.status_code)
        old_ticket = self.client.get(_BASE, headers=self.browser).json()["ticket"]
        self.client.delete(_BASE + "/tasks/" + old_ticket, headers=self.browser).raise_for_status()
        fresh = self.client.post(_BASE + "/reconnect", headers=other_session, json={"room_id": room, "seat": "B"})
        self.assertEqual(200, fresh.status_code)
        self.assertNotEqual(old_ticket, fresh.json()["ticket"])
        self.model = host_model
        self.tool("next_task", ticket=old_ticket, bad=True)
        self.tool("next_task", ticket=fresh.json()["ticket"], bad=True)

    def test_stale_or_orphaned_pilot_keeps_occupancy_without_private_deck_or_controls(self):
        from dataclasses import replace
        from server.personal_seats import personal_seats

        room, _ = self.lobby()
        self.pair_as(self.friend)
        self.delegate(self.friend, room, "B", self.save(self.other)).raise_for_status()
        with self.store._connection() as db:
            pilot, = personal_seats(db, room=room)

        def check():
            row = self.store.room(room, self.owner)["seats"][1]
            self.assertTrue(row["personal_pilot"])
            self.assertIsNone(row["deck"])
            self.assertNotIn("personal_mine", row)
            self.assertNotIn("personal_delegated", row)

        for mismatch in ("participant", "submitted", "room"):
            stale = replace(pilot, owner=self.owner, **{mismatch: uuid4().hex})
            with self.subTest(field=mismatch), patch("server.store_rooms.personal_seats", return_value=[stale]):
                check()
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM room_members WHERE room_id=? AND guest_id=?", (room, self.other))
        check()

    def test_eligibility_session_scope_and_mcp_auth(self):
        guest, token = self.store.create_guest("Unlinked")
        for headers in [_auth(token), self.friend]:
            self.store.admin_guest_id = self.other
            self.assertEqual(403, self.client.post(_BASE, headers=headers, json={"name": "test"}).status_code)
        path = self.begin()
        self.assertEqual(401, self.rpc("ping", {}, self.browser).status_code)
        self.assertEqual(403, self.rpc("ping", {}, {**self.model, "Origin": "https://other.example"}).status_code)
        self.assertEqual(400, self.rpc("ping", {}, {**self.model, "MCP-Protocol-Version": "unknown"}).status_code)
        self.assertEqual(401, self.client.get("/api/v1/me", headers=self.model).status_code)
        self.assertEqual(405, self.client.get(_MCP).status_code)
        init = self.rpc("initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
        self.assertEqual("2025-06-18", init["protocolVersion"])
        self.assertEqual(202, self.client.post(_MCP, headers=self.model, json={
            "jsonrpc": "2.0", "method": "notifications/initialized",
        }).status_code)
        tools = self.rpc("tools/list", {}).json()["result"]["tools"]
        self.assertEqual({"connect", "next_task", "play", "return_work"}, {tool["name"] for tool in tools})
        self.tool("next_task", ticket="0" * 32, bad=True)
        code = self.tool("connect")["confirmation_code"]
        self.tool("connect", bad=True)
        same_owner = self.issue(self.owner, uuid4().hex)
        self.assertEqual(404, self.client.post(path, headers=same_owner, json={"code": code}).status_code)
        self.assertEqual(200, self.client.post(path, headers=self.browser, json={"code": code}).status_code)
        self.assertEqual(404, self.client.post(path, headers=self.browser, json={"code": code}).status_code)
        state = self.client.get(_BASE, headers=same_owner)
        self.assertFalse(state.json()["devices"][0]["current"])
        self.assertNotIn(self.model["Authorization"].split()[-1], state.text)
        self.assertEqual([], self.client.get(_BASE, headers=self.friend).json()["devices"])
        self.assertEqual(404, self.client.delete(_BASE + "/" + self.id, headers=self.friend).status_code)
        self.assertEqual(200, self.client.delete(_BASE + "/" + self.id, headers=same_owner).status_code)
        self.assertEqual(401, self.rpc("ping", {}).status_code)

    def test_pairing_expiry_and_logout(self):
        self.begin()
        next(iter(self.store.personal_models.devices.values())).expires = 0
        self.assertEqual(401, self.rpc("ping", {}).status_code)
        self.pair()
        self.assertEqual(200, self.client.post("/api/v1/auth/logout", headers=self.browser).status_code)
        fresh = self.issue(self.owner, uuid4().hex)
        self.assertEqual([], self.client.get(_BASE, headers=fresh).json()["devices"])
        self.assertEqual(401, self.rpc("ping", {}).status_code)
        self.browser = fresh
        self.pair()
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM guest_extra_sessions WHERE guest_id = ?", (self.owner,))
        self.assertEqual(401, self.rpc("ping", {}).status_code)

    def test_local_grants_and_personal_access_are_independent(self):
        role = uuid4().hex
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)", (
                role, "Artwork", json.dumps(["deck.codex_artwork", "admin.manage_roles"]),
            ))
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (self.owner, role))
        self.pair()
        before = self.client.get(_BASE, headers=self.browser).json()
        self.assertTrue(before["local_artwork"] and before["devices"][0]["ready"])
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM access_grants WHERE guest_id = ?", (self.owner,))
        after = self.client.get(_BASE, headers=self.browser).json()
        self.assertFalse(after["local_artwork"])
        self.assertTrue(after["devices"][0]["ready"])
        self.store.admin_guest_id = self.owner
        self.assertEqual(401, self.rpc("ping", {}).status_code)
        admin = self.client.get(_BASE, headers=self.browser).json()
        self.assertTrue(admin["local_artwork"])
        self.assertFalse(admin["eligible"])
        self.assertEqual([], admin["devices"])
        self.assertEqual(403, self.client.post(_BASE, headers=self.browser, json={"name": "test"}).status_code)

    def test_removal_frees_device_and_old_ticket_cannot_attach_to_new_seat(self):
        self.pair()
        deck = self.save(self.owner)
        room = self.client.post("/api/v1/rooms", headers=self.browser, json={
            "player_count": 2, "visibility": "invite",
        }).json()["room"]
        body = {"room_id": room["room_id"], "seat": "B", "deck_id": deck}
        assigned = self.client.post(_BASE + "/seats", headers=self.browser, json=body).json()
        other = self.client.post(_BASE + "/seats", headers=self.browser, json={
            **body, "seat": "A", "replace_own_seat": True,
        })
        self.assertEqual(409, other.status_code)
        self.store.remove_seat(room["room_id"], self.owner, "B")
        self.assertIsNone(self.client.get(_BASE, headers=self.browser).json()["ticket"])
        replacement = self.client.post(_BASE + "/seats", headers=self.browser, json=body).json()
        self.assertNotEqual(assigned["ticket"], replacement["ticket"])
        self.tool("next_task", ticket=assigned["ticket"], bad=True)

    def test_invalid_proof_lockout_and_invalid_transport(self):
        path = self.begin()
        code = self.tool("connect")["confirmation_code"]
        wrong = "123456" if code != "123456" else "654321"
        for _ in range(5):
            self.assertEqual(403, self.client.post(path, headers=self.browser, json={"code": wrong}).status_code)
        self.assertEqual(401, self.rpc("ping", {}).status_code)
        self.pair()
        response = self.client.post(_MCP, headers={**self.model, "Content-Type": "application/json"},
                                    content=b'{"method":"a","method":"b"}')
        self.assertEqual(-32700, response.json()["error"]["code"])
        self.assertEqual(401, self.client.post(_MCP + "?key=invalid", headers=self.model).status_code)
        self.assertEqual(-32601, self.rpc("resources/list", {}).json()["error"]["code"])
        self.tool("run", command="test", bad=True)

    def test_credentials_and_tickets_are_not_logged_or_echoed(self):
        from server.__main__ import _CredentialAccessFilter

        self.pair()
        credential = self.model["Authorization"].split(" ")[1]
        bad = self.client.post(_BASE, headers=self.browser, json={"credential": credential})
        self.assertEqual(422, bad.status_code)
        self.assertNotIn(credential, bad.text)
        self.assertEqual(413, self.client.post(_BASE, headers=self.browser, json={
            "name": "x" * 32768,
        }).status_code)
        self.assertEqual(413, self.rpc("ping", {"data": "x" * 65536}).status_code)
        for target in [_MCP + "?key=" + credential, _BASE + "/tasks/" + credential]:
            args = ("127.0.0.1", "POST", target, "1.1", 400)
            record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "%s %s %s %s %s", args, None)
            self.assertTrue(_CredentialAccessFilter().filter(record))
            self.assertNotIn(credential, record.getMessage())
        self.assertNotIn(credential, repr(self.store.personal_models.devices))

    def test_large_personal_illustration_is_only_saved_on_explicit_import(self):
        self.pair()
        deck = self.save(self.owner)
        artwork = "/api/v1/me/decks/" + deck + "/artwork"
        oracle = self.runtime.card_db.lookup("Swamp").oracle_id
        ticket = self.client.post(_BASE + "/tasks", headers=self.browser, json={
            "kind": "artwork", "deck_id": deck, "oracle": oracle,
        }).json()["ticket"]
        large = self.rpc("tools/call", {"name": "return_work", "arguments": {
            "ticket": ticket, "output": "x" * 7_020_000,
        }})
        self.assertEqual(413, large.status_code)
        data = BytesIO()
        Image.frombytes("RGB", (1024, 768), random.Random(17).randbytes(1024 * 768 * 3)).save(data, "PNG")
        self.assertGreater(len(data.getvalue()), 1024 * 1024)
        self.tool("return_work", ticket=ticket, output=b64encode(data.getvalue()).decode())
        png = self.client.get(_BASE + "/tasks/" + ticket, headers=self.browser).json()["result"]
        workspace = self.client.get(artwork, headers=self.browser).json()
        self.assertEqual([], workspace["candidates"])
        response = self.client.post(artwork + "/candidates/import", headers=self.browser, json={
            "deck_revision": workspace["deck_revision"], "oracle": oracle,
            "face": 0, "kind": "illustration", "png": png,
        })
        self.assertEqual(201, response.status_code, response.text)
        self.client.delete(_BASE + "/tasks/" + ticket, headers=self.browser)
        saved = artwork + "/candidates/" + response.json()["candidate"] + "/image"
        retrieved = self.client.get(saved, headers=self.browser).json()["png"]
        self.assertEqual(b64decode(png), b64decode(retrieved))
        self.assertEqual(404, self.client.get(saved, headers=self.friend).status_code)

    def test_paired_device_cannot_use_paid_server_artwork_and_bootstrap_requires_codex(self):
        self.pair()
        deck = self.save(self.owner)
        base = "/api/v1/me/decks/" + deck + "/artwork"
        provider = SimpleNamespace(generate=Mock(), edit_illustration=Mock(), generate_full_card=Mock())

        def routes(pairing):
            app = FastAPI()
            app.state.runtime = self.runtime
            register_deck_artwork_routes(app, self.store.path.parent / "alternate.sqlite3",
                                         provider=provider, codex_pairing=pairing)
            return self.enterContext(TestClient(app))

        remote = routes(None)
        local = routes(CodexArtworkPairing(b"fixture"))

        def check(client, allowed):
            workspace = client.get(base, headers=self.browser).json()
            self.assertEqual(allowed, workspace["generation_available"])
            self.assertEqual(allowed, workspace["editing_available"])
            self.assertEqual(allowed, workspace["manual_card_generation_available"])
            if not allowed:
                response = client.post(base + "/candidates/generate", headers=self.browser, json={
                    "deck_revision": workspace["deck_revision"],
                    "oracle": self.runtime.card_db.lookup("Swamp").oracle_id, "face": 0,
                })
                self.assertEqual(403, response.status_code, response.text)
                provider.generate.assert_not_called()
                provider.generate_full_card.assert_not_called()

        check(remote, False)
        check(local, False)
        grant_artwork(self.store, self.owner)
        check(remote, True)
        check(local, True)
        self.store.admin_guest_id = self.owner
        check(remote, False)
        check(local, True)

    def test_cancellation_expiry_and_session_loss_during_png_validation_discard_the_result(self):
        self.pair()
        deck = self.save(self.owner)
        for event in ("cancel", "expire", "logout"):
            with self.subTest(event=event):
                ticket = self.client.post(_BASE + "/tasks", headers=self.browser, json={
                    "kind": "artwork", "deck_id": deck, "oracle": self.runtime.card_db.lookup("Swamp").oracle_id,
                }).json()["ticket"]
                models = self.store.personal_models
                device = models.authenticate(self.model["Authorization"][7:])
                task = models.task(device, ticket)

                def interrupt(raw):
                    if event == "cancel":
                        models.cancel(device, ticket)
                    elif event == "expire":
                        task.expires = 0
                    else:
                        with self.store._connection(write=True) as db:
                            db.execute("DELETE FROM guest_extra_sessions WHERE guest_id = ?", (self.owner,))
                    return raw

                with patch("server.personal_model_routes.clean_artwork_png", side_effect=interrupt):
                    self.tool("return_work", ticket=ticket, output="YWJj", bad=True)
                self.assertIsNone(task.result)

    def test_personal_shortcut_respects_nonmaximum_count_and_releases_every_cursor(self):
        shortcut = {"stage": "offer", "proposer": "B", "revision": 4, "id": "loop",
                    "target": "A", "max_repeats": 8}
        actor = SimpleNamespace(
            inspect=AsyncMock(return_value={"loop_pending": True}),
            loop_shortcut=AsyncMock(return_value=shortcut),
            observe=AsyncMock(return_value={
                "packet": {"principal": "pilot:B", "state": {}}, "lifecycle": {"status": "active"},
            }),
            drop_projection_cursor=AsyncMock(),
        )
        runtime = SimpleNamespace(store=self.store, actor=AsyncMock(return_value=actor),
                                  hub=SimpleNamespace(version=lambda _: 1, notify=Mock()),
                                  codex_lobby=SimpleNamespace(_starting_list=lambda *_: {}))
        binding = SeatBinding("room", "B", "participant")
        self.pair()
        device = self.store.personal_models.authenticate(self.model["Authorization"][7:])
        with patch("server.personal_pilot._admit", return_value=("game", "active")):
            offered = asyncio.run(pilot(runtime, device, binding, None))
            result = asyncio.run(pilot(runtime, device, binding, {
                "turn": offered["turn"], "action_index": 0, "choices_json": '{"repeat_count":2}',
            }))
            self.assertEqual("accepted", result["status"])
            self.assertEqual(2, actor.loop_shortcut.await_args.args[1]["repeat_count"])
            actor.observe.side_effect = asyncio.CancelledError()
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(pilot(runtime, device, binding, None))
            self.assertEqual([call.kwargs["cursor_key"] for call in actor.observe.await_args_list],
                             [call.args[0] for call in actor.drop_projection_cursor.await_args_list])

    def test_deck_tasks_are_scoped_and_do_not_save_or_launch_local_codex(self):
        self.pair()
        deck = self.save(self.owner)
        foreign = self.save(self.other)
        create = _BASE + "/tasks"
        self.assertEqual(404, self.client.post(create, headers=self.browser, json={
            "kind": "review", "deck_id": foreign,
        }).status_code)
        self.assertEqual(403, self.client.post(create, headers=self.friend, json={
            "kind": "primer", "deck_id": deck,
        }).status_code)
        self.assertEqual({"review": False, "primer": False},
                         self.client.get("/api/v1/me/deck-editor/codex", headers=self.browser).json())
        for kind in ("review", "primer", "artwork"):
            body = {"kind": kind, "deck_id": deck}
            output = "A deck report."
            if kind == "artwork":
                body["oracle"] = self.runtime.card_db.lookup("Swamp").oracle_id
                image = BytesIO()
                Image.new("RGB", (2, 2)).save(image, "PNG")
                output = b64encode(image.getvalue()).decode()
            created = self.client.post(create, headers=self.browser, json=body)
            self.assertEqual(200, created.status_code, created.text)
            ticket = created.json()["ticket"]
            self.tool("next_task", ticket=ticket, seat="B", bad=True)
            self.tool("next_task", ticket=uuid4().hex, bad=True)
            prompt = self.tool("next_task", ticket=ticket)["prompt"]
            self.assertIn("Swamp", prompt)
            if kind == "artwork":
                self.assertNotIn("Yargle", prompt)
                self.tool("return_work", ticket=ticket, output="https://invalid.example", bad=True)
            self.tool("return_work", ticket=ticket, output=output)
            self.tool("return_work", ticket=ticket, output=output, bad=True)
            path = create + "/" + ticket
            self.assertEqual(403, self.client.get(path, headers=self.friend).status_code)
            self.assertTrue(self.client.get(path, headers=self.browser).json()["result"])
            self.assertEqual(200, self.client.delete(path, headers=self.browser).status_code)
            self.tool("next_task", ticket=ticket, bad=True)
        self.assertFalse(self.store.saved_deck_primer(self.owner, deck)["markdown"])

    def test_fixed_personal_seat_plays_real_decision_and_fences_reconnect(self):
        self.pair()
        deck = self.save(self.owner)
        room = self.client.post("/api/v1/rooms", headers=self.browser, json={
            "player_count": 2, "seed": 17, "visibility": "invite",
        }).json()["room"]
        room_id = room["room_id"]
        base = "/api/v1/rooms/" + room_id
        seat = {"room_id": room_id, "seat": "B"}
        body = {**seat, "deck_id": deck}
        self.assertEqual(403, self.client.put(base + "/codex-seats/B", headers=self.browser, json={}).status_code)
        self.assertEqual(404, self.client.post(_BASE + "/seats", headers=self.browser, json={
            **body, "deck_id": self.save(self.other),
        }).status_code)
        response = self.client.post(_BASE + "/seats", headers=self.browser, json=body)
        self.assertEqual(200, response.status_code, response.text)
        pilot = response.json()["room"]["seats"][1]
        self.assertTrue(pilot["personal_pilot"])
        self.assertNotIn("codex_speed", pilot)
        old = response.json()["ticket"]
        deck = self.client.put(base + "/deck", headers=self.browser, json={
            "name": "Host deck", "commander": "Yargle and Multani", "decklist": "99 Swamp",
        })
        self.assertEqual(200, deck.status_code, deck.text)
        self.client.delete(_BASE + "/tasks/" + old, headers=self.browser)
        denied = self.client.post(base + "/start", headers=self.browser, json={"first_player": "B"})
        self.assertEqual(403, denied.status_code, denied.text)
        ticket = self.client.post(_BASE + "/reconnect", headers=self.browser, json=seat).json()["ticket"]
        self.tool("next_task", ticket=old, bad=True)
        started = self.client.post(base + "/start", headers=self.browser, json={"first_player": "B"})
        self.assertEqual(200, started.status_code, started.text)
        game_id = started.json()["game_id"]
        self.assertEqual({}, self.store.game_codex_seats(game_id))
        state = self.tool("next_task", ticket=ticket)
        self.assertEqual("choose", state["status"])
        self.assertEqual("B", state["position"]["seat"])
        for field in ("cap", "capability", "command_id", "decision_id"):
            self.assertNotIn('"' + field + '"', json.dumps(state))
        index = next(offer["action_index"] for offer in state["position"]["offers"] if offer["action"] == "keep")
        move = {"turn": state["turn"], "ticket": ticket, "action_index": index, "choices_json": "{}"}
        self.tool("play", **move, seat="A", bad=True)
        self.tool("play", **{**move, "turn": "0" * 64}, bad=True)
        self.assertEqual("accepted", self.tool("play", **move)["status"])
        self.tool("play", **move, bad=True)
        self.client.delete(_BASE + "/" + self.id, headers=self.browser)
        self.assertEqual(401, self.rpc("tools/call", {"name": "play", "arguments": move}).status_code)
