from __future__ import annotations

import asyncio
import base64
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

from quorune.bulk import ScryfallBulkItem
from quorune.card_printing import CardPrinting
from quorune.carddb import CardDatabase, build_card_database
from quorune.record import database_fingerprint
from server.app import ServerSettings, create_app
from server.data import CardImageCache, ManagedScryfallData
from server.deck_artwork_media import MAX_ARTWORK_BYTES
from server.deck_artwork_routes import _MAX_IMPORT_REQUEST
from server.request_body_limit import MAX_HTTP_BODY_BYTES, RequestBodyLimit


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

    def test_missing_printing_can_fall_back_to_the_same_oracle_card(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            catalog = _build_database(root / "catalog")
            app = create_app(ServerSettings(
                card_db=catalog, database=root / "server.sqlite3", game_root=root / "games",
                image_cache=root / "images",
            ))

            def image(url, *, headers, allowed_hosts, timeout, provider):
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

            def download(url, *, headers, allowed_hosts, timeout, provider):
                return _ImageResponse(url.encode())

            with TestClient(app) as client, patch("server.data.open_public_https_get", side_effect=download) as fetch:
                images = "/api/v1/cards/token/image"
                goblin = client.get(images, params={"size": "art_crop", "token_name": "Goblin Token"})
                spirit = client.get(images, params={"size": "art_crop", "token_name": "Spirit"})
                fallback = client.get("/api/v1/cards/ffffffff/image", params={"size": "art_crop", "token_name": "Goblin"})
                exact = client.get("/api/v1/cards/12345678/image", params={"token_name": "Goblin"})
                missing = client.get(images, params={"size": "art_crop", "token_name": "Unknown"})

            for response, source in ((goblin, front), (spirit, back), (fallback, front)):
                self.assertEqual(200, response.status_code, response.text)
                self.assertEqual(source.encode(), response.content)
            self.assertEqual(200, exact.status_code, exact.text)
            self.assertEqual(b"https://cards.scryfall.io/normal/front/test.jpg", exact.content)
            self.assertEqual(404, missing.status_code)
            self.assertEqual(3, fetch.call_count)


class CardImageCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_deck_printings_default_to_english_and_cache_the_explicit_multilingual_view_separately(self):
        import urllib.parse

        oracle = "12345678-1234-1234-1234-1234567890ab"
        english = {"oracle_id": oracle, "id": "00be5512-ec1e-4cdf-9c6c-40867ca36640",
                   "set": "tst", "collector_number": "1", "lang": "en", "finishes": ["nonfoil"]}
        alternate = {**english, "id": "0e80359d-2eed-439a-9b76-ac13d4907116", "lang": "ja"}
        unrelated = {**english, "oracle_id": "00000000-0000-0000-0000-000000000000"}
        requests = []

        def printings(url, *, headers, allowed_hosts, timeout, provider):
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

    async def test_adventure_uses_the_cached_front_image_for_both_faces(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot = _build_database(
                root, layout="adventure", card_faces=[{"name": "Creature"}, {"name": "Adventure"}],
            )
            with CardDatabase(snapshot) as database:
                cache = CardImageCache(root / "images", lambda: (database,))
                with patch("server.data.open_public_https_get", return_value=_ImageResponse(b"front")) as download:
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

            def read(url, *, headers, allowed_hosts, timeout, provider):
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

            def read(url, *, headers, allowed_hosts, timeout, provider):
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

            def urlopen(url, *, headers, allowed_hosts, timeout, provider):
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
            calls = []

            def urlopen(url, *, headers, allowed_hosts, timeout, provider):
                calls.append((url, timeout))
                return _ImageResponse(b"jpeg-bytes")

            try:
                with patch("server.data.open_public_https_get", side_effect=urlopen):
                    first, media_type = await cache.get("12345678", size="normal")
                    second, _ = await cache.get("12345678", size="normal")
                self.assertEqual(first, second)
                self.assertEqual(b"jpeg-bytes", first.read_bytes())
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

            def download(_source, destination):
                started.set()
                if not finish.wait(5):
                    raise TimeoutError("Image cache fixture was not released")
                destination.parent.mkdir(parents=True)
                destination.write_bytes(b"fixture image")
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

                self.assertEqual(b"fixture image", destination.read_bytes())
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

            def retry(_source, destination):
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
                    CardImageCache._printing_page(oracle, 1)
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

    def connection(self, *, events=None, early=(), account="chatgpt", config_overrides=None, kill=False):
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
                {"id": 4, "result": {
                    "thread": {"id": self.thread_id, "ephemeral": False},
                    "model": "gpt-6.2-sol", "modelProvider": "openai",
                    "sandbox": {"type": "readOnly", "networkAccess": False},
                    "approvalPolicy": "never", "cwd": str(kwargs["cwd"]),
                }},
                *early,
                {"id": 5, "result": {"turn": {"id": self.turn_id}}},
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
        self.assertEqual(["initialize", "initialized", "account/read", "config/read", "thread/start", "turn/start"],
                         [row["method"] for row in sent])
        self.assertEqual({"refreshToken": False}, sent[2]["params"])
        self.assertEqual(("read-only", "never", False),
                         tuple(sent[4]["params"][key] for key in ("sandbox", "approvalPolicy", "ephemeral")))
        text, skill = sent[-1]["params"]["input"]
        self.assertIn('"subject": "Fern"', text["text"])
        self.assertEqual({"type": "skill", "name": "imagegen",
                          "path": str(self.home / "skills" / ".system" / "imagegen" / "SKILL.md")}, skill)
        process.stdin.close.assert_called_once()
        process.kill.assert_not_called()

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
