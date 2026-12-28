"""Exercise the real browser/MCP boundary without starting Codex or contacting Discord."""

from __future__ import annotations

import asyncio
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
