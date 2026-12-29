from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
import secrets
import struct
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
import zlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune import DeckDefinition, deck_list_fingerprint
from quorune.bulk import ScryfallBulkItem
from quorune.card_printing import CardPrinting
from quorune.carddb import CardDatabase, build_card_database
from quorune.https_fetch import HttpsFetchBudget
from quorune.persistence import SQLITE_SCHEMA
from quorune.record import database_fingerprint
from server.app import ServerSettings, create_app
from server.data import CardImageCache, ManagedScryfallData
from server.deck_artwork_media import MAX_ARTWORK_BYTES
from server.deck_artwork_routes import _MAX_IMPORT_REQUEST
from server.request_body_limit import MAX_HTTP_BODY_BYTES, RequestBodyLimit
from server.store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound


class _ImageResponse(BytesIO):
    def __init__(self, payload: bytes):
        super().__init__(payload)
        self.headers = {"Content-Type": "image/jpeg", "Content-Length": str(len(payload))}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _build_database(root: Path, *, image_host: str | None = "cards.scryfall.io", **card_fields) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    oracle = root / "oracle.jsonl"
    rulings = root / "rulings.jsonl"
    oracle.write_text(
        json.dumps(
            {
                "oracle_id": "12345678-1234-1234-1234-1234567890ab",
                "name": "Setup Test Card",
                "mana_cost": "{1}",
                "cmc": 1,
                "type_line": "Artifact",
                "oracle_text": "{T}: Add {C}.",
                "legalities": {"commander": "legal"},
                "image_uris": {
                    "small": f"https://{image_host}/small/front/test.jpg",
                    "normal": f"https://{image_host}/normal/front/test.jpg",
                } if image_host is not None else {},
                **card_fields,
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    rulings.write_text("", encoding="utf-8")
    database = root / "cards.sqlite3"
    build_card_database(oracle, rulings, database)
    with closing(sqlite3.connect(database)) as connection:
        connection.executemany(
            "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
            [
                ("scryfall_oracle_updated_at", "old-oracle"),
                ("scryfall_rulings_updated_at", "old-rulings"),
            ],
        )
        connection.commit()
    return database


class RequestBodyLimitTests(unittest.IsolatedAsyncioTestCase):
    async def send_json(self, *chunks: bytes, declared: int | None = None):
        app = FastAPI()
        app.add_middleware(RequestBodyLimit, max_bytes=7)

        @app.post("/")
        async def echo(body: dict[str, int]):
            return body

        headers = [(b"content-type", b"application/json")]
        if declared is not None:
            headers.append((b"content-length", str(declared).encode("ascii")))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "path": "/",
            "raw_path": b"/",
            "root_path": "",
            "query_string": b"",
            "scheme": "http",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
        }
        received = 0
        sent = []

        async def receive():
            nonlocal received
            chunk = chunks[received]
            received += 1
            return {"type": "http.request", "body": chunk, "more_body": received < len(chunks)}

        async def send(message):
            sent.append(message)

        await app(scope, receive, send)
        return sent[0]["status"], json.loads(sent[1]["body"]), received

    async def test_declared_http_limit_rejects_before_reading(self):
        status, payload, received = await self.send_json(b"{}", declared=8)
        self.assertEqual(413, status)
        self.assertEqual("Request body exceeds the size limit", payload["detail"])
        self.assertEqual(0, received)

    async def test_chunked_json_exactly_at_the_limit_reaches_the_route(self):
        status, payload, received = await self.send_json(b'{"v"', b":1}")
        self.assertEqual((200, {"v": 1}, 2), (status, payload, received))

    async def test_actual_stream_size_has_its_own_limit(self):
        for declared in (None, 5):
            with self.subTest(declared=declared):
                status, payload, received = await self.send_json(b'{"v":', b"12}", declared=declared)
                self.assertEqual(413, status)
                self.assertEqual("Request body exceeds the size limit", payload["detail"])
                self.assertEqual(2, received)

    async def test_websocket_receive_is_passed_to_the_application(self):
        async def receive():
            return {"type": "websocket.receive", "text": "ordinary frame"}

        async def send(_message):
            pass

        async def app(scope, passed_receive, _send):
            self.assertEqual("websocket", scope["type"])
            self.assertIs(receive, passed_receive)
            self.assertEqual("ordinary frame", (await passed_receive())["text"])

        await RequestBodyLimit(app, max_bytes=1)({"type": "websocket"}, receive, send)


class RequestBodyLimitAppTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = create_app(ServerSettings(
            card_db=_build_database(root),
            database=root / "server.sqlite3",
            game_root=root / "games",
            bulk_dir=root / "bulk",
            card_snapshot_dir=root / "snapshots",
            image_cache=root / "images",
            static_dir=root / "browser",
        ))
        self.client = self.enterContext(TestClient(app))

    def test_public_app_enforces_http_size_with_cors(self):
        origin = "http://localhost:5173"
        oversized = self.client.post(
            "/api/v1/guests", content=b"{}",
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(MAX_HTTP_BODY_BYTES + 1),
                "Origin": origin,
            },
        )
        self.assertEqual(413, oversized.status_code)
        self.assertEqual(origin, oversized.headers["Access-Control-Allow-Origin"])
        self.assertEqual(201, self.client.post("/api/v1/guests", json={"display_name": "Host"}).status_code)

    def test_deck_import_and_maximum_png_upload_remain_usable(self):
        self.assertGreaterEqual(MAX_HTTP_BODY_BYTES, _MAX_IMPORT_REQUEST)
        guest = self.client.post("/api/v1/guests", json={"display_name": "Deck host"}).json()
        headers = {"Authorization": f"Bearer {guest['access_token']}"}
        imported = self.client.post("/api/v1/me/deck-editor/import", headers=headers, json={
            "name": "Fixture deck", "text": "1 Setup Test Card",
        })
        self.assertEqual(200, imported.status_code, imported.text)
        draft = imported.json()["deck"]
        saved = self.client.post("/api/v1/me/decks/draft", headers=headers, json={
            "name": draft["name"], "entries": draft["entries"],
        })
        self.assertEqual(200, saved.status_code, saved.text)
        deck_id = saved.json()["deck"]["id"]
        artwork = f"/api/v1/me/decks/{deck_id}/artwork"
        existing = self.client.get(artwork, headers=headers)
        self.assertEqual(200, existing.status_code, existing.text)

        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I4s", len(data), kind) + data + struct.pack(">I", zlib.crc32(kind + data))

        head = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        end = chunk(b"IDAT", zlib.compress(b"\x00\x11\x22\x33")) + chunk(b"IEND", b"")
        label = b"Comment\x00"
        padding_bytes = MAX_ARTWORK_BYTES - len(head) - len(end) - len(label) - 12
        png = head + chunk(b"tEXt", label + b"x" * padding_bytes) + end
        self.assertEqual(MAX_ARTWORK_BYTES, len(png))
        uploaded = self.client.post(f"{artwork}/candidates/import", headers=headers, json={
            "deck_revision": existing.json()["deck_revision"],
            "oracle": "12345678-1234-1234-1234-1234567890ab",
            "face": 0,
            "png": base64.b64encode(png).decode("ascii"),
        })
        self.assertEqual(201, uploaded.status_code, uploaded.text)
        candidate = uploaded.json()["candidate"]
        stored = self.client.get(f"{artwork}/candidates/{candidate}/image", headers=headers)
        self.assertEqual(200, stored.status_code, stored.text)
        self.assertEqual(head + end, base64.b64decode(stored.json()["png"]))



class GamesDirectoryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root
        app = create_app(ServerSettings(
            card_db=_build_database(root),
            database=root / "server.sqlite3",
            game_root=root / "games",
            bulk_dir=root / "bulk",
            card_snapshot_dir=root / "snapshots",
            image_cache=root / "images",
            static_dir=root / "browser",
        ))
        self.client = self.enterContext(TestClient(app))
        self.runtime = app.state.runtime
        self.store = self.runtime.store

    def guest(self, name):
        response = self.client.post("/api/v1/guests", json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        result = response.json()
        self.client.cookies.clear()
        return result["guest"]["guest_id"], {"Authorization": "Bearer " + result["access_token"]}

    def create_room(self, auth, options):
        response = self.client.post("/api/v1/rooms", headers=auth, json=options)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def test_my_deck_reads_the_authenticated_seats_frozen_submission_and_pinned_catalog(self):
        owner_id, owner = self.guest("Deck owner")
        other_id, other = self.guest("Other player")
        _, spectator = self.guest("Deck spectator")
        _, outsider = self.guest("Outside the game")
        created = self.create_room(owner, {"player_count": 2})
        room_id = created["room"]["room_id"]
        invite = {"invite_code": created["invite_code"]}
        joined = self.client.post("/api/v1/rooms/join", headers=other, json={**invite, "seat": "B"})
        self.assertEqual(200, joined.status_code, joined.text)
        watched = self.client.post("/api/v1/rooms/watch", headers=spectator, json=invite)
        self.assertEqual(200, watched.status_code, watched.text)

        deck = DeckDefinition.from_dict({
            "name": "Frozen submission",
            "commanders": ["Pinned Fixture Card"],
            "source": "private-deck-origin",
            "metadata": {"note": "private-deck-note"},
            "entries": [
                {"name": "Pinned Fixture Card", "quantity": 1, "board": "commander"},
                {"name": "Catalog unavailable", "quantity": 98, "board": "mainboard", "tags": ["private-tag"],
                 "printing": {"set_code": "tst", "collector_number": "13", "finish": "foil",
                              "provider_id": "private-printing-provider"}},
                {"name": "Companion entry", "quantity": 1, "board": "companion"},
                {"name": "Considering only", "quantity": 1, "board": "maybeboard"},
                {"name": "Sideboard only", "quantity": 1, "board": "sideboard"},
            ],
        })
        fingerprint = deck_list_fingerprint(deck)
        saved = self.store.save_library_deck(owner_id, deck, fingerprint=fingerprint, previous_id=None)
        with patch("server.store.programs_ready", return_value=True):
            frozen = self.store.save_deck(owner_id, room_id, self.store.saved_deck(owner_id, saved["id"]),
                                          fingerprint=fingerprint, preflight={})
        other_deck = DeckDefinition.from_dict({
            "name": "Other frozen deck", "commanders": [],
            "entries": [{"name": "Other private list card", "quantity": 100, "board": "mainboard"}],
        })
        with patch("server.store.programs_ready", return_value=True):
            self.store.save_deck(other_id, room_id, other_deck, fingerprint=deck_list_fingerprint(other_deck), preflight={})

        pinned = _build_database(
            self.root / "pinned", name="Pinned Fixture Card", image_host=None,
            oracle_id="87654321-1234-1234-1234-1234567890ab", mana_cost="{2}{G}", cmc=3,
            colors=["G"], color_identity=["U", "G"],
        )
        live = _build_database(
            self.root / "live", name="Pinned Fixture Card", image_host=None,
            colors=["R"], color_identity=["R"],
        )
        with closing(sqlite3.connect(pinned)) as connection:
            connection.execute("UPDATE metadata SET value='pinned' WHERE key='scryfall_oracle_updated_at'")
            connection.commit()
        with CardDatabase(pinned) as database:
            pinned_fingerprint = database_fingerprint(database)["metadata_hash"]
        snapshots = self.root / "snapshots"
        snapshots.mkdir(exist_ok=True)
        shutil.copyfile(pinned, snapshots / f"{pinned_fingerprint}.sqlite3")
        game_id = "a" * 32
        record = self.root / "games" / game_id
        manifest = record / "manifest.json"

        def save_record():
            record.mkdir()
            manifest.write_text(json.dumps({"scryfall": {"metadata_hash": pinned_fingerprint}}), encoding="utf-8")

        self.store.commit_started_game(
            room_id, game_id, str(record), 12,
            expected_roster=self.store.start_spec(room_id, owner_id).roster, save_record=save_record,
        )
        revised = DeckDefinition.from_dict({"name": "Later saved revision", "entries": []})
        updated = self.store.save_library_deck(owner_id, revised, fingerprint=deck_list_fingerprint(revised),
                                               previous_id=saved["id"])
        self.assertNotEqual(saved["id"], updated["id"])
        self.store.delete_saved_deck(owner_id, frozen["deck_id"])
        with self.assertRaises(StoreNotFound):
            self.store.saved_deck(owner_id, frozen["deck_id"])

        path = f"/api/v1/games/{game_id}/my-deck"
        game_before = self.store.game_row(game_id)
        with (
            CardDatabase(live) as live_catalog,
            patch.object(self.runtime, "card_db", live_catalog),
            patch.object(self.runtime, "actor", side_effect=AssertionError("A deck read opened the game actor")),
            patch.object(self.runtime, "_database_for_game", wraps=self.runtime._database_for_game) as catalog,
        ):
            for auth, status in (({}, 401), (spectator, 403), (outsider, 403)):
                with self.subTest(status=status, auth=bool(auth)):
                    denied = self.client.get(path, headers=auth, params={"seat": "A", "deck_id": frozen["deck_id"]})
                    self.assertEqual(status, denied.status_code, denied.text)
                    self.assertIn("no-store", denied.headers["Cache-Control"])
                    self.assertNotIn("Frozen submission", denied.text)
            catalog.assert_not_called()

            own = self.client.get(path, headers=owner, params={"seat": "B"})
            self.assertEqual(200, own.status_code, own.text)
            self.assertEqual("private, no-store", own.headers["Cache-Control"])
            projection = own.json()
            self.assertEqual({
                "name": "Frozen submission", "commanders": ["Pinned Fixture Card"],
                "entries": [
                    {"name": "Pinned Fixture Card", "quantity": 1, "board": "commander", "printing": None},
                    {"name": "Catalog unavailable", "quantity": 98, "board": "mainboard",
                     "printing": {"set_code": "tst", "collector_number": "13", "finish": "foil"}},
                    {"name": "Companion entry", "quantity": 1, "board": "companion", "printing": None},
                ],
            }, projection["deck"])
            self.assertEqual({"deck", "card_details"}, set(projection))
            self.assertEqual({
                "Pinned Fixture Card": {"cid": "87654321", "mana_cost": "{2}{G}", "mana_value": 3.0,
                                        "type_line": "Artifact", "color_identity": ["U", "G"],
                                        "colors": ["G"], "produced_mana": []},
            }, projection["card_details"])
            catalog.assert_called_once_with(game_id)

            opponent = self.client.get(path, headers=other, params={"seat": "A", "guest_id": owner_id})
            self.assertEqual(200, opponent.status_code, opponent.text)
            self.assertEqual("Other frozen deck", opponent.json()["deck"]["name"])
            self.assertNotIn("Pinned Fixture Card", opponent.text)

            manifest.unlink()
            without_metadata = self.client.get(path, headers=owner)
            self.assertEqual({"deck": projection["deck"], "card_details": {}}, without_metadata.json())
        self.assertEqual(game_before, self.store.game_row(game_id))

    def test_default_public_and_invite_only_entries_keep_seat_admission_separate(self):
        _, first_host = self.guest("Public owner")
        _, private_host = self.guest("Invitation owner")
        _, viewer = self.guest("Directory reader")
        public = self.create_room(first_host, {})["room"]
        hidden = self.create_room(private_host, {"visibility": "invite"})
        invite_only = hidden["room"]
        self.assertEqual("public", public["visibility"])
        browse = self.client.get("/api/v1/public/rooms", headers=viewer)
        self.assertEqual(200, browse.status_code, browse.text)
        entries = {row["room_id"]: row for row in browse.json()["rooms"]}
        self.assertEqual(("public", "Public owner"), (
            entries[public["room_id"]]["visibility"], entries[public["room_id"]]["host_name"],
        ))
        private_entry = entries[invite_only["room_id"]]
        self.assertEqual(("invite", ""), (private_entry["visibility"], private_entry["host_name"]))
        self.assertEqual(
            {"room_id", "host_name", "seat_count", "occupied", "status", "format_profile", "visibility"},
            set(private_entry),
        )
        self.assertEqual(403, self.client.post(
            "/api/v1/public/rooms/" + invite_only["room_id"] + "/join", headers=viewer, json={},
        ).status_code)
        with self.store._connection() as connection:
            self.assertEqual(1, connection.execute(
                "SELECT count(*) FROM room_members WHERE room_id=?", (invite_only["room_id"],),
            ).fetchone()[0])
        invited = self.client.post(
            "/api/v1/rooms/join", headers=viewer, json={"invite_code": hidden["invite_code"], "seat": "B"},
        )
        self.assertEqual(200, invited.status_code, invited.text)
        room = invited.json()["room"]
        self.assertFalse(room["spectator"])
        self.assertEqual(["B"], [seat["seat"] for seat in room["seats"] if seat["mine"]])

    def test_invite_only_watch_rejects_ordinary_spectators_and_preserves_owner(self):
        owner_id, owner = self.guest("Private table owner")
        viewer_id, viewer = self.guest("Former spectator")
        created = self.create_room(owner, {"visibility": "invite"})
        room_id = created["room"]["room_id"]
        watch = self.client.post("/api/v1/rooms/watch", headers=viewer, json={"invite_code": created["invite_code"]})
        self.assertEqual(403, watch.status_code, watch.text)
        game_id = "c" * 32
        with self.store._connection(write=True) as connection:
            connection.execute(
                "INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at) "
                "VALUES (?, ?, 'active', ?, 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')",
                (game_id, room_id, str(self.root / "games" / game_id)),
            )
            connection.execute(
                "INSERT INTO room_members(room_id, guest_id, spectator, joined_at) "
                "VALUES (?, ?, 1, '2026-01-01T00:00:00+00:00')",
                (room_id, viewer_id),
            )
            connection.execute("UPDATE room_members SET spectator=1 WHERE room_id=? AND guest_id=?", (room_id, owner_id))
        for accessor, identity in ((self.store.room, room_id), (self.store.game_membership, game_id),
                                   (self.store.game_summary, game_id)):
            with self.subTest(accessor=accessor.__name__):
                with self.assertRaises(StoreForbidden):
                    accessor(identity, viewer_id)
                self.assertTrue(accessor(identity, owner_id)["spectator"])
        directory = self.client.get("/api/v1/public/games", headers=viewer)
        self.assertEqual(200, directory.status_code, directory.text)
        result = directory.json()["games"]
        self.assertEqual([(game_id, "invite", "")], [(row["game_id"], row["visibility"], row["host"]) for row in result])
        self.assertEqual(404, self.client.post(
            f"/api/v1/public/games/{game_id}/watch", headers=viewer, json={},
        ).status_code)


class PublicDeckDiscoveryTests(unittest.TestCase):
    drafts = "/api/v1/me/decks/draft"
    discovery = "/api/v1/public/decks"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.database = self.root / "server.sqlite3"
        app = create_app(ServerSettings(
            card_db=_build_database(self.root),
            database=self.database,
            game_root=self.root / "games",
            bulk_dir=self.root / "bulk",
            card_snapshot_dir=self.root / "snapshots",
            image_cache=self.root / "images",
            static_dir=self.root / "browser",
        ))
        self.client = self.enterContext(TestClient(app))
        self.store = app.state.runtime.store

    def guest(self, name):
        response = self.client.post("/api/v1/guests", json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        payload = response.json()
        self.client.cookies.clear()
        return payload["guest"]["guest_id"], {"Authorization": f"Bearer {payload['access_token']}"}

    def save(self, auth, body):
        response = self.client.post(self.drafts, headers=auth, json=body)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("no-store", response.headers["Cache-Control"])
        return response.json()["deck"]

    def public_url(self, deck_id):
        return f"{self.discovery}/{deck_id}"

    def owner_url(self, deck_id):
        return f"/api/v1/me/decks/{deck_id}"

    def row(self, deck_id):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(
                "SELECT definition_json, preflight_json, created_at FROM decks WHERE deck_id = ?",
                (deck_id,),
            ).fetchone()

    def test_public_projection_and_copies_are_bounded_and_independent(self):
        owner, owner_auth = self.guest("Public deck owner")
        viewer, viewer_auth = self.guest("Copy recipient")
        entries = [
            {"name": "Éowyn, Shieldmaiden", "quantity": 1, "board": "commander", "tags": ["owner-note"]},
            {"name": "Mountain", "quantity": 99, "board": "mainboard", "tags": ["private-role"],
             "printing": {"set_code": "m21", "collector_number": "269", "language": "ja", "finish": "foil",
                          "provider_id": "private-printing-provider", "faces": ["private-face-note"]}},
            {"name": "Plains", "quantity": 2, "board": "maybeboard"},
        ]
        body = {"name": "Café command", "entries": entries,
                "origin": {"source_url": "https://moxfield.com/decks/PrivateSource001", "format": "commander"}}
        draft = self.save(owner_auth, {**body, "public": True})
        before = self.row(draft["id"])
        path = self.public_url(draft["id"])
        summary = {"id": draft["id"], "name": body["name"], "commanders": ["Éowyn, Shieldmaiden"], "format": "commander"}
        for query in (" CAFÉ ", "ÉOWYN", "shieldmaiden"):
            response = self.client.get(self.discovery, params={"query": query})
            self.assertEqual({"decks": [{**summary, "creator": "Public deck owner", "bracket": None}],
                              "has_more": False}, response.json())
            self.assertEqual("no-store", response.headers["Cache-Control"])
        for query in ("%", "private-printing-provider", "private-role", "PrivateSource001"):
            self.assertEqual([], self.client.get(self.discovery, params={"query": query}).json()["decks"])
        for params in ({"query": "a" * 201}, {"page": 0}, {"page": 10_001}):
            self.assertEqual(422, self.client.get(self.discovery, params=params).status_code)

        detail = self.client.get(path)
        self.assertEqual(200, detail.status_code, detail.text)
        self.assertEqual("no-store", detail.headers["Cache-Control"])
        expected_entries = [
            {"name": entries[0]["name"], "quantity": 1, "board": "commander"},
            {"name": "Mountain", "quantity": 99, "board": "mainboard", "printing": {
                "set_code": "m21", "collector_number": "269", "language": "ja", "finish": "foil",
            }},
            entries[2],
        ]
        self.assertEqual({
            "deck": {**summary, "entries": expected_entries, "saved_at": before[2]},
            "is_owner": False,
            "can_follow": False,
            "following": False,
            "follower_count": 0, "like_count": 0, "liked": False,
        }, detail.json())
        self.assertEqual(404, self.client.get(self.owner_url(draft["id"]), headers=viewer_auth).status_code)
        self.assertEqual(403, self.client.post(f"{path}/copy").status_code)

        existing = self.save(viewer_auth, {
            "name": body["name"], "entries": expected_entries, "public": False,
        })
        copied_ids = set()
        for _ in range(2):
            result = self.client.post(f"{path}/copy", headers=viewer_auth)
            self.assertEqual(201, result.status_code, result.text)
            self.assertEqual("no-store", result.headers["Cache-Control"])
            copied = result.json()["deck"]
            self.assertEqual({"revision": 1, "previous_id": None}, copied["draft"])
            self.assertFalse(copied["public"])
            self.assertNotIn(copied["id"], {draft["id"], existing["id"], *copied_ids})
            copied_ids.add(copied["id"])
            self.assertEqual(404, self.client.get(self.public_url(copied["id"])).status_code)
            self.assertEqual(404, self.client.get(self.owner_url(copied["id"]), headers=owner_auth).status_code)

        owned_ids = {row["id"] for row in self.store.saved_decks(viewer)}
        self.assertEqual({existing["id"], *copied_ids}, owned_ids)
        first, second = sorted(copied_ids)
        copied_deck = self.client.get(self.owner_url(first), headers=viewer_auth).json()["deck"]
        self.assertEqual("browser-editor", copied_deck["source"])
        self.assertEqual([[]] * len(entries), [entry["tags"] for entry in copied_deck["entries"]])
        self.assertEqual(expected_entries[1]["printing"], copied_deck["entries"][1]["printing"])
        self.assertNotIn("PrivateSource001", json.dumps(copied_deck))
        self.assertNotIn(owner, json.dumps(copied_deck))
        self.assertEqual(200, self.client.delete(self.owner_url(first), headers=viewer_auth).status_code)
        self.assertEqual({existing["id"], second}, {row["id"] for row in self.store.saved_decks(viewer)})
        edited = self.save(viewer_auth, {
            "name": "Editable independent copy", "entries": expected_entries, "previous_id": second,
        })
        self.assertFalse(edited["public"])
        self.assertEqual({"revision": 2, "previous_id": second}, edited["draft"])
        self.assertEqual(before, self.row(draft["id"]))

    def test_curated_notes_and_portable_exports_stay_on_the_exact_public_revision(self):
        _, owner = self.guest("Curated deck author")
        _, viewer = self.guest("Curated deck viewer")
        entries = [{
            "name": "Setup Test Card", "quantity": 1, "board": "commander", "tags": ["private tag"],
            "printing": {"set_code": "tst", "language": "en", "provider_id": "private-printing-reference"},
        }]
        body = {"name": "Café challenge", "entries": entries,
                "origin": {"source_url": "https://moxfield.com/decks/HiddenOrigin002"}}
        listing = {"kind": "challenge", "note": "Build with cards you already own."}
        private_listing = {"kind": "curated", "note": "Private working note."}
        draft = self.save(owner, {**body, "public": False, "publication": private_listing})
        self.assertEqual(private_listing, draft["publication"])
        path = self.public_url(draft["id"])
        self.assertEqual(404, self.client.get(path + "/export", headers=owner).status_code)
        self.assertEqual({"decks": [], "has_more": False}, self.client.get(self.discovery).json())
        self.assertEqual(404, self.client.post(self.drafts, headers=viewer, json={
            **body, "previous_id": draft["id"], "publication": listing,
        }).status_code)

        state = self.row(draft["id"])
        art_path = self.owner_url(draft["id"]) + "/artwork"
        artwork = self.client.get(art_path, headers=owner).json()
        oracle = artwork["cards"][0]["oracle"]
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgCP0PAAGtAVWRWINUAAAAAElFTkSuQmCC"
        revision = {"deck_revision": artwork["deck_revision"]}
        imported = self.client.post(art_path + "/candidates/import", headers=owner, json={
            **revision, "oracle": oracle, "face": 0, "png": png,
        })
        self.assertEqual(201, imported.status_code, imported.text)
        candidate = imported.json()["candidate"]
        approved = self.client.put(art_path + f"/candidates/{candidate}/review", headers=owner, json={
            **revision, "approved": True,
        })
        self.assertEqual(200, approved.status_code, approved.text)
        created = self.client.post(art_path + "/revisions", headers=owner, json={
            **revision, "name": "Approved private artwork", "candidates": [candidate],
        })
        self.assertEqual(201, created.status_code, created.text)
        chosen = created.json()["revision"]
        self.assertEqual(200, self.client.put(art_path + "/selection", headers=owner, json={
            **revision, "revision": chosen,
        }).status_code)

        revised_note = self.save(owner, {**body, "previous_id": draft["id"],
                                         "publication": {**listing, "note": " " + listing["note"] + " "}})
        self.assertEqual((draft["id"], False, listing), (revised_note["id"], revised_note["public"], revised_note["publication"]))
        published = self.save(owner, {**body, "previous_id": draft["id"], "public": True})
        self.assertEqual(draft["id"], published["id"])
        self.assertEqual(listing, published["publication"])
        unchanged = self.row(draft["id"])
        self.assertEqual((state[0], state[2]), (unchanged[0], unchanged[2]))
        owned_art = self.client.get(art_path, headers=owner).json()
        self.assertEqual((revision["deck_revision"], chosen), (owned_art["deck_revision"], owned_art["selected_revision"]))
        summary = {
            "id": draft["id"], "name": body["name"], "commanders": ["Setup Test Card"],
            "publication_kind": "challenge", "creator": "Curated deck author", "bracket": None,
            "commander_art": [{"name": "Setup Test Card", "cid": "12345678"}],
        }
        self.assertEqual({"decks": [summary], "has_more": False}, self.client.get(self.discovery).json())

        export = self.client.get(path + "/export", headers=viewer)
        self.assertEqual(200, export.status_code, export.text)
        self.assertEqual("no-store", export.headers["Cache-Control"])
        self.assertIn("attachment", export.headers["Content-Disposition"])
        envelope = export.json()
        safe_entry = {**entries[0], "tags": [], "printing": {"set_code": "tst", "language": "en"}}
        self.assertEqual({
            "format": "quorune-deck", "version": 1,
            "revision": {"id": draft["id"], "saved_at": state[2]},
            "deck": {"name": body["name"], "commanders": ["Setup Test Card"], "entries": [safe_entry]},
        }, envelope)
        self.assertEqual(0, self.client.get(path, headers=owner).json()["viewer_count"])
        with patch("server.deck_workspace.PORTABLE_DECK_MAX_BYTES", len(export.content) - 1):
            capped = self.client.get(path + "/export")
        self.assertEqual(413, capped.status_code)
        self.assertNotIn("Content-Disposition", capped.headers)
        checked = self.client.post("/api/v1/me/deck-editor/import", headers=viewer, json={
            "name": envelope["deck"]["name"], "entries": envelope["deck"]["entries"],
        })
        self.assertEqual(200, checked.status_code, checked.text)
        self.assertEqual([safe_entry], checked.json()["deck"]["entries"])
        public = self.client.get(path, headers=viewer).json()["deck"]
        self.assertEqual((listing, state[2]), (public["publication"], public["saved_at"]))
        copy = self.client.post(path + "/copy", headers=viewer).json()["deck"]
        self.assertFalse(copy["public"])
        self.assertNotIn("publication", copy)
        self.assertEqual(200, self.client.put(path + "/follow", headers=viewer).status_code)

        successor = self.save(owner, {**body, "name": "Updated challenge", "previous_id": draft["id"]})
        newest = self.row(successor["id"])[2]
        self.assertEqual(
            {"decks": [{**summary, "id": successor["id"], "name": successor["name"], "like_count": 1}], "has_more": False},
            self.client.get(self.discovery).json(),
        )
        self.assertEqual(404, self.client.get(path + "/export", headers=viewer).status_code)
        followed = self.client.get(path, headers=viewer).json()["deck"]
        self.assertEqual((successor["id"], listing, newest), (followed["id"], followed["publication"], followed["saved_at"]))
        latest_path = self.public_url(successor["id"])
        self.assertEqual({"id": successor["id"], "saved_at": newest}, self.client.get(latest_path + "/export").json()["revision"])
        cleared = self.save(owner, {**body, "name": successor["name"], "previous_id": successor["id"],
                                    "publication": {"kind": None}})
        self.assertEqual(successor["id"], cleared["id"])
        self.assertNotIn("publication", self.client.get(latest_path).json()["deck"])
        self.assertEqual(newest, self.row(successor["id"])[2])
        self.save(owner, {**body, "name": successor["name"], "previous_id": successor["id"], "public": False})
        self.assertEqual(404, self.client.get(latest_path + "/export").status_code)
        self.assertEqual({"decks": [], "has_more": False}, self.client.get(self.discovery).json())
        self.assertEqual({"deck": None, "following": True}, self.client.get(path, headers=viewer).json())

    def test_visibility_updates_preserve_history_links_and_submitted_decks(self):
        owner, auth = self.guest("Publishing owner")
        _, viewer_auth = self.guest("Publishing viewer")
        entries = [{"name": "Setup Test Card", "quantity": 1, "board": "commander", "tags": ["owner-only"]}]
        body = {"name": "Legacy editing draft", "entries": entries}
        default_listed = self.save(viewer_auth, {**body, "name": "Default listed draft"})
        self.assertTrue(default_listed["public"])
        self.assertEqual(200, self.client.get(self.public_url(default_listed["id"])).status_code)

        draft = self.save(auth, {**body, "public": False})
        deck_id = draft["id"]
        path = self.public_url(deck_id)
        self.assertFalse(draft["public"])
        self.assertEqual(404, self.client.get(path).status_code)
        self.assertEqual(draft, self.save(auth, {**body, "previous_id": deck_id}))
        self.assertEqual(404, self.client.get(path).status_code)
        self.assertEqual(422, self.client.post(self.drafts, headers=auth, json={
            **body, "public": "false",
        }).status_code)

        published = self.save(auth, {**body, "previous_id": deck_id, "public": True})
        self.assertEqual({**draft, "public": True}, published)
        self.assertEqual(200, self.client.get(path).status_code)
        original = self.row(deck_id)
        room = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()["room"]["room_id"]
        definition = self.store.saved_deck(owner, deck_id)
        submitted = self.store.save_deck(owner, room, definition, fingerprint=deck_list_fingerprint(definition),
                                        preflight={})["deck_id"]
        frozen = self.row(submitted)
        library = self.client.get("/api/v1/me/decks", headers=auth)
        self.assertEqual(200, library.status_code, library.text)
        self.assertEqual([published], library.json()["decks"])
        self.assertEqual(404, self.client.get(self.public_url(submitted)).status_code)

        share_url = self.client.post(f"/api/v1/me/deck-editor/share/{deck_id}", headers=auth).json()["path"]
        self.assertEqual(404, self.client.post(self.drafts, headers=viewer_auth, json={
            **body, "previous_id": deck_id, "public": False,
        }).status_code)
        skipped = self.save(auth, {**body, "previous_id": deck_id, "public": False})
        self.assertEqual(draft, skipped)
        hidden = self.client.get(path)
        self.assertEqual(404, hidden.status_code)
        self.assertEqual("no-store", hidden.headers["Cache-Control"])
        self.assertEqual(404, self.client.post(f"{path}/copy", headers=viewer_auth).status_code)
        download = self.client.get(share_url, params={"download": True})
        self.assertEqual(200, download.status_code, download.text)
        self.assertEqual(entries, download.json()["deck"]["entries"])
        self.assertEqual(200, self.client.get(self.owner_url(deck_id), headers=auth).status_code)
        self.assertEqual(original, self.row(deck_id))
        self.assertEqual(frozen, self.row(submitted))

        self.assertEqual(published, self.save(auth, {**body, "previous_id": deck_id, "public": True}))
        updated = self.save(auth, {**body, "name": "Updated listed draft", "previous_id": deck_id})
        self.assertTrue(updated["public"])
        self.assertEqual({"revision": 2, "previous_id": deck_id}, updated["draft"])
        self.assertEqual(404, self.client.get(path).status_code)
        self.assertEqual(404, self.client.get(share_url).status_code)
        self.assertEqual(404, self.client.post(f"{path}/copy", headers=viewer_auth).status_code)
        self.assertEqual(original, self.row(deck_id))
        self.assertEqual(200, self.client.get(self.public_url(updated["id"])).status_code)
        self.assertEqual(200, self.client.delete(self.owner_url(updated["id"]), headers=auth).status_code)
        self.assertEqual(404, self.client.get(self.public_url(updated["id"])).status_code)
        self.assertEqual(404, self.client.post(f"{self.public_url(updated['id'])}/copy", headers=viewer_auth).status_code)
        self.assertEqual(frozen, self.row(submitted))
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual((submitted,), connection.execute(
                "SELECT deck_id FROM room_seats WHERE guest_id = ? AND room_id = ?", (owner, room),
            ).fetchone())

    def test_copy_rechecks_publication_under_the_write_transaction(self):
        owner, auth = self.guest("Unpublishing owner")
        viewer, _ = self.guest("Concurrent recipient")
        draft = self.save(auth, {"name": "Race deck", "entries": [], "public": True})
        deck_id = draft["id"]
        definition = self.store.saved_deck(owner, deck_id)
        copy_started = Event()

        def copy():
            copy_started.set()
            return self.store.copy_public_deck(viewer, deck_id)

        from server.deck_discovery import public_deck_row

        def verify_transaction(connection, candidate_id):
            self.assertTrue(connection.in_transaction)
            return public_deck_row(connection, candidate_id)

        with ThreadPoolExecutor(max_workers=1) as executor, patch(
            "server.deck_library_store.public_deck_row", side_effect=verify_transaction,
        ) as checked:
            with self.store._connection(write=True) as connection:
                self.store._save_library_deck(
                    connection, owner, definition, fingerprint=deck_list_fingerprint(definition),
                    previous_id=deck_id, public=False,
                )
                copying = executor.submit(copy)
                self.assertTrue(copy_started.wait(2))
            with self.assertRaises(StoreNotFound):
                copying.result(timeout=4)
            checked.assert_called_once()
        self.assertEqual([], self.store.saved_decks(viewer))

    def test_likes_migration_seeds_existing_follows_once(self):
        _, owner = self.guest("Author")
        viewer_id, viewer = self.guest("Reader")
        deck = self.save(owner, {"name": "Existing deck", "entries": [], "public": True})
        path = self.public_url(deck["id"])
        self.assertEqual(200, self.client.put(path + "/follow", headers=viewer).status_code)
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("DROP TRIGGER like_new_deck_follow")
            db.execute("DROP TABLE public_deck_likes")
            db.execute("DELETE FROM server_schema_migrations WHERE version=16")
            db.commit()
        migrated = ServerStore(self.database)
        self.assertEqual([deck["id"]], [row["id"] for row in migrated.followed_decks(viewer_id, liked=True)])
        migrated.set_public_deck_like(viewer_id, deck["id"], liked=False)
        self.assertEqual([], ServerStore(self.database).followed_decks(viewer_id, liked=True))

    def test_likes_survive_revisions_and_stay_independent_of_follows(self):
        owner_id, owner = self.guest("Publisher")
        player_id, player = self.guest("Player")
        deck = self.save(owner, {"name": "First", "public": True, "entries": []})
        other = self.save(owner, {"name": "Newest", "public": True, "entries": []})
        path = self.public_url(deck["id"])
        likes = "/api/v1/me/deck-likes"
        self.assertEqual(403, self.client.put(path + "/like", headers=owner).status_code)
        self.assertEqual(403, self.client.put(path + "/like").status_code)
        self.assertEqual(200, self.client.put(path + "/follow", headers=player).status_code)
        self.assertTrue(self.client.get(path, headers=player).json()["liked"])
        self.assertEqual(200, self.client.delete(path + "/like", headers=player).status_code)
        self.client.put(path + "/follow", headers=player)
        self.assertEqual([], self.client.get(likes, headers=player).json()["decks"])
        self.assertTrue(self.client.get(path, headers=player).json()["following"])
        self.client.delete(path + "/follow", headers=player)
        for _ in range(2):
            self.assertEqual({"liked": True}, self.client.put(path + "/like", headers=player).json())
        self.assertEqual([], self.store.followed_decks(player_id))
        self.assertEqual(other["id"], self.client.get(self.discovery).json()["decks"][0]["id"])
        ranked = self.client.get(self.discovery + "?most_liked=true").json()["decks"]
        self.assertEqual([(deck["id"], 1), (other["id"], 0)], [(r["id"], r["like_count"]) for r in ranked])
        self.assertNotIn(player_id, json.dumps(ranked))
        self.assertNotIn("viewer_count", ranked[0])
        revised = self.save(owner, {"name": "Revised", "previous_id": deck["id"], "entries": []})
        head = self.client.get(likes, headers=player).json()["decks"][0]
        self.assertEqual((deck["id"], revised["id"]), (head["id"], head["deck"]["id"]))
        self.assertEqual(1, revised["like_count"])
        self.assertEqual(1, self.store.saved_decks(owner_id)[0]["like_count"])
        current = self.store.followed_deck_for_play(player_id, deck["id"], liked=True)
        self.assertEqual(revised["id"], current.revision_id)
        self.assertTrue(current.liked)
        with self.assertRaises(StoreNotFound):
            self.store.followed_deck_for_play(player_id, deck["id"])
        summary = self.store.saved_deck_workspace(owner_id, revised["id"])[0]
        self.assertEqual((1, 0, 1), (summary["like_count"], summary["follower_count"], summary["viewer_count"]))
        private = self.save(owner, {"name": "Hidden", "entries": [], "public": False, "previous_id": revised["id"]})
        self.assertEqual([{"id": deck["id"], "deck": None}], self.client.get(likes, headers=player).json()["decks"])
        with self.assertRaises(StoreNotFound):
            self.store.followed_deck_for_play(player_id, deck["id"], liked=True)
        self.assertEqual(404, self.client.put(self.public_url(private["id"]) + "/like", headers=player).status_code)
        self.assertEqual({"liked": False}, self.client.delete(path + "/like", headers=player).json())

    def test_follow_and_view_counts_belong_to_public_lineage(self):
        _, owner = self.guest("Deck author")
        viewer_id, viewer = self.guest("Deck follower")
        _, reader = self.guest("Other reader")
        draft = self.save(owner, {"name": "First public version", "entries": [], "public": True})
        original = self.public_url(draft["id"])
        library = "/api/v1/me/deck-follows"
        follow = original + "/follow"

        self.assertEqual(403, self.client.put(follow, headers=owner).status_code)
        self.assertEqual(403, self.client.post(original + "/copy", headers=owner).status_code)
        self.assertEqual(403, self.client.put(follow).status_code)
        self.assertEqual(200, self.client.get(self.discovery, headers=reader).status_code)
        for _ in range(2):
            self.assertEqual(200, self.client.get(original).status_code)
        self.assertEqual(200, self.client.get(original, headers={"Authorization": "Bearer expired"}).status_code)
        own_detail = self.client.get(original, headers=owner).json()
        self.assertTrue(own_detail["is_owner"])
        self.assertFalse(own_detail["can_follow"])
        self.assertEqual(0, own_detail["viewer_count"])

        for _ in range(2):
            self.assertEqual({"following": True}, self.client.put(follow, headers=viewer).json())
        self.assertEqual(0, self.client.get(original, headers=owner).json()["viewer_count"])
        for auth in (viewer, viewer, reader):
            detail = self.client.get(original, headers=auth).json()
            self.assertEqual(1, detail["follower_count"])
            self.assertNotIn("viewer_count", detail)
            self.assertNotIn(viewer_id, json.dumps(detail))
        self.assertEqual(2, self.client.get(original, headers=owner).json()["viewer_count"])
        self.assertEqual([], self.store.saved_decks(viewer_id))
        self.assertEqual(404, self.client.get(self.owner_url(draft["id"]), headers=viewer).status_code)

        revised = self.save(owner, {"name": "Second public version", "entries": [], "previous_id": draft["id"]})
        current = self.public_url(revised["id"])
        latest = {"id": revised["id"], "name": revised["name"], "commanders": []}
        followed_summary = {**latest, "creator": "Deck author", "bracket": None}
        self.assertEqual({"decks": [{"id": draft["id"], "deck": followed_summary}]},
                         self.client.get(library, headers=viewer).json())
        self.assertEqual(404, self.client.get(original, headers=reader).status_code)
        followed_detail = self.client.get(original, headers=viewer).json()
        self.assertEqual({**latest, "entries": [], "saved_at": self.row(revised["id"])[2]}, followed_detail["deck"])
        self.assertTrue(followed_detail["following"])
        self.assertEqual(2, self.client.get(current, headers=owner).json()["viewer_count"])

        private = self.save(owner, {"name": "Private title", "entries": [
            {"name": "Private card", "quantity": 1, "board": "mainboard"},
        ], "previous_id": revised["id"], "public": False})
        hidden = self.public_url(private["id"])
        for path in (original, current, hidden):
            unavailable = self.client.get(path, headers=viewer)
            self.assertEqual({"deck": None, "following": True}, unavailable.json())
            self.assertEqual("no-store", unavailable.headers["Cache-Control"])
            self.assertEqual(404, self.client.get(path, headers=reader).status_code)
        self.assertEqual({"decks": [{"id": draft["id"], "deck": None}]}, self.client.get(library, headers=viewer).json())
        self.assertEqual(404, self.client.put(hidden + "/follow", headers=reader).status_code)
        for path in (hidden, original):
            self.assertEqual({"following": False}, self.client.delete(path + "/follow", headers=viewer).json())
        self.assertEqual({"decks": []}, self.client.get(library, headers=viewer).json())
        self.assertEqual(404, self.client.get(hidden, headers=viewer).status_code)

        republished = self.save(owner, {"name": "Third public version", "entries": [], "previous_id": private["id"],
                                        "public": True})
        activity = self.client.get(self.public_url(republished["id"]), headers=owner).json()
        self.assertEqual(0, activity["follower_count"])
        self.assertEqual(2, activity["viewer_count"])

    def test_followed_history_reads_and_copies_only_published_revisions(self):
        _, owner = self.guest("History owner")
        _, follower = self.guest("History follower")
        _, outsider = self.guest("History outsider")
        entries = [{"name": "Setup Test Card", "quantity": 1, "board": "commander", "tags": ["owner tag"]}]
        first = self.save(owner, {"name": "Published first", "entries": entries, "public": True})
        self.assertEqual(200, self.client.put(self.public_url(first["id"]) + "/follow", headers=follower).status_code)
        historical_path = f"/api/v1/me/deck-follows/{first['id']}/revisions/"
        private = self.save(owner, {"name": "Owner-only second", "entries": entries,
                                    "previous_id": first["id"], "public": False})
        self.assertEqual(404, self.client.get(historical_path + first["id"], headers=follower).status_code)

        third = self.save(owner, {"name": "Published third", "entries": entries,
                                  "previous_id": private["id"], "public": True})
        path = self.public_url(third["id"]) + "?workspace=true"
        selected = self.client.get(path, headers=follower).json()
        self.assertEqual(first["id"], selected["followed_id"])
        self.assertEqual([3, 1], [row["revision"] for row in selected["revisions"]])
        self.assertIn("Setup Test Card", selected["card_details"])
        self.assertNotIn("revisions", self.client.get(path, headers=outsider).json())
        self.assertEqual(404, self.client.get(historical_path + private["id"], headers=follower).status_code)
        self.assertEqual(404, self.client.get(historical_path + first["id"], headers=outsider).status_code)

        previous = self.client.get(historical_path + first["id"], headers=follower)
        self.assertEqual(200, previous.status_code, previous.text)
        self.assertEqual("Published first", previous.json()["deck"]["name"])
        self.assertNotIn("tags", previous.json()["deck"]["entries"][0])
        copy_path = historical_path + first["id"] + "/copy"
        self.assertEqual(404, self.client.post(copy_path, headers=outsider).status_code)
        copied = self.client.post(copy_path, headers=follower)
        self.assertEqual(201, copied.status_code, copied.text)
        copy = copied.json()["deck"]
        self.assertEqual("Published first", copy["name"])
        self.assertFalse(copy["public"])
        self.assertNotEqual(first["id"], copy["id"])

        self.assertEqual(200, self.client.delete(self.public_url(third["id"]) + "/follow", headers=follower).status_code)
        self.assertEqual(404, self.client.get(historical_path + first["id"], headers=follower).status_code)
        self.assertEqual(404, self.client.post(copy_path, headers=follower).status_code)

    def test_followed_room_submission_rechecks_authority_and_stays_read_only(self):
        owner, auth = self.guest("Publication for play")
        viewer, viewer_auth = self.guest("Follower for play")
        owner_room, _ = self.store.create_room(owner, seed=7, player_count=2)
        submitted_deck = DeckDefinition("Earlier table submission", [], [])
        submitted = self.store.save_deck(
            owner, owner_room["room_id"], submitted_deck,
            fingerprint=deck_list_fingerprint(submitted_deck), preflight={},
        )["deck_id"]
        draft = self.save(auth, {"name": "New public lineage", "entries": [], "public": True, "previous_id": submitted})
        self.assertEqual({"revision": 1, "previous_id": submitted}, draft["draft"])
        self.assertEqual([draft["id"]], [row["id"] for row in self.store.saved_decks(owner)])
        self.assertEqual(submitted_deck.name, self.store.saved_deck(owner, submitted).name)
        response = self.client.put(self.public_url(draft["id"]) + "/follow", headers=viewer_auth)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual([draft["id"]], [row["id"] for row in self.store.followed_decks(viewer)])
        self.assertEqual(404, self.client.get(self.public_url(submitted), headers=viewer_auth).status_code)
        room, _ = self.store.create_room(viewer, seed=8, player_count=2)
        source = self.store.followed_deck_for_play(viewer, draft["id"])
        advanced = self.save(auth, {"name": "Latest revision for play", "entries": [], "previous_id": draft["id"]})

        def submit(followed):
            return self.store.save_deck(
                viewer, room["room_id"], followed.deck, fingerprint=deck_list_fingerprint(followed.deck),
                preflight={}, followed_source=followed,
            )

        with self.assertRaises(StoreConflict):
            submit(source)
        latest = self.store.followed_deck_for_play(viewer, draft["id"])
        self.assertEqual(advanced["id"], latest.revision_id)
        self.save(auth, {"name": advanced["name"], "entries": [], "previous_id": advanced["id"], "public": False})
        with self.assertRaises(StoreNotFound):
            submit(latest)
        self.save(auth, {"name": advanced["name"], "entries": [], "previous_id": advanced["id"], "public": True})
        saved = submit(latest)
        self.assertEqual("Latest revision for play", saved["name"])
        self.assertEqual([], self.store.saved_decks(viewer))
        self.assertEqual(404, self.client.get(self.owner_url(saved["deck_id"]), headers=viewer_auth).status_code)
        seat, *_ = self.store.room(room["room_id"], viewer)["seats"]
        # An empty followed list stays attached but cannot start a match.
        self.assertFalse(seat["ready"])
        self.assertTrue(seat["deck"]["followed"])
        self.client.delete(self.public_url(advanced["id"]) + "/follow", headers=viewer_auth)
        with self.assertRaises(StoreNotFound):
            submit(latest)
        self.assertEqual(saved["deck_id"], self.store.room(room["room_id"], viewer)["seats"][0]["deck"]["deck_id"])

    def test_saved_list_excludes_superseded_imports_only_for_their_owner(self):
        owner, auth = self.guest("Editing pilot")
        other, _ = self.guest("Other pilot")
        deck = DeckDefinition("Same import", [], [])

        def submit(player, room):
            return self.store.save_deck(
                player, room["room_id"], deck, fingerprint=deck_list_fingerprint(deck), preflight={},
            )["deck_id"]

        room, _ = self.store.create_room(owner, seed=7, player_count=2)
        other_room, _ = self.store.create_room(other, seed=8, player_count=2)
        submit(owner, room)
        latest = submit(owner, room)
        independent = submit(other, other_room)
        self.assertEqual([latest], [row["id"] for row in self.store.saved_decks(owner)])
        draft = self.save(auth, {"name": "Edited import", "entries": [], "previous_id": latest})
        self.assertEqual([draft["id"]], [row["id"] for row in self.store.saved_decks(owner)])
        self.assertEqual([independent], [row["id"] for row in self.store.saved_decks(other)])

    def test_discovery_paginates_large_result_sets(self):
        owner, _ = self.guest("Deck publisher")
        for number in range(25):
            deck = DeckDefinition(f"Page deck {number:02}", [], [])
            self.store.save_library_deck(owner, deck, fingerprint=deck_list_fingerprint(deck),
                                         previous_id=None, public=True)
        self.assertEqual(25, len(self.store.saved_decks(owner)))
        first = self.client.get(self.discovery, params={"query": "page deck"}).json()
        second = self.client.get(self.discovery, params={"query": "page deck", "page": 2}).json()
        self.assertTrue(first["has_more"])
        self.assertFalse(second["has_more"])
        self.assertEqual(24, len(first["decks"]))
        self.assertEqual(["Page deck 00"], [row["name"] for row in second["decks"]])
        self.assertEqual(25, len({row["id"] for row in first["decks"] + second["decks"]}))

    def test_earlier_database_rows_migrate_private(self):
        legacy = self.root / "previous.sqlite3"
        with closing(sqlite3.connect(legacy)) as connection:
            connection.executescript(SQLITE_SCHEMA)
            connection.execute(
                "INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at) "
                "VALUES ('owner', 'hash', 'Legacy owner', 'now', 'later')",
            )
            connection.execute(
                "INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint, definition_json, "
                "preflight_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("legacy", "owner", "Earlier revision", "fingerprint",
                 json.dumps({"name": "Earlier revision", "commanders": [], "entries": [], "source": "legacy-source"}),
                 json.dumps({"library_draft": {"revision": 1, "previous_id": None}}), "now"),
            )
            connection.commit()
        upgraded = ServerStore(legacy)
        self.assertFalse(upgraded.saved_decks("owner")[0]["public"])
        self.assertEqual("legacy-source", upgraded.saved_deck("owner", "legacy").source)
        self.assertEqual({"decks": [], "has_more": False}, upgraded.public_decks("", 1))
        self.assertFalse(ServerStore(legacy).saved_decks("owner")[0]["public"])


class SystemRefreshAuthorizationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.card_db = _build_database(self.root)

    def settings(self, token: str | None = None) -> ServerSettings:
        return ServerSettings(
            card_db=self.card_db,
            database=self.root / "server.sqlite3",
            game_root=self.root / "games",
            bulk_dir=self.root / "bulk",
            card_snapshot_dir=self.root / "snapshots",
            image_cache=self.root / "images",
            static_dir=self.root / "browser",
            system_refresh_token=token,
        )

    def test_manual_refresh_is_disabled_without_operator_configuration(self):
        app = create_app(self.settings())
        with TestClient(app, client=("127.0.0.1", 12345)) as client:
            app.state.data.enabled = True
            with patch.object(app.state.data, "request_refresh") as refresh:
                response = client.post(
                    "/api/v1/system/refresh",
                    headers={"Authorization": f"Bearer {secrets.token_urlsafe(32)}"},
                )
                self.assertEqual(403, response.status_code)
                refresh.assert_not_called()

    def test_manual_refresh_requires_the_operator_credential(self):
        token = secrets.token_urlsafe(32)
        settings = self.settings(token)
        app = create_app(settings)
        with TestClient(app, client=("127.0.0.1", 12345)) as client:
            guest = client.post("/api/v1/guests", json={"display_name": "Guest"})
            self.assertEqual(201, guest.status_code)
            guest_token = guest.json()["access_token"]
            with patch.object(app.state.data, "request_refresh") as refresh:
                valid_headers = {"Authorization": f"Bearer {token}"}
                self.assertEqual(409, client.post("/api/v1/system/refresh", headers=valid_headers).status_code)
                app.state.data.enabled = True
                for headers in (
                    {},
                    {"Authorization": f"Bearer {guest_token}"},
                    {"Authorization": f"Basic {token}"},
                    [("Authorization", f"Bearer {token}"), ("Authorization", f"Bearer {token}")],
                ):
                    with self.subTest(header_kind=type(headers).__name__):
                        self.assertEqual(403, client.post("/api/v1/system/refresh", headers=headers).status_code)
                refresh.assert_not_called()

                response = client.post("/api/v1/system/refresh", headers=valid_headers)
                self.assertEqual(202, response.status_code)
                self.assertTrue(response.json()["accepted"])
                self.assertNotIn(token, response.text)
                self.assertNotIn(token, client.get("/api/v1/system").text)
                self.assertNotIn(token, repr(settings))
                refresh.assert_called_once_with()

    def test_operator_credential_environment_is_optional_and_validated(self):
        with patch.dict(os.environ, {"MTG_SYSTEM_REFRESH_TOKEN": ""}, clear=True):
            self.assertIsNone(ServerSettings.from_environment().system_refresh_token)
        token = secrets.token_urlsafe(32)
        with patch.dict(os.environ, {"MTG_SYSTEM_REFRESH_TOKEN": token}, clear=True):
            self.assertEqual(token, ServerSettings.from_environment().system_refresh_token)
        with patch.dict(os.environ, {"MTG_SYSTEM_REFRESH_TOKEN": "malformed!"}, clear=True):
            with self.assertRaisesRegex(ValueError, "MTG_SYSTEM_REFRESH_TOKEN"):
                ServerSettings.from_environment()


class DeckReviewProjectionTests(unittest.TestCase):
    def test_workspace_rules_rows_keep_each_checked_printing_and_leave_room_output_compact(self):
        from quorune.deck import DeckEntry
        from server.deck_readiness import compact_deck_preflight

        names = [f"Fixture card {index:02}" for index in range(41)]
        cards = [
            {"name": name, "status": "partial", "unresolved": ["triggered_ability"]}
            for name in names
        ]
        cards[1]["unresolved"] = ["cast_cost"]
        entries = [
            DeckEntry(names[0], 1, "maybeboard"),
            DeckEntry(names[0], 1, "commander"),
            DeckEntry(names[1], 1, printing=CardPrinting(set_code="one", collector_number="1")),
            DeckEntry(names[1], 1, printing=CardPrinting(set_code="two", collector_number="7")),
            *(DeckEntry(name, 1) for name in names[2:]),
            DeckEntry(names[2], 1, "sideboard"),
            DeckEntry("Supported card", 1),
        ]
        report = {"cards": cards}
        room = compact_deck_preflight(report)
        workspace = compact_deck_preflight(report, workspace_entries=entries)
        rows = workspace.pop("affected_rows")
        self.assertEqual(room, workspace)
        self.assertEqual(40, len(room["affected_cards"]))
        self.assertEqual(41, room["affected_card_count"])
        self.assertEqual(list(range(1, 43)), [row["index"] for row in rows])
        self.assertEqual({"index": 1, "reasons": ["Triggered ability needs additional rules support"]}, rows[0])
        self.assertEqual([
            {"index": index, "reasons": ["Casting cost needs additional rules support"]}
            for index in (2, 3)
        ], rows[1:3])

    def test_workspace_source_mismatches_keep_the_data_review_owner(self):
        from quorune.deck import DeckEntry
        from server.deck_readiness import compact_deck_preflight

        report = {
            "cards": [{"name": "Fixture card", "status": "partial", "source_hash_match": False}],
            "data_integrity_blockers": [{"card": "Fixture card"}],
        }
        preflight = compact_deck_preflight(report, workspace_entries=[DeckEntry("Fixture card", 1)])
        self.assertTrue(preflight["data_integrity_issue"])
        self.assertEqual([], preflight["affected_rows"])
        self.assertEqual(report["data_integrity_blockers"], preflight["data_integrity_blockers"])


class CardImageDatabaseTests(unittest.TestCase):
    def test_workspace_catalog_summary_exposes_pinned_mana_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            card_db = _build_database(root / "catalog", produced_mana=["R", "C", "R"])
            app = create_app(ServerSettings(
                card_db=card_db, database=root / "server.sqlite3", game_root=root / "games",
                card_snapshot_dir=root / "snapshots", static_dir=root / "static",
            ))
            with TestClient(app) as client:
                created = client.post("/api/v1/guests", json={"display_name": "Deck catalog reviewer"})
                self.assertEqual(201, created.status_code, created.text)
                response = client.get("/api/v1/me/deck-editor/search", params={"query": "Setup Test"})
                self.assertEqual(200, response.status_code, response.text)
                card, = response.json()["cards"]
                self.assertEqual("Setup Test Card", card["name"])
                self.assertEqual("{1}", card["mana_cost"])
                self.assertEqual(["R", "C", "R"], card["produced_mana"])

    def test_bulk_database_indexes_image_references_by_projected_prefix(self):
        with tempfile.TemporaryDirectory() as temporary:
            database_path = _build_database(Path(temporary))
            with CardDatabase(database_path) as database:
                rows = database.image_uris("12345678")
                self.assertEqual(1, len(rows))
                self.assertEqual(
                    "https://cards.scryfall.io/normal/front/test.jpg",
                    rows[0]["normal"],
                )
                self.assertEqual("1", database.metadata()["image_reference_count"])

    def test_projected_image_prefix_keeps_case_order_and_ambiguity(self):
        oracle = "aBcD5678-1234-1234-1234-1234567890ab"
        urls = [f"https://cards.scryfall.io/normal/{face}/test.jpg" for face in ("front", "back")]
        with tempfile.TemporaryDirectory() as temporary:
            database_path = _build_database(
                Path(temporary), oracle_id=oracle, layout="transform",
                card_faces=[
                    {"name": name, "image_uris": {"normal": url}}
                    for name, url in zip(("Front", "Back"), urls, strict=True)
                ],
            )
            with CardDatabase(database_path) as database:
                rows = database.image_uris(oracle.lower())
                self.assertEqual([(0, urls[0]), (1, urls[1])], [
                    (row["face_index"], row["normal"]) for row in rows
                ])
                self.assertEqual(rows, database.image_uris("ABCD5678"))
                self.assertEqual(rows, database.image_uris("AbC"))
                self.assertEqual((), database.image_uris("ABCDFFFF"))

                database.connection.execute(
                    "INSERT INTO card_images(oracle_id, face_index, normal_uri) VALUES (?, ?, ?)",
                    ("AbCd5678-0000-0000-0000-000000000000", 0, urls[0]),
                )
                with self.assertRaisesRegex(KeyError, "Ambiguous oracle_id prefix"):
                    database.image_uris("abcd5678")
                self.assertEqual(rows, database.image_uris(oracle.upper()))

                database.connection.execute("DROP TABLE card_images")
                self.assertEqual((), database.image_uris("abcd5678"))

    def test_compact_rules_database_can_serve_art_from_a_separate_catalog(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            compact = _build_database(root / "compact", image_host=None)
            art = _build_database(root / "art")
            app = create_app(ServerSettings(
                card_db=compact,
                database=root / "server.sqlite3",
                game_root=root / "games",
                image_cache=root / "images",
                card_image_db=art,
            ))
            with TestClient(app) as client, patch(
                "server.data.open_public_https_get", return_value=_ImageResponse(b"jpeg-bytes")
            ) as download:
                response = client.get("/api/v1/cards/12345678/image?size=normal")
                self.assertEqual(200, response.status_code)
                self.assertEqual(b"jpeg-bytes", response.content)
                self.assertEqual(compact, app.state.runtime.card_db.path)
                self.assertEqual("https://cards.scryfall.io/normal/front/test.jpg", download.call_args.args[0])

    def test_card_image_admits_only_raster_mime_before_serving_or_caching(self):
        rasters = (
            ("normal", "jpg", "image/jpeg", "image/jpeg", b"\xff\xd8\xff"),
            ("png", "png", "Image/PNG ; fixture=1", "image/png", b"\x89PNG\r\n\x1a\n"),
            ("small", "webp", "image/webp", "image/webp", b"RIFF\x00\x00\x00\x00WEBP"),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache = root / "images"
            catalog = _build_database(root / "catalog", image_uris={
                size: f"https://cards.scryfall.io/{size}/front/test.{suffix}"
                for size, suffix, _, _, _ in rasters
            })
            app = create_app(ServerSettings(
                card_db=catalog, database=root / "server.sqlite3", game_root=root / "games",
                image_cache=cache,
            ))
            unsupported_bytes = b"inert unsupported media"
            unsupported = _ImageResponse(unsupported_bytes)
            unsupported.headers["Content-Type"] = "image/svg+xml"
            admitted = []
            for size, _, header, _, signature in rasters:
                image = _ImageResponse(signature + f"inert {size} raster fixture".encode())
                image.headers["Content-Type"] = header
                admitted.append(image)
            with (
                TestClient(app) as client,
                patch("server.data.open_public_https_get", side_effect=[unsupported, *admitted]) as fetch,
                patch.object(unsupported, "read1", wraps=unsupported.read1) as read_unsupported,
            ):
                path = "/api/v1/cards/12345678/image"
                denied = client.get(path, params={"size": "normal"})
                self.assertEqual(502, denied.status_code)
                self.assertEqual(
                    {"detail": "Scryfall image response was not a supported raster type"},
                    denied.json(),
                )
                self.assertNotIn(unsupported_bytes, denied.content)
                self.assertTrue(unsupported.closed)
                read_unsupported.assert_not_called()
                self.assertFalse(any(entry.is_file() for entry in cache.rglob("*")))

                for size, _, _, media, signature in rasters:
                    with self.subTest(size=size):
                        for _ in range(2):
                            response = client.get(path, params={"size": size})
                            self.assertEqual(200, response.status_code)
                            self.assertEqual(media, response.headers["content-type"])
                            self.assertEqual(signature + f"inert {size} raster fixture".encode(), response.content)
                self.assertEqual(4, fetch.call_count)
                self.assertEqual(3, len([entry for entry in cache.rglob("*") if entry.is_file()]))

    def test_missing_printing_can_fall_back_to_the_same_oracle_card(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            catalog = _build_database(root / "catalog")
            app = create_app(ServerSettings(
                card_db=catalog, database=root / "server.sqlite3", game_root=root / "games",
                image_cache=root / "images",
            ))

            def image(url, *, headers, allowed_hosts, timeout, provider, budget):
                if "api.scryfall.com" in url:
                    raise HTTPError(url, 404, "Printing unavailable", None, None)
                return _ImageResponse(url.encode())

            with TestClient(app) as client, patch("server.data.open_public_https_get", side_effect=image):
                path = "/api/v1/cards/12345678/image"
                printing = {"edition": "tst", "collector": "17", "language": "en"}
                exact = client.get(path, params=printing)
                fallback = client.get(path, params={**printing, "fallback": True})
                missing = client.get("/api/v1/cards/ffffffff/image", params={**printing, "fallback": True})
            self.assertEqual(404, exact.status_code)
            self.assertEqual(200, fallback.status_code)
            self.assertEqual(b"https://cards.scryfall.io/normal/front/test.jpg", fallback.content)
            self.assertEqual("public, max-age=300", fallback.headers["cache-control"])
            self.assertEqual(404, missing.status_code)

    def test_variable_flying_token_uses_matching_catalog_print_without_replacing_exact_variants(self):
        from types import SimpleNamespace
        from quorune.match_artwork_subject import created_token_art_key

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            oracle = root / "tokens.jsonl"
            rows = [
                dict(oracle_id=oid, name="Shark", layout="token", power=stat, toughness=stat, colors=["U"],
                     keywords=keywords, type_line="Token Creature \u2014 Shark", released_at="2026-01-01",
                     image_uris={"normal": f"https://cards.scryfall.io/{oid}.jpg"})
                for oid, stat, keywords in (("a1" * 16, "*", ["Flying"]), ("b2" * 16, "3", []))
            ]
            oracle.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            rulings = root / "rulings.jsonl"
            rulings.write_text("", encoding="utf-8")
            catalog = root / "tokens.sqlite3"
            build_card_database(oracle, rulings, catalog)
            with CardDatabase(catalog) as db:
                for size, keywords, expected in ((1, ["Flying"], "a1"), (5, ["Flying"], "a1"), (3, [], "b2")):
                    traits = {"type_line": "Token Creature \u2014 Shark", "power": size, "toughness": size,
                              "colors": ["U"], "keywords": keywords}
                    card = SimpleNamespace(printed_name="Shark Token", annotations={"token_characteristics": traits})
                    key = created_token_art_key(card, db)
                    self.assertEqual(expected * 16, db.default_token_image("Shark Token", "normal", art_key=key)["oracle_id"])

    def test_same_name_token_art_uses_creation_variant_and_keeps_name_fallback(self):
        from quorune.carddb import token_art_key

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            variants = (
                ("a1" * 16, "1", ["Flying"], "flying", "2026-01-01"),
                ("b2" * 16, "2", [], "vanilla", "2025-01-01"),
            )
            cards = [
                dict(oracle_id=oid, name="Spirit", layout="token", power=pt, toughness=pt, colors=["W"],
                     keywords=keywords, type_line="Token Creature — Spirit", released_at=date,
                     image_uris={"normal": f"https://cards.scryfall.io/{label}.jpg"})
                for oid, pt, keywords, label, date in variants
            ]
            oracle = root / "tokens.jsonl"
            oracle.write_text("".join(json.dumps(card) + "\n" for card in cards), encoding="utf-8")
            rulings = root / "rulings.jsonl"
            rulings.write_text("", encoding="utf-8")
            catalog = root / "tokens.sqlite3"
            build_card_database(oracle, rulings, catalog)
            app = create_app(ServerSettings(
                card_db=catalog, database=root / "server.sqlite3", game_root=root / "games", image_cache=root / "cache",
            ))
            signature = b"\xff\xd8\xff"
            with (
                TestClient(app) as client,
                patch("server.data.open_public_https_get",
                      side_effect=lambda url, **_: _ImageResponse(signature + url.encode())) as fetch,
            ):
                route = "/api/v1/cards/token/image"
                vanilla = token_art_key("Creature — Spirit", "2", "2", ["W"], [])
                flying = token_art_key("Creature — Spirit", "1", "1", ["W"], ["Flying"])
                for key, label in ((vanilla, "vanilla"), (flying, "flying"), ("c" * 24, "flying"), (None, "flying")):
                    with self.subTest(key=key):
                        params = {"token_name": "Spirit Token"}
                        if key is not None:
                            params["token_art"] = key
                        art = client.get(route, params=params)
                        self.assertEqual(200, art.status_code)
                        self.assertEqual(signature + f"https://cards.scryfall.io/{label}.jpg".encode(), art.content)
                self.assertEqual(2, fetch.call_count)
                unknown = client.get(route, params={"token_name": "Unknown Fixture Token", "token_art": vanilla})
                self.assertEqual(404, unknown.status_code)
                self.assertEqual(2, fetch.call_count)

    def test_token_art_uses_exact_token_aliases_and_the_matching_face(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ordinary = _build_database(root / "rules", name="Goblin")
            front = "https://cards.scryfall.io/art_crop/front/goblin.jpg"
            back = "https://cards.scryfall.io/art_crop/back/spirit.jpg"
            art = _build_database(
                root / "art", image_host=None, oracle_id="d65893a1-6f38-4601-bf74-a24079391cd1",
                name="Goblin // Spirit", layout="double_faced_token", card_faces=[
                    {"name": "Goblin", "image_uris": {"art_crop": front}},
                    {"name": "Spirit", "image_uris": {"art_crop": back}},
                ],
            )
            app = create_app(ServerSettings(
                card_db=ordinary, card_image_db=art, database=root / "server.sqlite3",
                game_root=root / "games", image_cache=root / "images",
            ))

            signature = b"\xff\xd8\xff"

            def download(url, *, headers, allowed_hosts, timeout, provider, budget):
                return _ImageResponse(signature + url.encode())

            with TestClient(app) as client, patch("server.data.open_public_https_get", side_effect=download) as fetch:
                images = "/api/v1/cards/token/image"
                goblin = client.get(images, params={"size": "art_crop", "token_name": "Goblin Token"})
                spirit = client.get(images, params={"size": "art_crop", "token_name": "Spirit"})
                fallback = client.get("/api/v1/cards/ffffffff/image", params={"size": "art_crop", "token_name": "Goblin"})
                exact = client.get("/api/v1/cards/12345678/image", params={"token_name": "Goblin"})
                missing = client.get(images, params={"size": "art_crop", "token_name": "Unknown"})

            for response, source in ((goblin, front), (spirit, back), (fallback, front)):
                self.assertEqual(200, response.status_code, response.text)
                self.assertEqual(signature + source.encode(), response.content)
            self.assertEqual(200, exact.status_code, exact.text)
            self.assertEqual(signature + b"https://cards.scryfall.io/normal/front/test.jpg", exact.content)
            self.assertEqual(404, missing.status_code)
            self.assertEqual(3, fetch.call_count)


class CardImageCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_room_detail_preload_includes_linked_token_and_emblem_without_remote_discovery(self):
        from PIL import Image
        from quorune.deck import DeckEntry
        from server.deck_image_preload import deck_images, original_images

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        raw, rulings, path = root / "cards.jsonl", root / "rulings.jsonl", root / "catalog.sqlite3"
        token_type = "Token Creature — Spirit"
        token_id = "aaaaaaaa-bbbb-cccc-dddd-123456789012"
        rows = [
            {"name": "Caller", "layout": "normal", "type_line": "Planeswalker — Caller",
             "all_parts": [{"component": "token", "id": token_id, "name": "Spirit", "type_line": token_type}]},
            {"name": "Caller Emblem", "layout": "emblem", "type_line": "Emblem — Caller"},
            {"name": "Spirit", "layout": "token", "type_line": token_type, "power": "1", "toughness": "1"},
            {"name": "Spirit", "layout": "token", "type_line": token_type, "power": "4", "toughness": "4"},
            {"name": "Other Emblem", "layout": "emblem", "type_line": "Emblem — Other"},
        ]
        for index, row in enumerate(rows):
            printing = token_id if index == 2 else f"print-{index}"
            row.update(oracle_id=f"0000000{index}-1234-1234-1234-1234567890ab",
                       image_uris={"png": f"https://cards.scryfall.io/png/front/{printing}.png"})
        raw.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        rulings.write_text("", encoding="utf-8")
        build_card_database(raw, rulings, path)
        db = self.enterContext(CardDatabase(path))
        deck = DeckDefinition("Fixture", [DeckEntry("Caller", 2)], [])
        cards = deck_images(db, deck)
        self.assertEqual(["Caller", "Caller Emblem", "Spirit"], [card.name for card, _ in cards])
        urls = [img.preview_url() for card, printing in cards for img in original_images(card, printing)]
        self.assertTrue(all("size=png&face=0&preview=true&preview_width=976" in url for url in urls))
        self.assertIn("/token/image?", urls[2])
        self.assertIn("token_name=Spirit+Token&token_art=", urls[2])
        cache = CardImageCache(root / "cache", lambda: (db,))
        fetched = []

        def download(url, destination, budget):
            fetched.append(url)
            destination.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 80), "navy").save(destination, format="PNG")
            return "image/png"

        with patch.object(cache, "_download", side_effect=download):
            await asyncio.gather(cache.prefetch(cards, width=976), cache.prefetch(cards, width=976))
            await cache.prefetch(cards, width=976)
        self.assertCountEqual([row["image_uris"]["png"] for row in rows[:3]], fetched)
        self.assertEqual(3, len(list(cache.root.rglob("*-preview-976-v1.webp"))))

        # This is an ordinary, full-detail bundle including both linked
        # kinds. Decode using only the exact public source's individual grant.
        from types import SimpleNamespace
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from server.sealed_prints import SealedPrints, BUCKET, print_identity
        from server.sealed_print_delivery import attach_visible_prints

        async def warm(room, chosen, *, wait):
            self.assertTrue(wait)
            self.assertIs(chosen, deck)
            return await cache.prefetch(cards, width=976)

        pool = SealedPrints(warm)
        self.addAsyncCleanup(pool.close)
        lists = {"B": ("deck1", deck)}
        handle, = pool.offer("room", lists, {"A"})
        ticket = pool.find("room", handle)
        self.assertIsNone(pool.find("different", handle))
        first, same = await asyncio.gather(pool.build(ticket, deck), pool.build(ticket, deck))
        self.assertIs(first, same)
        self.assertEqual(first.size % BUCKET, 0)
        self.assertEqual(len(first.records), 3)
        self.assertEqual(len({record.key for record in first.records.values()}), 3)
        for card, printing in cards:
            image, = original_images(card, printing)
            grant = first.records[print_identity(image)]
            with first.path.open("rb") as stream:
                stream.seek(grant.offset)
                block = stream.read(grant.length)
            decoded = AESGCM(grant.key).decrypt(
                block[:12], block[12:], f"np1:{handle}:{grant.offset}".encode("ascii"))
            size = int.from_bytes(decoded[:4], "big")
            self.assertEqual(decoded[4:4 + size], next(cache.root.rglob("*-preview-976-v1.webp")).read_bytes())
            self.assertNotIn(image.oracle.encode(), block)
        self.assertFalse(pool.current("room", "game", ("guest", "A")))
        ticket.viewers.add(("guest", "A"))
        spec = SimpleNamespace(roster=(("B", "other", "deck1", True),), decks={"B": deck})
        pool.freeze("room", "game", spec)
        self.assertIs(pool.current("room", "game", ("guest", "A"))["B"], first)
        self.assertFalse(pool.current("room", "other", ("guest", "A")))
        self.assertFalse(pool.current("room", "game", ("new", "A")))
        runtime = SimpleNamespace(room_artwork=SimpleNamespace(sealed=pool))
        access = SimpleNamespace(membership={"room_id": "room", "seat": "A", "spectator": False},
                                 guest_id="guest", game_id="game", prints={})
        identity = next(iter(first.records))
        frame = {"packet": {"principal": "pilot:A"}}
        capture = {"print_faces": [("mine", "A", identity), ("shown", "B", identity)]}
        attach_visible_prints(runtime, access, capture, frame)
        self.assertEqual(set(frame["sealed_prints"]), {"shown"})
        spectator = {"packet": {"principal": "spectator"}}
        attach_visible_prints(runtime, access, capture, spectator)
        self.assertNotIn("sealed_prints", spectator)
        # Start on a different submission, even without a new lobby poll.
        spec.roster = (("B", "other", "deck2", True),)
        pool.freeze("room", "new-game", spec)
        self.assertFalse(pool.current("room", "new-game", ("guest", "A")))
        self.assertIsNone(pool.find("room", handle))

    def test_transient_full_print_failure_reuses_the_warmed_card_preview(self):
        from PIL import Image
        from server.app_catalog_routes import register_catalog_routes

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        catalog = _build_database(root / "catalog", image_uris={
            "png": "https://cards.scryfall.io/png/front/test.png",
            "large": "https://cards.scryfall.io/large/front/test.jpg",
            "normal": "https://cards.scryfall.io/normal/front/test.jpg",
        })
        database = self.enterContext(CardDatabase(catalog))
        oracle = json.loads((root / "catalog" / "oracle.jsonl").read_text(encoding="utf-8"))["oracle_id"]
        folder = root / "images" / oracle
        folder.mkdir(parents=True)
        Image.new("RGB", (488, 680), "blue").save(folder / "0-normal.jpg")
        app = FastAPI()
        cache = app.state.images = CardImageCache(root / "images", lambda: (database,))
        register_catalog_routes(app, build_id="fixture", static_dir=root, system_refresh_token=None)
        query = "/api/v1/cards/12345678/image?size=png&face=0&preview=true&preview_width=976"
        with TestClient(app) as client, patch.object(cache, "_download", side_effect=TimeoutError()) as fetch:
            warm = client.get("/api/v1/cards/12345678/image?size=normal&face=0&preview=true")
            self.assertEqual(200, warm.status_code)
            self.assertFalse(fetch.called)
            response = client.get(query)
            self.assertEqual(200, response.status_code)
            self.assertEqual(warm.content, response.content)
            self.assertNotIn("immutable", response.headers["cache-control"])
            self.assertEqual(["https://cards.scryfall.io/png/front/test.png"] * 2,
                             [call.args[0] for call in fetch.call_args_list])
            # A transient downgrade may never poison the requested full print.
            Image.new("RGB", (744, 1040), "green").save(folder / "0-png.png")
            recovered = client.get(query)
            self.assertIn("immutable", recovered.headers["cache-control"])
            with Image.open(BytesIO(recovered.content)) as image:
                self.assertEqual((744, 1040), image.size)

    def test_truncated_webp_preview_with_a_valid_signature_is_rebuilt(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "0-normal.jpg"
            Image.new("RGB", (32, 44), "blue").save(source)
            preview = CardImageCache._preview_file(source)
            complete = preview.read_bytes()
            preview.write_bytes(complete[:20])
            self.assertEqual(complete, CardImageCache._preview_file(source).read_bytes())

    def test_interrupted_download_never_publishes_a_partial_original(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "0-normal.jpg"
            partial = _ImageResponse(b"\xff\xd8\xffinterrupted")
            partial.headers["Content-Length"] = "1000"
            with patch("server.data.open_public_https_get", return_value=partial):
                with self.assertRaises(ConnectionError):
                    CardImageCache._download("https://cards.scryfall.io/normal/front/test.jpg", target)
            self.assertEqual([], list(target.parent.iterdir()))

    async def test_legacy_list_image_requires_unique_oracle_language_and_number(self):
        oracle = "13575cf9-0000-0000-0000-000000000000"
        other = "d9517c5d-0000-0000-0000-000000000000"
        database = Mock()
        database.image_uris.return_value = [{"oracle_id": oracle}]
        cache = CardImageCache(Path(self.enterContext(tempfile.TemporaryDirectory())), lambda: (database,))
        metadata = {"oracle_id": oracle, "image_uris": {"normal": "https://cards.scryfall.io/front/a.jpg"}}
        async def lookup(path):
            if path == "resolved":
                return metadata
            try:
                raise HTTPError("https://api.scryfall.com", 404, "missing", {}, None)
            except HTTPError as exc:
                raise KeyError("missing") from exc

        def row(number, identifier="resolved", language="en"):
            return {"printing": {"set_code": "plst", "collector_number": number,
                                 "language": language, "scryfall_id": identifier}}

        page = {"printings": [row("ABC-42"), row("Z-42", "foreign", "fr"), row("ABC-142")],
                "has_more": False}
        with patch.object(cache, "_metadata_for_printing", side_effect=lookup), patch.object(
            cache, "printing_options", return_value=page,
        ) as options:
            for path in ("plist/42/en", "PLST/42/en", "mb1/ABC-42/en"):
                self.assertEqual(await cache._image_metadata(path, oracle[:8]), metadata)
                options.assert_awaited_with(oracle, 1, include_other_languages=False, set_code="plst")
            for path in ("mb1/371/en", "plist/42/ja", "unrelated/42/en", "missing-id"):
                with self.assertRaises(KeyError):
                    await cache._image_metadata(path, oracle[:8])
            with self.assertRaises(KeyError):
                await cache._image_metadata("mb1/42/en", oracle[:8])
            database.image_uris.return_value = [{"oracle_id": oracle}, {"oracle_id": other}]
            with self.assertRaises(KeyError):
                await cache._image_metadata("plist/42/en", oracle[:8])
            database.image_uris.return_value = [{"oracle_id": oracle}]
            page["printings"].append(row("ABC-42★"))
            path = cache._printing_path(CardPrinting(set_code="plist", collector_number="42★"))
            self.assertEqual(path, "plist/42%E2%98%85/en")
            self.assertEqual(await cache._image_metadata(path, oracle[:8]), metadata)
            page["has_more"] = True
            with self.assertRaises(KeyError):
                await cache._image_metadata("plist/42/en", oracle[:8])
            page["has_more"] = False
            page["printings"].append(row("XYZ-42", "another"))
            with self.assertRaises(KeyError):
                await cache._image_metadata("plist/42/en", oracle[:8])
            page["printings"] = [row("ABC-42")]
            metadata["oracle_id"] = other
            with self.assertRaises(KeyError):
                await cache._image_metadata("plist/42/en", oracle[:8])

    async def test_legacy_preview_does_not_warm_exact_generation_or_other_printing_cache(self):
        from PIL import Image

        cache = CardImageCache(Path(self.enterContext(tempfile.TemporaryDirectory())), lambda: ())
        oracle = "13575cf9-0000-0000-0000-000000000000"
        printing = CardPrinting(set_code="plist", collector_number="232")
        metadata = {"oracle_id": oracle, "image_uris": {"normal": "https://cards.scryfall.io/front/a.jpg"}}
        def download(_url, destination, _budget):
            destination.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (16, 16), "blue").save(destination, format="JPEG")
            return "image/jpeg"

        with patch.object(cache, "_image_metadata", return_value=metadata) as recover, \
                patch.object(cache, "_metadata_for_printing", side_effect=KeyError("strict")), \
                patch.object(cache, "_download", side_effect=download):
            for _ in range(2):
                preview, _ = await cache.get_preview(oracle, face=0, size="normal", printing=printing)
                self.assertTrue(preview.is_file())
            for size in ("normal", "png"):
                with self.assertRaisesRegex(KeyError, "strict"):
                    await cache.get(oracle, face=0, size=size, printing=printing)
            recover.assert_awaited_once()

    async def test_existing_print_and_transient_failures_do_not_search_for_substitutes(self):
        cache = CardImageCache(Path(self.enterContext(tempfile.TemporaryDirectory())), lambda: ())
        with patch.object(cache, "_metadata_for_printing", return_value={"oracle_id": "exact"}) as lookup, \
                patch.object(cache, "printing_options") as options:
            self.assertEqual(await cache._image_metadata("plst/ABC-42/en", "13575cf9"), {"oracle_id": "exact"})
            lookup.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                await cache._image_metadata("plist/42/en", "13575cf9")
            options.assert_not_awaited()

    async def test_preview_clients_share_conversion_when_one_request_is_cancelled(self):
        from threading import Event
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = root / "0-png.png"
            Image.new("RGB", (744, 1040), "blue").save(original)
            cache = CardImageCache(root, lambda: ())
            both_requests = asyncio.Event()
            started, release = Event(), Event()
            requests = 0
            convert = cache._preview_file

            async def load(*_args, **_kwargs):
                nonlocal requests
                requests += 1
                if requests == 2:
                    both_requests.set()
                return original, "image/png"

            def convert_after_second_request(source, width):
                started.set()
                self.assertTrue(release.wait(5))
                return convert(source, width)

            def preview():
                return cache.get_preview("12345678", face=0, size="png", width=976)

            with (patch.object(cache, "get", side_effect=load),
                  patch.object(cache, "_preview_file", side_effect=convert_after_second_request) as conversion):
                first = asyncio.create_task(preview())
                second = None
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 5))
                    second = asyncio.create_task(preview())
                    await asyncio.wait_for(both_requests.wait(), 5)
                    first.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await first
                finally:
                    release.set()
                path, media = await second
                self.assertEqual("image/webp", media)
                self.assertEqual(b"WEBP", path.read_bytes()[8:12])
                conversion.assert_called_once_with(original, 976)

    def test_preview_publication_keeps_a_complete_file_published_during_encoding(self):
        from io import BytesIO
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = root / "0-png.png"
            destination = root / "0-png-preview-976-v1.webp"
            Image.new("RGB", (744, 1040), "blue").save(original)
            encoded = BytesIO()
            Image.new("RGB", (744, 1040), "red").save(encoded, format="WEBP")
            winner = encoded.getvalue()
            encoded = BytesIO()
            Image.new("RGB", (744, 1040), "blue").save(encoded, format="WEBP")
            loser = encoded.getvalue()

            def encode_after_other_process_publishes(_data, *, width):
                self.assertEqual(976, width)
                destination.write_bytes(winner)
                return loser

            with patch("server.deck_artwork_media.artwork_preview_webp", side_effect=encode_after_other_process_publishes):
                self.assertEqual(destination, CardImageCache._preview_file(original, 976))
            self.assertEqual(winner, destination.read_bytes())

    async def test_board_preview_uses_full_source_pixels_with_large_and_normal_fallbacks(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for variant, suffix, dimensions in (
                ("normal", "jpg", (488, 680)), ("large", "jpg", (672, 936)), ("png", "png", (744, 1040)),
            ):
                Image.new("RGB", dimensions, "blue").save(root / f"0-{variant}.{suffix}")
            cache = CardImageCache(root, lambda: ())

            async def load(_oracle, *, face, size):
                path = root / f"{face}-{size}.{'png' if size == 'png' else 'jpg'}"
                if not path.is_file():
                    if size == "png":
                        raise HTTPError("", 404, "No PNG", {}, None)
                    raise KeyError(size)
                return path, "image/png" if size == "png" else "image/jpeg"

            with patch.object(cache, "get", side_effect=load) as request:
                low, low_type = await cache.get_preview("12345678", face=0, size="normal")
                previous, previous_type = await cache.get_preview("12345678", face=0, size="normal", width=976)
                full, full_type = await cache.get_preview("12345678", face=0, size="png", width=976)
                (root / "0-png.png").unlink()
                large, large_type = await cache.get_preview("12345678", face=0, size="png", width=976)
                (root / "0-large.jpg").unlink()
                fallback, fallback_type = await cache.get_preview("12345678", face=0, size="png", width=976)
                self.assertEqual(
                    ["normal", "large", "png", "png", "large", "png", "large", "normal"],
                    [call.kwargs["size"] for call in request.call_args_list],
                )

            self.assertEqual({"image/webp"}, {low_type, previous_type, full_type, large_type, fallback_type})
            self.assertEqual(previous, large)
            for preview, dimensions in ((low, (488, 680)), (full, (744, 1040)), (large, (672, 936)), (fallback, (488, 680))):
                with Image.open(preview) as image:
                    self.assertEqual("WEBP", image.format)
                    self.assertEqual(dimensions, image.size)

    async def test_match_preview_reuses_one_webp_for_card_sizes(self):
        from unittest.mock import AsyncMock

        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "0-normal.jpg"
            Image.new("RGB", (488, 680), "blue").save(source)
            cache = CardImageCache(Path(folder), lambda: ())
            with patch.object(cache, "get", new_callable=AsyncMock, return_value=(source, "image/jpeg")) as load:
                normal = await cache.get_preview("12345678", face=0, size="normal")
                requested_png = await cache.get_preview("12345678", face=0, size="png")
            self.assertEqual(normal, requested_png)
            self.assertEqual("image/webp", normal[1])
            self.assertEqual(b"WEBP", normal[0].read_bytes()[8:12])
            self.assertTrue(all(call.kwargs["size"] == "normal" for call in load.call_args_list))

    async def test_deck_printings_default_to_english_and_cache_the_explicit_multilingual_view_separately(self):
        import urllib.parse

        oracle = "12345678-1234-1234-1234-1234567890ab"
        english = {"oracle_id": oracle, "id": "00be5512-ec1e-4cdf-9c6c-40867ca36640",
                   "set": "tst", "collector_number": "1", "lang": "en", "finishes": ["nonfoil"]}
        alternate = {**english, "id": "0e80359d-2eed-439a-9b76-ac13d4907116", "lang": "ja"}
        unrelated = {**english, "oracle_id": "00000000-0000-0000-0000-000000000000"}
        requests = []

        def printings(url, *, headers, allowed_hosts, timeout, provider, budget):
            self.assertEqual(frozenset({"api.scryfall.com"}), allowed_hosts)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            requests.append(query)
            return _ImageResponse(json.dumps({"data": [english, alternate, unrelated], "has_more": False}).encode())

        with tempfile.TemporaryDirectory() as temp, patch("server.data.open_public_https_get", side_effect=printings):
            cache = CardImageCache(Path(temp), lambda: ())
            options = await cache.printing_options(oracle, 1)
            alternate_options = await cache.printing_options(oracle, 1, include_other_languages=True)
            self.assertEqual(options, await cache.printing_options(oracle, 1))
            self.assertEqual(alternate_options, await cache.printing_options(oracle, 1, include_other_languages=True))
        self.assertEqual(["en"], [row["printing"]["language"] for row in options["printings"]])
        self.assertEqual(["en", "ja"], [row["printing"]["language"] for row in alternate_options["printings"]])
        self.assertEqual(2, len(requests))
        self.assertEqual(["false"], requests[0]["include_multilingual"])
        self.assertIn(" lang:en", requests[0]["q"][0])
        self.assertEqual(["true"], requests[1]["include_multilingual"])
        self.assertNotIn(" lang:en", requests[1]["q"][0])

    async def test_printing_pages_share_requests_without_blocking_cached_or_unrelated_pages(self):
        oracle = "12345678-1234-1234-1234-1234567890ab"
        started = asyncio.Event()
        release = asyncio.Event()
        requests = []

        async def query(_budget, _lookup, _oracle, page, languages):
            requests.append((page, languages))
            if page == 2:
                started.set()
                await release.wait()
            return {"printings": [], "has_more": page < 3}

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        cache = CardImageCache(Path(directory.name), lambda: ())
        with patch.object(cache, "_query_printing", side_effect=query):
            cached = await cache.printing_options(oracle, 1)
            first = asyncio.create_task(cache.printing_options(oracle, 2))
            second = asyncio.create_task(cache.printing_options(oracle, 2))
            try:
                await asyncio.wait_for(started.wait(), timeout=2)
                self.assertEqual(cached, await asyncio.wait_for(cache.printing_options(oracle, 1), timeout=2))
                result = await asyncio.wait_for(cache.printing_options(oracle, 3), timeout=2)
                self.assertFalse(result["has_more"])
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
            finally:
                release.set()
                results = await asyncio.gather(first, second, return_exceptions=True)

        self.assertEqual({"printings": [], "has_more": True}, results[1])
        self.assertEqual([(1, False), (2, False), (3, False)], requests)


    async def test_deck_warmup_prepares_the_same_printed_reverse_tile_the_table_requests(self):
        from PIL import Image

        oracle = "12345678-1234-1234-1234-1234567890ab"
        faces = [
            {"name": side, "image_uris": {
                size: f"https://cards.scryfall.io/{size}/{side.lower()}/print.jpg"
                for size in ("normal", "small", "large")
            }}
            for side in ("Front", "Back")
        ]
        metadata = {"oracle_id": oracle, "card_faces": faces}
        provider = "https://api.scryfall.com/cards/tst/42/en"
        requested = []

        def urlopen(url, **kwargs):
            requested.append(url)
            if url == provider:
                return BytesIO(json.dumps(metadata).encode())
            color = "blue" if "/front/" in url else "red"
            image = BytesIO()
            Image.new("RGB", (8, 8), color).save(image, format="JPEG")
            return _ImageResponse(image.getvalue())

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot = _build_database(root, layout="transform", card_faces=faces)
            with CardDatabase(snapshot) as database:
                card, = database.iter_cards()
                self.assertEqual(oracle, card.oracle_id)
                printing = CardPrinting(
                    scryfall_id="00be5512-ec1e-4cdf-9c6c-40867ca36640",
                    set_code="tst", collector_number="42", finish="foil",
                )
                coordinates = CardPrinting(set_code="tst", collector_number="42")
                cache = CardImageCache(root / "images", lambda: (database,))
                with patch("server.data.open_public_https_get", side_effect=urlopen):
                    await cache.prefetch([(card, printing), (card, printing)])
                    warmed = list(requested)
                    for face, channel in ((0, 2), (1, 0)):
                        tile, mime = await cache.get_preview(oracle[:8], face=face, size="small", printing=coordinates)
                        detail, detail_mime = await cache.get_preview(oracle[:8], face=face, size="large", printing=coordinates)
                        self.assertEqual((tile, "image/webp"), (detail, detail_mime))
                        self.assertEqual("image/webp", mime)
                        with Image.open(tile) as preview:
                            self.assertEqual("WEBP", preview.format)
                            pixel = preview.getpixel((0, 0))
                            self.assertEqual(channel, pixel.index(max(pixel)))
                self.assertEqual(warmed, requested)
                self.assertEqual([provider, *(face["image_uris"]["normal"] for face in faces)], warmed)


    async def test_adventure_uses_the_cached_front_image_for_both_faces(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot = _build_database(
                root, layout="adventure", card_faces=[{"name": "Creature"}, {"name": "Adventure"}],
            )
            with CardDatabase(snapshot) as database:
                cache = CardImageCache(root / "images", lambda: (database,))
                with patch("server.data.open_public_https_get", return_value=_ImageResponse(b"\xff\xd8\xfffront image fixture")) as download:
                    front, _ = await cache.get("12345678", face=0)
                    adventure, _ = await cache.get("12345678", face=1)
                    with self.assertRaises(KeyError):
                        await cache.get("12345678", face=2)
                self.assertEqual(front, adventure)
                download.assert_called_once()

    async def test_printing_sizes_share_metadata_and_retry_a_transient_image_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = CardImageCache(Path(temporary), lambda: ())
            oracle_id = "12345678-1234-1234-1234-1234567890ab"
            printing = CardPrinting(set_code="soc", collector_number="210", language="en")
            requested = {size: f"https://cards.scryfall.io/{size}/front/exact.jpg" for size in ("small", "normal", "large")}
            metadata = "https://api.scryfall.com/cards/soc/210/en"
            calls: list[str] = []

            def read(url, *, headers, allowed_hosts, timeout, provider, budget):
                calls.append(url)
                attempt = calls.count(url)
                if url == metadata:
                    if attempt == 1:
                        raise HTTPError(url, 503, "Unavailable", None, None)
                    return BytesIO(json.dumps({"oracle_id": oracle_id, "image_uris": requested}).encode())
                if url == requested["small"] and attempt == 1:
                    raise HTTPError(url, 502, "Temporary CDN failure", None, None)
                return _ImageResponse(url.encode())

            with patch("server.data.open_public_https_get", side_effect=read):
                small, normal = await asyncio.gather(
                    cache.get(oracle_id[:8], printing=printing, size="small"),
                    cache.get(oracle_id[:8], printing=printing, size="normal"),
                )
                large = await cache.get(oracle_id[:8], printing=printing, size="large")
            self.assertEqual(2, calls.count(metadata))
            self.assertEqual(2, calls.count(requested["small"]))
            self.assertEqual(1, calls.count(requested["normal"]))
            self.assertEqual(1, calls.count(requested["large"]))
            for size, (path, media_type) in zip(requested, (small, normal, large), strict=True):
                self.assertEqual("image/jpeg", media_type)
                self.assertEqual(requested[size].encode(), path.read_bytes())
            self.assertEqual(3, cache.downloaded)

    async def test_one_slow_printing_does_not_block_other_printing_lookups(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = CardImageCache(Path(temporary), lambda: ())
            oracle_id = "12345678-1234-1234-1234-1234567890ab"
            first_started, second_started = Event(), Event()

            def read(url, *, headers, allowed_hosts, timeout, provider, budget):
                if url.endswith("/tst/1/en"):
                    first_started.set()
                    if not second_started.wait(5):
                        raise AssertionError("A metadata lookup held up the next printing")
                elif url.endswith("/tst/2/en"):
                    if not first_started.wait(5):
                        raise AssertionError("The first lookup did not start")
                    second_started.set()
                else:
                    return _ImageResponse(url.encode())
                return BytesIO(json.dumps({
                    "oracle_id": oracle_id, "image_uris": {"normal": "https://cards.scryfall.io/normal/front/exact.jpg"},
                }).encode())

            with patch("server.data.open_public_https_get", side_effect=read):
                paths = await asyncio.gather(*(
                    cache.get(oracle_id[:8], printing=CardPrinting(set_code="tst", collector_number=number))
                    for number in ("1", "2")
                ))
            self.assertEqual(["image/jpeg", "image/jpeg"], [media_type for _, media_type in paths])

    async def test_selected_printing_uses_shared_art_or_the_requested_physical_face(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = CardImageCache(Path(temporary), lambda: ())
            shared = {"normal": "https://cards.scryfall.io/normal/front/edition-one.jpg"}
            front = {"normal": "https://cards.scryfall.io/normal/front/edition-two.jpg"}
            back = {"normal": "https://cards.scryfall.io/normal/back/edition-two.jpg"}
            oracle_id = "12345678-1234-1234-1234-1234567890ab"
            printings = {
                "https://api.scryfall.com/cards/tst/1/en": {
                    "oracle_id": oracle_id, "image_uris": shared, "card_faces": [{}, {}],
                },
                "https://api.scryfall.com/cards/tst/2/en": {
                    "oracle_id": oracle_id, "card_faces": [{"image_uris": front}, {"image_uris": back}],
                },
            }

            def urlopen(url, *, headers, allowed_hosts, timeout, provider, budget):
                payload = printings.get(url)
                if payload is not None:
                    return BytesIO(json.dumps(payload).encode())
                return _ImageResponse(url.encode())

            with patch("server.data.open_public_https_get", side_effect=urlopen):
                shared_printing = CardPrinting(set_code="tst", collector_number="1")
                front_face, _ = await cache.get("12345678", printing=shared_printing)
                other_face, _ = await cache.get("12345678", face=1, printing=shared_printing)
                self.assertEqual(shared["normal"].encode(), front_face.read_bytes())
                self.assertEqual(front_face.read_bytes(), other_face.read_bytes())

                two_sided_printing = CardPrinting(set_code="tst", collector_number="2")
                front_face, _ = await cache.get("12345678", printing=two_sided_printing)
                back_face, _ = await cache.get("12345678", face=1, printing=two_sided_printing)
                self.assertEqual(front["normal"].encode(), front_face.read_bytes())
                self.assertEqual(back["normal"].encode(), back_face.read_bytes())

    async def test_image_is_downloaded_once_and_then_served_from_local_cache(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = CardDatabase(_build_database(root))
            cache = CardImageCache(root / "images", lambda: (database,))
            destination = root / "images" / database.lookup("Setup Test Card").oracle_id / "0-normal.jpg"
            destination.parent.mkdir(parents=True)
            destination.write_bytes(b"inert non-raster cache fixture")
            valid = b"\xff\xd8\xffjpeg-bytes"
            calls = []

            def urlopen(url, *, headers, allowed_hosts, timeout, provider, budget):
                calls.append((url, timeout))
                return _ImageResponse(valid)

            try:
                with patch("server.data.open_public_https_get", side_effect=urlopen):
                    first, media_type = await cache.get("12345678", size="normal")
                    second, _ = await cache.get("12345678", size="normal")
                self.assertEqual(first, second)
                self.assertEqual(valid, first.read_bytes())
                self.assertEqual("image/jpeg", media_type)
                self.assertEqual(1, len(calls))
                self.assertEqual(1, cache.downloaded)
            finally:
                database.close()

    async def test_shared_image_download_survives_cancelled_request_and_releases_key(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            closing(CardDatabase(_build_database(Path(temporary)))) as database,
        ):
            cache = CardImageCache(Path(temporary) / "images", lambda: (database,))
            started = Event()
            finish = Event()

            def download(_source, destination, _budget):
                started.set()
                if not finish.wait(5):
                    raise TimeoutError("Image cache fixture was not released")
                destination.parent.mkdir(parents=True)
                destination.write_bytes(b"\xff\xd8\xfffixture image")
                return "image/jpeg"

            with patch.object(cache, "_download", side_effect=download) as fetch:
                first = asyncio.create_task(cache.get("12345678"))
                requests = [first]
                try:
                    self.assertTrue(await asyncio.to_thread(started.wait, 3))
                    first.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await first
                    self.assertEqual(1, len(cache._downloads))

                    follower = asyncio.create_task(cache.get("12345678"))
                    requests.append(follower)
                    await asyncio.sleep(0)
                    self.assertFalse(follower.done())
                    finish.set()
                    destination, content_type = await follower
                finally:
                    finish.set()
                    await asyncio.gather(*requests, *cache._downloads.values(), return_exceptions=True)

                self.assertEqual(b"\xff\xd8\xfffixture image", destination.read_bytes())
                self.assertEqual("image/jpeg", content_type)
                self.assertEqual(1, cache.downloaded)
                self.assertEqual({}, cache._downloads)
                fetch.assert_called_once()
                self.assertEqual((destination, content_type), await cache.get("12345678"))
                fetch.assert_called_once()

    async def test_failed_image_download_releases_key_for_retry(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            closing(CardDatabase(_build_database(Path(temporary)))) as database,
        ):
            cache = CardImageCache(Path(temporary) / "images", lambda: (database,))

            def retry(_source, destination, _budget):
                destination.parent.mkdir(parents=True)
                destination.write_bytes(b"fixture image")
                return "image/jpeg"

            with patch.object(cache, "_download", side_effect=OSError("fixture unavailable")) as failed:
                with self.assertRaisesRegex(OSError, "fixture unavailable"):
                    await cache.get("12345678")
                failed.assert_called_once()
            self.assertEqual({}, cache._downloads)
            self.assertEqual(0, cache.downloaded)

            with patch.object(cache, "_download", side_effect=retry):
                destination, _ = await cache.get("12345678")
                self.assertEqual(b"fixture image", destination.read_bytes())
            self.assertEqual({}, cache._downloads)
            self.assertEqual(1, cache.downloaded)

    async def test_expired_metadata_body_cannot_publish_or_start_its_retry(self):
        from quorune.https_fetch import HttpsFetchBudgetExpired

        with tempfile.TemporaryDirectory() as temporary:
            clock = Mock(return_value=100.0)
            path = "tst/7/en"
            identity = "12345678-1234-1234-1234-1234567890ab"
            payload = json.dumps({"oracle_id": identity}).encode()
            late, valid = BytesIO(payload), BytesIO(payload)
            opener = Mock()
            opener.open.side_effect = [late, valid]
            read = late.read1

            def read_late(size):
                chunk = read(size)
                clock.return_value = 121.0
                return chunk

            cache = CardImageCache(Path(temporary), lambda: ())
            with (
                patch.object(late, "read1", side_effect=read_late),
                patch("quorune.https_fetch.monotonic", clock),
                patch("quorune.https_fetch.urllib.request.build_opener", return_value=opener),
            ):
                with self.assertRaises(HttpsFetchBudgetExpired):
                    await cache._metadata_for_printing(path)
                opener.open.assert_called_once()
                self.assertTrue(late.closed)
                self.assertNotIn(path, cache._printing_metadata)
                accepted = await cache._metadata_for_printing(path)
                self.assertEqual(identity, accepted["oracle_id"])
                self.assertEqual(accepted, await cache._metadata_for_printing(path))
            self.assertEqual(2, opener.open.call_count)

    async def test_expired_art_body_releases_cache_key_without_retry_or_publish(self):
        from quorune.https_fetch import HttpsFetchBudgetExpired

        with (
            tempfile.TemporaryDirectory() as temporary,
            CardDatabase(_build_database(Path(temporary) / "catalog")) as database,
        ):
            root = Path(temporary)
            clock = Mock(return_value=100.0)
            late = _ImageResponse(b"inert late thumbnail")
            valid = _ImageResponse(b"inert next thumbnail")
            opener = Mock()
            opener.open.side_effect = [late, valid]
            read = late.read1

            def read_late(size):
                chunk = read(size)
                clock.return_value = 191.0
                return chunk

            destination = root / "images"
            cache = CardImageCache(destination, lambda: (database,))
            with (
                patch.object(late, "read1", side_effect=read_late),
                patch("quorune.https_fetch.monotonic", clock),
                patch("quorune.https_fetch.urllib.request.build_opener", return_value=opener),
            ):
                with self.assertRaises(HttpsFetchBudgetExpired):
                    await cache.get("12345678")
                opener.open.assert_called_once()
                self.assertTrue(late.closed)
                self.assertFalse(any(entry.is_file() for entry in destination.rglob("*")))
                self.assertEqual(0, cache.downloaded)
                result, mime = await cache.get("12345678")
                self.assertEqual((b"inert next thumbnail", "image/jpeg"), (result.read_bytes(), mime))
            self.assertEqual(2, opener.open.call_count)
            self.assertEqual(1, cache.downloaded)

    async def test_scryfall_image_redirect_retains_bytes_mime_and_cache_write(self):
        initial = "https://cards.scryfall.io/normal/front/fixture.jpg"
        final = "https://cards.scryfall.io/normal/front/fixture-v2.jpg"
        intermediate = BytesIO(b"redirect body")
        redirect = HTTPError(initial, 302, "Found", {"Location": "fixture-v2.jpg"}, intermediate)
        response = _ImageResponse(b"verified image bytes")
        opener = Mock()
        opener.open.side_effect = [redirect, response]
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch("quorune.https_fetch.urllib.request.build_opener", return_value=opener),
            patch.object(intermediate, "read", wraps=intermediate.read) as read_redirect,
        ):
            destination = Path(temporary) / "card.jpg"
            self.assertEqual("image/jpeg", CardImageCache._download(initial, destination))
            self.assertEqual(b"verified image bytes", destination.read_bytes())
            self.assertFalse(destination.with_name("card.jpg.part").exists())
        self.assertEqual([initial, final], [call.args[0].full_url for call in opener.open.call_args_list])
        self.assertTrue(intermediate.closed)
        read_redirect.assert_not_called()

    async def test_scryfall_image_and_api_reject_redirects_to_other_authorities(self):
        initial = "https://cards.scryfall.io/normal/front/fixture.jpg"
        oracle = "12345678-1234-1234-1234-1234567890ab"
        opener = Mock()
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch("quorune.https_fetch.urllib.request.build_opener", return_value=opener),
        ):
            destination = Path(temporary) / "card.jpg"
            with self.subTest(service="image bytes"):
                opener.open.side_effect = HTTPError(
                    initial, 302, "Found", {"Location": "https://api.scryfall.com/fixture"}, BytesIO(),
                )
                with self.assertRaisesRegex(ValueError, "image service redirected outside"):
                    CardImageCache._download(initial, destination)
                opener.open.assert_called_once()
                self.assertFalse(destination.exists())
                self.assertFalse(destination.with_name("card.jpg.part").exists())

            opener.reset_mock()
            with self.subTest(service="printing options"):
                opener.open.side_effect = HTTPError(
                    "https://api.scryfall.com/cards/search", 307, "Temporary Redirect",
                    {"Location": "https://cards.scryfall.io/fixture"}, BytesIO(),
                )
                with self.assertRaisesRegex(ValueError, "Scryfall API redirected outside"):
                    CardImageCache._printing_page(oracle, 1, budget=HttpsFetchBudget(12))
                opener.open.assert_called_once()
                self.assertTrue(opener.open.call_args.args[0].full_url.startswith("https://api.scryfall.com/"))

    async def test_non_scryfall_image_host_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = CardDatabase(_build_database(root, image_host="attacker.invalid"))
            cache = CardImageCache(root / "images", lambda: (database,))
            try:
                with self.assertRaises(ValueError):
                    await cache.get("12345678", size="normal")
            finally:
                database.close()


class ManagedScryfallDataTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _items() -> dict[str, ScryfallBulkItem]:
        return {
            "oracle_cards": ScryfallBulkItem(
                "oracle_cards",
                "Oracle Cards",
                "new-oracle",
                "https://data.scryfall.io/oracle.jsonl.gz",
            ),
            "rulings": ScryfallBulkItem(
                "rulings",
                "Rulings",
                "new-rulings",
                "https://data.scryfall.io/rulings.jsonl.gz",
            ),
        }

    async def test_daily_update_is_built_beside_active_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = _build_database(root)
            manager = ManagedScryfallData(
                database,
                root / "bulk",
                root / "snapshots",
                root / "games",
                enabled=True,
            )
            manager.metadata = manager._read_metadata(database)
            manager.ready = True
            manager._ready_notified = True

            def refresh(destination, **_kwargs):
                shutil.copy2(database, destination)
                with closing(sqlite3.connect(destination)) as connection:
                    connection.executemany(
                        "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                        [
                            ("scryfall_oracle_updated_at", "new-oracle"),
                            ("scryfall_rulings_updated_at", "new-rulings"),
                        ],
                    )
                    connection.commit()
                return {}

            with (
                patch("server.data.fetch_bulk_manifest", return_value=(self._items(), {})),
                patch("server.data.refresh_scryfall_database", side_effect=refresh),
            ):
                await manager.refresh()
            self.assertTrue(manager.ready)
            self.assertTrue(manager.restart_required)
            self.assertEqual("update_ready", manager.phase)
            self.assertTrue(manager.pending_database.is_file())
            self.assertEqual("old-oracle", manager.metadata["scryfall_oracle_updated_at"])

    async def test_startup_activates_a_stale_database_before_runtime_is_ready(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = _build_database(root)
            manager = ManagedScryfallData(
                database,
                root / "bulk",
                root / "snapshots",
                root / "games",
                enabled=True,
            )
            runtime_ready = asyncio.Event()
            ready_metadata = []

            async def on_ready(path: Path) -> None:
                ready_metadata.append(manager._read_metadata(path))
                runtime_ready.set()

            def refresh(destination, **_kwargs):
                shutil.copy2(database, destination)
                with closing(sqlite3.connect(destination)) as connection:
                    connection.executemany(
                        "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                        [
                            ("scryfall_oracle_updated_at", "new-oracle"),
                            ("scryfall_rulings_updated_at", "new-rulings"),
                        ],
                    )
                    connection.commit()
                return {}

            try:
                with (
                    patch("server.data.fetch_bulk_manifest", return_value=(self._items(), {})),
                    patch("server.data.refresh_scryfall_database", side_effect=refresh),
                ):
                    await manager.start(on_ready)
                    self.assertFalse(manager.ready)
                    await asyncio.wait_for(runtime_ready.wait(), timeout=2)
                self.assertTrue(manager.ready)
                self.assertFalse(manager.restart_required)
                self.assertEqual("ready", manager.phase)
                self.assertEqual("new-oracle", ready_metadata[0]["scryfall_oracle_updated_at"])
                self.assertFalse(manager.pending_database.exists())
            finally:
                await manager.close()

    async def test_startup_uses_current_database_when_pending_activation_is_locked(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = _build_database(root)
            manager = ManagedScryfallData(
                database,
                root / "bulk",
                root / "snapshots",
                root / "games",
                enabled=False,
            )
            shutil.copy2(database, manager.pending_database)
            ready_paths = []

            async def on_ready(path: Path) -> None:
                ready_paths.append(path)

            with patch.object(
                manager,
                "_activate_pending",
                side_effect=PermissionError(32, "database is in use"),
            ):
                await manager.start(on_ready)

            status = manager.status()
            self.assertTrue(manager.ready)
            self.assertTrue(manager.restart_required)
            self.assertEqual("update_ready", manager.phase)
            self.assertEqual([database], ready_paths)
            self.assertTrue(manager.pending_database.exists())
            self.assertIn("locked by another process", status["last_error"])

    async def test_missing_database_becomes_ready_after_managed_build(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = _build_database(root / "source")
            destination = root / "managed" / "cards.sqlite3"
            manager = ManagedScryfallData(
                destination,
                root / "bulk",
                root / "snapshots",
                root / "games",
                enabled=True,
            )
            ready_paths = []

            async def on_ready(path: Path) -> None:
                ready_paths.append(path)

            manager._on_ready = on_ready

            def refresh(path, **_kwargs):
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, path)
                with closing(sqlite3.connect(path)) as connection:
                    connection.executemany(
                        "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                        [
                            ("scryfall_oracle_updated_at", "new-oracle"),
                            ("scryfall_rulings_updated_at", "new-rulings"),
                        ],
                    )
                    connection.commit()
                return {}

            with (
                patch("server.data.fetch_bulk_manifest", return_value=(self._items(), {})),
                patch("server.data.refresh_scryfall_database", side_effect=refresh),
            ):
                await manager.refresh()
            self.assertTrue(manager.ready)
            self.assertEqual("ready", manager.phase)
            self.assertEqual([destination], ready_paths)

    async def test_activation_retains_only_database_snapshot_referenced_by_game(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = _build_database(root / "active")
            games = root / "games"
            snapshots = root / "snapshots"
            manager = ManagedScryfallData(
                database,
                root / "bulk",
                snapshots,
                games,
                enabled=True,
            )
            with CardDatabase(database) as active:
                active_hash = str(database_fingerprint(active)["metadata_hash"])
            pending_source = _build_database(root / "new")
            shutil.copy2(pending_source, manager.pending_database)
            game = games / "game-one"
            game.mkdir(parents=True)
            (game / "manifest.json").write_text(
                json.dumps({"scryfall": {"metadata_hash": active_hash}}),
                encoding="utf-8",
            )

            manager._activate_pending()

            retained = snapshots / f"{active_hash}.sqlite3"
            self.assertTrue(database.is_file())
            self.assertTrue(retained.is_file())
            self.assertFalse(manager.pending_database.exists())
            shutil.rmtree(game)
            manager._prune_unreferenced_snapshots()
            self.assertFalse(retained.exists())


if __name__ == "__main__":
    unittest.main()


class CodexArtworkTransportTests(unittest.TestCase):
    thread_id = "00000000-0000-4000-8000-000000000001"
    turn_id = "00000000-0000-4000-8000-000000000002"

    def setUp(self):
        from server import codex_artwork_provider as codex

        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.directory = directory
        self.enterContext(patch.object(Path, "home", return_value=directory))
        self.home = directory / ".codex"
        skill = self.home / "skills" / ".system" / "imagegen" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("Native illustration tool", encoding="utf-8")
        (self.home / "config.toml").write_text("[mcp_servers.fixture_cache]\nenabled = true\n", encoding="utf-8")
        binary = directory / "codex.exe"
        binary.touch()
        self.codex = codex
        self.provider = codex.CodexArtworkProvider(codex.CodexArtworkSettings(binary))
        self.enterContext(patch.dict(os.environ, {
            "CODEX_HOME": str(self.home),
            "OPENAI_API_KEY": "never-forward",
            "CODEX_API_KEY": "never-forward",
            "QUORUNE_ARTWORK_OPENAI_API_KEY": "never-forward",
            "QUORUNE_ARTWORK_OPERATOR_TOKEN_FILE": "never-forward",
            "MTG_SYSTEM_REFRESH_TOKEN": "never-forward",
        }))

        def png_chunk(kind, value):
            return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))

        self.png = (
            b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(b"\x00\x15\x45\x78"))
            + png_chunk(b"IEND", b"")
        )

    def image(self, **fields):
        return {
            "method": "item/completed", "params": {
                "threadId": self.thread_id, "turnId": self.turn_id,
                "item": {
                    "type": "imageGeneration", "status": "completed",
                    "result": base64.b64encode(self.png).decode("ascii"), **fields,
                },
            },
        }

    def connection(self, *, events=None, early=(), account="chatgpt", config_overrides=None, kill=False, thread_cwd=None):
        import subprocess

        codex = self.codex
        process = Mock()
        process.stdin = Mock()
        process.wait.side_effect = [subprocess.TimeoutExpired("codex.exe", 2), 0] if kill else None

        def spawn(_args, **kwargs):
            config = {
                "features": {**{name: False for name in codex._DISABLED_FEATURES},
                             "image_generation": True, "code_mode_host": True},
                "mcp_servers": {"fixture_cache": {"enabled": False}},
                "model_provider": "openai", "web_search": "disabled",
                **(config_overrides or {}),
            }
            rows = [
                {"id": 1, "result": {}},
                {"id": 2, "result": {"account": {"type": account}}},
                {"id": 3, "result": {"config": config}},
                {"id": 4, "result": {"data": [{"model": "fixture-image-model", "isDefault": True, "hidden": False}]}},
                {"id": 5, "result": {
                    "thread": {"id": self.thread_id, "ephemeral": False},
                    "model": "fixture-image-model", "modelProvider": "openai",
                    "sandbox": {"type": "readOnly", "networkAccess": False},
                    "approvalPolicy": "never", "cwd": str(thread_cwd or self.directory / "Null Priority Artwork"),
                }},
                *early,
                {"id": 6, "result": {"turn": {"id": self.turn_id}}},
                *([self.image()] if events is None else events),
                {"method": "turn/completed", "params": {
                    "threadId": self.thread_id, "turn": {"id": self.turn_id, "status": "completed"},
                }},
            ]
            process.stdout = BytesIO(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
            return process

        return process, patch.object(codex.subprocess, "Popen", side_effect=spawn)

    @staticmethod
    def sent(process):
        return [json.loads(row.args[0]) for row in process.stdin.write.call_args_list]

    def test_native_codex_reports_a_decline_without_accepting_text_as_an_image(self):
        for text in ("The image tool reported output moderation.",
                     "The requested card fields would reproduce an existing card."):
            with self.subTest(text=text):
                _, launch = self.connection(events=[{
                    "method": "item/completed", "params": {
                        "threadId": self.thread_id, "turnId": self.turn_id,
                        "item": {"type": "agentMessage", "text": text},
                    },
                }])
                with launch, self.assertRaises(self.codex.ArtworkGenerationDeclined):
                    self.provider.edit_full_card(image=self.png, prompt="Edit the synthetic fixture.")

    def test_native_codex_uses_the_completed_structured_item_and_minimal_environment(self):
        unsigned_text = {
            "method": "item/completed", "params": {
                "threadId": self.thread_id, "turnId": self.turn_id,
                "item": {"type": "agentMessage", "text": base64.b64encode(b"text bypass").decode("ascii")},
            },
        }
        process, mock_launch = self.connection(events=[unsigned_text], early=[self.image()])
        with mock_launch as launch:
            self.assertEqual(self.png, self.provider.generate(theme="Blue stone", subject="Fern"))
        flags = launch.call_args.args[0]
        self.assertIn("mcp_servers.fixture_cache.enabled=false", flags)
        self.assertNotIn("mcp_servers={}", flags)
        environment = launch.call_args.kwargs["env"]
        self.assertEqual(str(self.home), environment["CODEX_HOME"])
        self.assertTrue(set(environment).issubset(self.codex._CHILD_ENVIRONMENT | {"CODEX_HOME"}))
        sent = self.sent(process)
        self.assertEqual(["initialize", "initialized", "account/read", "config/read", "model/list", "thread/start", "turn/start"],
                         [row["method"] for row in sent])
        self.assertEqual({"refreshToken": False}, sent[2]["params"])
        project = self.directory / "Null Priority Artwork"
        self.assertEqual(str(project), sent[3]["params"]["cwd"])
        self.assertEqual(str(project), sent[5]["params"]["cwd"])
        self.assertEqual("fixture-image-model", sent[5]["params"]["model"])
        scratch = launch.call_args.kwargs["cwd"]
        self.assertNotEqual(project, scratch)
        self.assertFalse(scratch.exists())
        self.assertEqual([], list(project.iterdir()))
        self.assertEqual(("read-only", "never", False),
                         tuple(sent[5]["params"][key] for key in ("sandbox", "approvalPolicy", "ephemeral")))
        text, skill = sent[-1]["params"]["input"]
        self.assertIn('"subject": "Fern"', text["text"])
        self.assertEqual({"type": "skill", "name": "imagegen",
                          "path": str(self.home / "skills" / ".system" / "imagegen" / "SKILL.md")}, skill)
        process.stdin.close.assert_called_once()
        process.kill.assert_not_called()

    def test_artwork_pairing_directory_keeps_distinct_chats_in_one_empty_project(self):
        from server.app import _codex_artwork_environment

        parent = self.directory / "operator-settings"
        parent.mkdir()
        pairing = parent / "artwork-pairing.txt"
        pairing.write_text("x" * 48, encoding="ascii")
        settings, _ = _codex_artwork_environment({
            "QUORUNE_ARTWORK_PROVIDER": "codex",
            "QUORUNE_ARTWORK_CODEX_BINARY": str(self.provider.settings.binary),
            "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE": str(pairing),
        })
        self.assertEqual(parent, settings.project_parent)
        provider = self.codex.CodexArtworkProvider(settings)
        project = parent / "Null Priority Artwork"
        scratches = []
        turns = []
        for index, thread_id in enumerate((self.thread_id, "00000000-0000-4000-8000-000000000003")):
            self.thread_id = thread_id
            process, launch = self.connection(thread_cwd=project)
            with launch as launched:
                image = provider.generate_full_card(prompt="A complete original card") if index else (
                    provider.generate(theme="Blue stone", subject="Fern")
                )
            self.assertEqual(self.png, image)
            rows = self.sent(process)
            self.assertEqual(str(project), rows[3]["params"]["cwd"])
            self.assertEqual(str(project), rows[5]["params"]["cwd"])
            self.assertNotIn("threadId", rows[5]["params"])
            self.assertEqual(["thread/start", "turn/start"], [row["method"] for row in rows[-2:]])
            turns.append(rows[-1]["params"]["threadId"])
            scratches.append(launched.call_args.kwargs["cwd"])
        self.assertEqual(2, len(set(turns)))
        self.assertEqual(2, len(set(scratches)))
        self.assertTrue(all(not scratch.exists() and not scratch.is_relative_to(project) for scratch in scratches))
        self.assertEqual([], list(project.iterdir()))
        self.assertFalse((parent / "Null Priority Pilots").exists())

    def test_artwork_rejects_a_thread_in_a_different_project(self):
        process, launch = self.connection(thread_cwd=self.directory / "Null Priority Pilots")
        with launch, self.assertRaisesRegex(self.codex.ArtworkGenerationError, "thread safeguards"):
            self.provider.generate(theme="Blue stone", subject="Fern")
        self.assertNotIn("turn/start", [row["method"] for row in self.sent(process)])
        process.stdin.close.assert_called_once()

    def test_native_codex_accepts_only_the_exact_thread_saved_png(self):
        expected = self.home / "generated_images" / self.thread_id / "image.png"
        expected.parent.mkdir(parents=True)
        expected.write_bytes(self.png)
        outside = self.home / "unrelated.png"
        outside.write_bytes(self.png)
        _, launch = self.connection(events=[self.image(result="", savedPath=str(expected))])
        with launch:
            self.assertEqual(self.png, self.provider.generate(theme="Blue stone", subject=""))

        process, launch = self.connection(events=[self.image(result="", savedPath=str(outside))])
        with launch, self.assertRaisesRegex(self.codex.ArtworkGenerationError, "outside its Codex thread"):
            self.provider.generate(theme="Blue stone", subject="")
        process.stdin.close.assert_called_once()

    def test_native_codex_rejects_api_accounts_and_active_connectors_before_starting_a_chat(self):
        for modifications in ({"account": "apiKey"}, {"config_overrides": {
            "mcp_servers": {"managed_connector": {"enabled": True}},
        }}):
            with self.subTest(modifications=modifications):
                process, launch = self.connection(**modifications)
                with launch, self.assertRaises(self.codex.ArtworkGenerationError):
                    self.provider.generate(theme="Blue stone", subject="")
                self.assertNotIn("thread/start", [row["method"] for row in self.sent(process)])
                process.stdin.close.assert_called_once()

    def test_native_codex_rejects_extra_or_unmatched_results_and_unexpected_items(self):
        wrong_turn = self.image()
        wrong_turn["params"]["turnId"] = self.thread_id
        foreign_item = self.image()
        foreign_item["params"]["item"]["type"] = "commandExecution"
        for events in ([wrong_turn], [self.image(), self.image()], [foreign_item], [self.image(result="broken")]):
            with self.subTest(events=len(events)):
                process, launch = self.connection(events=events)
                with launch, self.assertRaises(self.codex.ArtworkGenerationError):
                    self.provider.generate(theme="Blue stone", subject="")
                process.stdin.close.assert_called_once()

    def test_native_codex_stops_only_its_owned_child_when_graceful_exit_times_out(self):
        process, launch = self.connection(kill=True)
        with launch:
            self.assertEqual(self.png, self.provider.generate(theme="Blue stone", subject=""))
        self.assertEqual(2, process.wait.call_count)
        process.kill.assert_called_once()

    def test_native_codex_rejects_oversize_png_and_unsafe_mcp_configuration(self):
        process, launch = self.connection()
        with launch, patch.object(self.codex, "_MAX_ENCODED_IMAGE", 8):
            with self.assertRaisesRegex(self.codex.ArtworkGenerationError, "exceeds"):
                self.provider.generate(theme="Blue stone", subject="")
        process.stdin.close.assert_called_once()

        (self.home / "config.toml").write_text(
            '[mcp_servers."unrepresentable.key"]' + "\nenabled = true\n", encoding="utf-8",
        )
        _, mock_launch = self.connection()
        with mock_launch as launch, self.assertRaisesRegex(self.codex.ArtworkGenerationError, "safely disabled"):
            self.provider.generate(theme="Blue stone", subject="")
        launch.assert_not_called()
