from __future__ import annotations

import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import urllib.error
import zipfile

from fastapi.testclient import TestClient

from common import ROOT  # noqa: F401
from quorune.carddb import CardDatabase
from quorune.mtgjson_precons import (
    MtgjsonPreconError,
    build_scryfall_id_index,
    import_precons_from_zip,
    is_commander_precon_type,
    load_precon_cache,
    parse_deck_list_payload,
    parse_mtgjson_deck_payload,
    refresh_mtgjson_precons,
    resolve_precon_cards,
    save_precon_cache,
    validate_deck_file_name,
    validate_mtgjson_url,
)
from server.app import ServerSettings, create_app
from server.precon_catalog import PreconCatalog


def _create_mini_scryfall_db(path: Path) -> CardDatabase:
    """Create a tiny isolated Scryfall-schema SQLite catalog for hermetic tests."""
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE cards (
            oracle_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            normalized_name TEXT NOT NULL,
            mana_cost TEXT NOT NULL,
            mana_value REAL NOT NULL,
            type_line TEXT NOT NULL,
            oracle_text TEXT NOT NULL,
            power TEXT,
            toughness TEXT,
            loyalty TEXT,
            defense TEXT,
            colors_json TEXT NOT NULL,
            color_identity_json TEXT NOT NULL,
            keywords_json TEXT NOT NULL,
            produced_mana_json TEXT NOT NULL,
            layout TEXT NOT NULL,
            released_at TEXT NOT NULL,
            legalities_json TEXT NOT NULL,
            faces_json TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );
        CREATE TABLE aliases (
            normalized_alias TEXT NOT NULL,
            alias TEXT NOT NULL,
            oracle_id TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (normalized_alias, oracle_id)
        );
        CREATE TABLE rulings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            oracle_id TEXT NOT NULL,
            published_at TEXT NOT NULL,
            source TEXT NOT NULL,
            comment TEXT NOT NULL
        );
        CREATE TABLE card_images (
            oracle_id TEXT NOT NULL,
            face_index INTEGER NOT NULL DEFAULT 0,
            small_uri TEXT,
            normal_uri TEXT,
            large_uri TEXT,
            png_uri TEXT,
            art_crop_uri TEXT,
            PRIMARY KEY (oracle_id, face_index)
        );
        """
    )
    conn.executemany(
        "INSERT INTO metadata(key, value) VALUES (?, ?)",
        [
            ("schema_version", "1"),
            ("oracle_source_sha256", "a" * 64),
            ("rulings_source_sha256", "b" * 64),
            ("scryfall_oracle_updated_at", "2026-12-01T00:00:00Z"),
            ("scryfall_rulings_updated_at", "2026-12-01T00:00:00Z"),
        ],
    )

    def add_card(
        oracle_id: str,
        printing_id: str,
        name: str,
        normalized: str,
        mana_cost: str,
        mv: float,
        type_line: str,
        oracle_text: str,
        colors: list[str],
        identity: list[str],
        *,
        layout: str = "normal",
        power: str | None = None,
        toughness: str | None = None,
        produced_mana: list[str] | None = None,
    ) -> None:
        raw = json.dumps({"id": printing_id, "oracle_id": oracle_id, "name": name})
        conn.execute(
            """
            INSERT INTO cards VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, '[]', ?, ?, '2024-01-01', ?, '[]', ?)
            """,
            (
                oracle_id,
                name,
                normalized,
                mana_cost,
                mv,
                type_line,
                oracle_text,
                power,
                toughness,
                json.dumps(colors),
                json.dumps(identity),
                json.dumps(produced_mana or []),
                layout,
                json.dumps({"commander": "legal"}),
                raw,
            ),
        )
        conn.execute(
            "INSERT INTO aliases(normalized_alias, alias, oracle_id, priority) VALUES (?, ?, ?, 10)",
            (normalized, name, oracle_id),
        )

    add_card(
        "11111111-1111-1111-1111-111111111111",
        "aaaa1111-1111-1111-1111-111111111111",
        "Partner One",
        "partner one",
        "{2}{U}",
        3.0,
        "Legendary Creature — Human Wizard",
        "Partner",
        ["U"],
        ["U"],
        power="2",
        toughness="2",
    )
    add_card(
        "22222222-2222-2222-2222-222222222222",
        "aaaa2222-2222-2222-2222-222222222222",
        "Background One",
        "background one",
        "{1}{G}",
        2.0,
        "Legendary Enchantment — Background",
        "",
        ["G"],
        ["G"],
    )
    add_card(
        "33333333-3333-3333-3333-333333333333",
        "aaaa3333-3333-3333-3333-333333333333",
        "Island",
        "island",
        "",
        0.0,
        "Basic Land — Island",
        "{T}: Add {U}.",
        [],
        ["U"],
        produced_mana=["U"],
    )
    add_card(
        "44444444-4444-4444-4444-444444444444",
        "aaaa4444-4444-4444-4444-444444444444",
        "Forest",
        "forest",
        "",
        0.0,
        "Basic Land — Forest",
        "{T}: Add {G}.",
        [],
        ["G"],
        produced_mana=["G"],
    )
    add_card(
        "55555555-5555-5555-5555-555555555555",
        "aaaa5555-5555-5555-5555-555555555555",
        "Wastes",
        "wastes",
        "",
        0.0,
        "Basic Land",
        "{T}: Add {C}.",
        [],
        [],
        produced_mana=["C"],
    )
    add_card(
        "66666666-6666-6666-6666-666666666666",
        "aaaa6666-6666-6666-6666-666666666666",
        "Colorless Construct",
        "colorless construct",
        "{2}",
        2.0,
        "Legendary Artifact Creature — Construct",
        "",
        [],
        [],
        power="2",
        toughness="2",
    )
    add_card(
        "77777777-7777-7777-7777-777777777777",
        "aaaa7777-7777-7777-7777-777777777777",
        "Goblin",
        "goblin",
        "",
        0.0,
        "Token Creature — Goblin",
        "",
        ["R"],
        ["R"],
        layout="token",
        power="1",
        toughness="1",
    )
    add_card(
        "88888888-8888-8888-8888-888888888888",
        "aaaa8888-8888-8888-8888-888888888888",
        "Unsupported Relic",
        "unsupported relic",
        "{3}",
        3.0,
        "Artifact",
        "Whenever you dance on the ceiling during a solar eclipse, flip seventeen coins and rearrange the table.",
        [],
        [],
    )
    conn.commit()
    conn.close()
    return CardDatabase(path)


def _sample_partner_deck_payload() -> dict:
    return {
        "meta": {"version": "5.2.2+20261201"},
        "data": {
            "name": "Simic Partners Precon",
            "code": "CMM",
            "releaseDate": "2023-08-04",
            "type": "Commander Deck",
            "commander": [
                {
                    "name": "Wrong Display Name",
                    "count": 1,
                    "colorIdentity": ["U"],
                    "setCode": "CMM",
                    "number": "10",
                    "identifiers": {
                        "scryfallOracleId": "11111111-1111-1111-1111-111111111111",
                        "scryfallId": "99999999-9999-9999-9999-999999999999",
                    },
                },
                {
                    "name": "Alias Only Background",
                    "count": 1,
                    "colorIdentity": ["G"],
                    "setCode": "CMM",
                    "number": "11",
                    "identifiers": {
                        "scryfallId": "aaaa2222-2222-2222-2222-222222222222",
                    },
                },
            ],
            "mainBoard": [
                {
                    "name": "Island",
                    "count": 50,
                    "colorIdentity": ["U"],
                    "setCode": "CMM",
                    "number": "401",
                    "identifiers": {},
                },
                {
                    "name": "Forest",
                    "count": 48,
                    "colorIdentity": ["G"],
                    "setCode": "CMM",
                    "number": "402",
                    "identifiers": {},
                },
            ],
            "tokens": [
                {
                    "name": "Goblin",
                    "count": 2,
                    "colorIdentity": ["R"],
                    "setCode": "TCMM",
                    "number": "1",
                    "identifiers": {
                        "scryfallOracleId": "77777777-7777-7777-7777-777777777777",
                    },
                }
            ],
        },
    }


def _sample_colorless_deck_payload() -> dict:
    return {
        "meta": {"version": "5.2.2+20261201"},
        "data": {
            "name": "Construct Legion",
            "code": "BRO",
            "releaseDate": "2022-11-18",
            "type": "Starter Commander Deck",
            "commander": [
                {
                    "name": "Colorless Construct",
                    "count": 1,
                    "colorIdentity": [],
                    "setCode": "BRO",
                    "number": "1",
                    "identifiers": {
                        "scryfallOracleId": "66666666-6666-6666-6666-666666666666",
                    },
                }
            ],
            "mainBoard": [
                {
                    "name": "Wastes",
                    "count": 99,
                    "colorIdentity": [],
                    "setCode": "BRO",
                    "number": "200",
                    "identifiers": {
                        "scryfallOracleId": "55555555-5555-5555-5555-555555555555",
                    },
                }
            ],
        },
    }


def _sample_unsupported_deck_payload() -> dict:
    return {
        "meta": {"version": "5.2.2+20261201"},
        "data": {
            "name": "Unsupported Relic Precon",
            "code": "TST",
            "releaseDate": "2024-01-10",
            "type": "Commander Deck",
            "commander": [
                {
                    "name": "Colorless Construct",
                    "count": 1,
                    "colorIdentity": [],
                    "identifiers": {
                        "scryfallOracleId": "66666666-6666-6666-6666-666666666666",
                    },
                }
            ],
            "mainBoard": [
                {
                    "name": "Unsupported Relic",
                    "count": 1,
                    "colorIdentity": [],
                    "identifiers": {
                        "scryfallOracleId": "88888888-8888-8888-8888-888888888888",
                    },
                },
                {
                    "name": "Wastes",
                    "count": 98,
                    "colorIdentity": [],
                    "identifiers": {
                        "scryfallOracleId": "55555555-5555-5555-5555-555555555555",
                    },
                },
            ],
        },
    }


def _sample_unresolved_deck_payload() -> dict:
    return {
        "meta": {"version": "5.2.2+20261201"},
        "data": {
            "name": "Missing Card Precon",
            "code": "MH3",
            "releaseDate": "2024-06-14",
            "type": "Commander Deck",
            "commander": [
                {
                    "name": "Colorless Construct",
                    "count": 1,
                    "colorIdentity": [],
                    "identifiers": {
                        "scryfallOracleId": "66666666-6666-6666-6666-666666666666",
                    },
                }
            ],
            "mainBoard": [
                {
                    "name": "Nonexistent Synthetic Card",
                    "count": 99,
                    "colorIdentity": [],
                    "identifiers": {},
                }
            ],
        },
    }


class _FakeResponse:
    def __init__(self, body: bytes, final_url: str) -> None:
        self._stream = io.BytesIO(body)
        self._final_url = final_url
        self.headers = {"Content-Length": str(len(body))}

    def geturl(self) -> str:
        return self._final_url

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False


class MtgjsonPreconImporterTests(unittest.TestCase):
    def test_host_allowlist_and_filename_validation(self) -> None:
        self.assertEqual(
            "https://mtgjson.com/api/v5/DeckList.json",
            validate_mtgjson_url("https://mtgjson.com/api/v5/DeckList.json"),
        )
        for bad_url in (
            "http://mtgjson.com/api/v5/DeckList.json",
            "https://evil.com/api/v5/DeckList.json",
            "https://evil.mtgjson.com/api/v5/DeckList.json",
            "https://user:pass@mtgjson.com/api/v5/DeckList.json",
            "https://mtgjson.com:8443/api/v5/DeckList.json",
            "file:///etc/passwd",
        ):
            with self.assertRaises(MtgjsonPreconError, msg=bad_url):
                validate_mtgjson_url(bad_url)

        self.assertEqual("SimicPartners_CMM", validate_deck_file_name("SimicPartners_CMM"))
        for bad_name in ("../escape", "a/b", "a\\b", "", "..", "bad name with spaces"):
            with self.assertRaises(MtgjsonPreconError, msg=bad_name):
                validate_deck_file_name(bad_name)

    def test_commander_type_filtering(self) -> None:
        self.assertTrue(is_commander_precon_type("Commander Deck"))
        self.assertTrue(is_commander_precon_type("Starter Commander Deck"))
        self.assertFalse(is_commander_precon_type("Brawl Deck"))
        self.assertFalse(is_commander_precon_type("Commander Brawl"))
        self.assertFalse(is_commander_precon_type("Modern Event Deck"))
        self.assertFalse(is_commander_precon_type("Standard Challenger Deck"))

        summaries, version = parse_deck_list_payload(
            {
                "meta": {"version": "5.2.2"},
                "data": [
                    {"fileName": "KeepMe", "name": "Keep Me", "code": "CMM", "releaseDate": "2023-08-04", "type": "Commander Deck"},
                    {"fileName": "SkipBrawl", "name": "Skip Brawl", "code": "ELD", "releaseDate": "2019-10-04", "type": "Brawl Deck"},
                    {"fileName": "SkipModern", "name": "Skip Modern", "code": "MD1", "releaseDate": "2014-05-30", "type": "Modern Event Deck"},
                ],
            }
        )
        self.assertEqual("5.2.2", version)
        self.assertEqual(["KeepMe"], [item.file_name for item in summaries])

    def test_resolution_priority_and_token_and_partner_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = _create_mini_scryfall_db(Path(tmp) / "scryfall.sqlite3")
            try:
                precon = parse_mtgjson_deck_payload(
                    _sample_partner_deck_payload(),
                    file_name="SimicPartners_CMM",
                    source_url="https://mtgjson.com/api/v5/decks/SimicPartners_CMM.json",
                )
                assert precon is not None
                resolved = resolve_precon_cards(precon, db, scryfall_id_index=build_scryfall_id_index(db))
                self.assertTrue(resolved.fully_resolved)
                self.assertEqual(["Partner One", "Background One"], resolved.deck.commanders)
                self.assertEqual(("U", "G"), resolved.color_identity)
                self.assertEqual(1, resolved.resolution_methods["scryfall_id"])
                self.assertEqual(2, resolved.resolution_methods["scryfall_oracle_id"])  # commander + token
                self.assertEqual(2, resolved.resolution_methods["normalized_name"])  # Island + Forest
                self.assertEqual(0, resolved.resolution_methods["unresolved"])
                tokens = [entry for entry in resolved.deck.entries if entry.board == "tokens"]
                self.assertEqual(1, len(tokens))
                self.assertEqual("77777777-7777-7777-7777-777777777777", tokens[0].token_oracle_id)
                self.assertEqual("mtgjson", resolved.deck.metadata["precon_source"]["provider"])
            finally:
                db.close()

    def test_refresh_rejects_redirect_outside_mtgjson(self) -> None:
        def redirecting_open(request, timeout=0):  # noqa: ARG001
            return _FakeResponse(b"{}", "https://evil.example/DeckList.json")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(MtgjsonPreconError):
                refresh_mtgjson_precons(tmp, urlopen=redirecting_open)

    def test_refresh_per_deck_and_zip_import_and_cache_roundtrip(self) -> None:
        deck_list = {
            "meta": {"version": "5.2.2"},
            "data": [
                {
                    "fileName": "SimicPartners_CMM",
                    "name": "Simic Partners Precon",
                    "code": "CMM",
                    "releaseDate": "2023-08-04",
                    "type": "Commander Deck",
                },
                {
                    "fileName": "IgnoredModern",
                    "name": "Ignored Modern",
                    "code": "MD1",
                    "releaseDate": "2014-05-30",
                    "type": "Modern Event Deck",
                },
            ],
        }
        deck_body = json.dumps(_sample_partner_deck_payload()).encode("utf-8")
        index_body = json.dumps(deck_list).encode("utf-8")

        def fake_urlopen(request, timeout=0):  # noqa: ARG001
            if request.full_url.endswith("/DeckList.json"):
                return _FakeResponse(index_body, request.full_url)
            if request.full_url.endswith("/decks/SimicPartners_CMM.json"):
                return _FakeResponse(deck_body, request.full_url)
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "precons"
            result = refresh_mtgjson_precons(cache_dir, urlopen=fake_urlopen)
            self.assertEqual(1, result["count"])
            loaded = load_precon_cache(cache_dir)
            self.assertEqual(1, len(loaded))
            self.assertEqual("simicpartners_cmm", loaded[0].precon_id)

            zip_path = Path(tmp) / "AllDeckFiles.zip"
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("ConstructLegion_BRO.json", json.dumps(_sample_colorless_deck_payload()))
                archive.writestr(
                    "IgnoredBrawl.json",
                    json.dumps({"data": {"name": "Nope", "type": "Brawl Deck", "mainBoard": []}}),
                )
            from_zip = import_precons_from_zip(zip_path)
            self.assertEqual(["constructlegion_bro"], [item.precon_id for item in from_zip])


class PreconApiAndPlayTests(unittest.TestCase):
    def _build_client(self, tmp_path: Path) -> tuple[TestClient, Path]:
        db_path = tmp_path / "scryfall.sqlite3"
        _create_mini_scryfall_db(db_path).close()
        precon_cache = tmp_path / "precons"
        partner = parse_mtgjson_deck_payload(
            _sample_partner_deck_payload(),
            file_name="SimicPartners_CMM",
            source_url="https://mtgjson.com/api/v5/decks/SimicPartners_CMM.json",
        )
        colorless = parse_mtgjson_deck_payload(
            _sample_colorless_deck_payload(),
            file_name="ConstructLegion_BRO",
            source_url="https://mtgjson.com/api/v5/decks/ConstructLegion_BRO.json",
        )
        unresolved = parse_mtgjson_deck_payload(
            _sample_unresolved_deck_payload(),
            file_name="MissingCard_MH3",
            source_url="https://mtgjson.com/api/v5/decks/MissingCard_MH3.json",
        )
        unsupported = parse_mtgjson_deck_payload(
            _sample_unsupported_deck_payload(),
            file_name="UnsupportedRelic_TST",
            source_url="https://mtgjson.com/api/v5/decks/UnsupportedRelic_TST.json",
        )
        save_precon_cache(
            precon_cache,
            [p for p in (partner, colorless, unresolved, unsupported) if p is not None],
            meta_version="5.2.2",
        )
        settings = ServerSettings(
            card_db=db_path,
            database=tmp_path / "server.sqlite3",
            game_root=tmp_path / "games",
            bulk_dir=tmp_path / "bulk",
            card_snapshot_dir=tmp_path / "snapshots",
            image_cache=tmp_path / "images",
            static_dir=tmp_path / "dist",
            auto_update_cards=False,
            precon_cache=precon_cache,
        )
        app = create_app(settings)
        return TestClient(app), precon_cache

    def _sign_in(self, client: TestClient, display_name: str = "Alice") -> dict[str, str]:
        resp = client.post("/api/v1/guests", json={"display_name": display_name})
        self.assertEqual(201, resp.status_code, resp.text)
        data = resp.json()
        return {
            "Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"],
        }

    def test_list_filter_detail_immutable_and_copy_ownership(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._build_client(Path(tmp))
            with client:
                all_resp = client.get("/api/v1/precons", params={"facets": "true"})
                self.assertEqual(200, all_resp.status_code)
                body = all_resp.json()
                self.assertEqual(4, body["total"])
                self.assertEqual(["BRO", "CMM", "MH3", "TST"], body["facets"]["sets"])
                self.assertEqual([2024, 2023, 2022], body["facets"]["years"])

                by_color = client.get("/api/v1/precons", params={"colors": "U,G"}).json()
                self.assertEqual(["simicpartners_cmm"], [p["id"] for p in by_color["precons"]])

                colorless = client.get("/api/v1/precons", params={"colors": "C"}).json()
                self.assertEqual(
                    {"constructlegion_bro", "missingcard_mh3", "unsupportedrelic_tst"},
                    {p["id"] for p in colorless["precons"]},
                )

                by_year = client.get("/api/v1/precons", params={"year": 2022}).json()
                self.assertEqual(["constructlegion_bro"], [p["id"] for p in by_year["precons"]])

                by_query = client.get("/api/v1/precons", params={"query": "Partner One"}).json()
                self.assertEqual(["simicpartners_cmm"], [p["id"] for p in by_query["precons"]])

                unresolved_only = client.get("/api/v1/precons", params={"readiness": "unresolved"}).json()
                self.assertEqual(["missingcard_mh3"], [p["id"] for p in unresolved_only["precons"]])

                detail = client.get("/api/v1/precons/missingcard_mh3")
                self.assertEqual(200, detail.status_code)
                d = detail.json()
                self.assertTrue(d["immutable"])
                self.assertEqual("unresolved", d["readiness"]["status"])
                self.assertFalse(d["readiness"]["programs_ready"])
                self.assertFalse(d["readiness"]["playable"])
                self.assertEqual("Nonexistent Synthetic Card", d["unresolved_cards"][0]["name"])

                # Immutable guard: canonical precons cannot be mutated via HTTP.
                for method in (client.put, client.patch, client.delete):
                    self.assertEqual(405, method("/api/v1/precons/simicpartners_cmm").status_code)

                # Copy requires auth/CSRF and creates a personal editable clone with provenance.
                unauth = client.post("/api/v1/precons/simicpartners_cmm/copy")
                self.assertIn(unauth.status_code, (401, 403))

                headers_alice = self._sign_in(client, "Alice")
                copy_resp = client.post(
                    "/api/v1/precons/simicpartners_cmm/copy",
                    json={"name": "My Simic Brew"},
                    headers=headers_alice,
                )
                self.assertEqual(201, copy_resp.status_code, copy_resp.text)
                copied = copy_resp.json()["deck"]
                self.assertEqual("My Simic Brew", copied["name"])
                self.assertEqual("mtgjson", copied["precon_source"]["provider"])
                self.assertEqual("simicpartners_cmm", copied["precon_source"]["precon_id"])

                # Canonical precon remains completely untouched.
                canonical = client.get("/api/v1/precons/simicpartners_cmm").json()
                self.assertEqual("Simic Partners Precon", canonical["name"])

                # Another guest cannot access Alice's forked deck.
                bob_client = TestClient(client.app)
                bob_headers = self._sign_in(bob_client, "Bob")
                self.assertEqual(404, bob_client.get(f"/api/v1/me/decks/{copied['id']}", headers=bob_headers).status_code)

    def test_direct_play_respects_admission_and_does_not_pollute_library(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._build_client(Path(tmp))
            with client:
                headers = self._sign_in(client, "Alice")
                room_resp = client.post("/api/v1/rooms", json={"visibility": "invite"}, headers=headers)
                self.assertEqual(201, room_resp.status_code, room_resp.text)
                room_id = room_resp.json()["room"]["room_id"]

                # Reject mutually-exclusive source fields.
                bad_combo = client.put(
                    f"/api/v1/rooms/{room_id}/deck",
                    json={"name": "Combo", "precon_id": "simicpartners_cmm", "saved_deck_id": "0" * 32},
                    headers=headers,
                )
                self.assertEqual(422, bad_combo.status_code)

                # Unresolved precon fails closed.
                unresolved_play = client.put(
                    f"/api/v1/rooms/{room_id}/deck",
                    json={"name": "Missing Card Precon", "precon_id": "missingcard_mh3"},
                    headers=headers,
                )
                self.assertEqual(422, unresolved_play.status_code)

                # Fully-resolved precon with unsupported rules text is honestly NOT marked ready.
                unsupported_detail = client.get("/api/v1/precons/unsupportedrelic_tst").json()
                self.assertIn(unsupported_detail["readiness"]["status"], ("partial", "unsupported"))
                self.assertFalse(unsupported_detail["readiness"]["programs_ready"])

                unsupported_play = client.put(
                    f"/api/v1/rooms/{room_id}/deck",
                    json={"name": "Unsupported Relic Precon", "precon_id": "unsupportedrelic_tst"},
                    headers=headers,
                )
                self.assertEqual(200, unsupported_play.status_code, unsupported_play.text)
                self.assertFalse(unsupported_play.json()["preflight"]["programs_ready"])
                room_after_unsupported = client.get(f"/api/v1/rooms/{room_id}", headers=headers).json()["room"]
                mine_unsupported = next(seat for seat in room_after_unsupported["seats"] if seat["mine"])
                self.assertFalse(mine_unsupported["ready"])

                # Truly ready precon passes admission honestly.
                ready_play = client.put(
                    f"/api/v1/rooms/{room_id}/deck",
                    json={"name": "Construct Legion", "precon_id": "constructlegion_bro"},
                    headers=headers,
                )
                self.assertEqual(200, ready_play.status_code, ready_play.text)
                self.assertTrue(ready_play.json()["preflight"]["programs_ready"])
                room_after_ready = client.get(f"/api/v1/rooms/{room_id}", headers=headers).json()["room"]
                mine_ready = next(seat for seat in room_after_ready["seats"] if seat["mine"])
                self.assertTrue(mine_ready["ready"])
                self.assertTrue(mine_ready["deck"]["precon"])
                self.assertEqual(404, client.get(f"/api/v1/rooms/{room_id}/deck", headers=headers).status_code)

                # Direct precon play must NOT pollute the player's personal Saved decks list.
                saved_list = client.get("/api/v1/me/decks", headers=headers).json()["decks"]
                self.assertEqual([], saved_list)

    def test_commander_art_emitted_from_catalog_for_single_and_partner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "scryfall.sqlite3"
            db = _create_mini_scryfall_db(db_path)
            precon_cache = Path(tmp) / "precons"
            partner = parse_mtgjson_deck_payload(
                _sample_partner_deck_payload(),
                file_name="SimicPartners_CMM",
                source_url="https://mtgjson.com/api/v5/decks/SimicPartners_CMM.json",
            )
            colorless = parse_mtgjson_deck_payload(
                _sample_colorless_deck_payload(),
                file_name="ConstructLegion_BRO",
                source_url="https://mtgjson.com/api/v5/decks/ConstructLegion_BRO.json",
            )
            assert partner is not None and colorless is not None
            save_precon_cache(precon_cache, [partner, colorless], meta_version="5.2.2")
            try:
                catalog = PreconCatalog(precon_cache, db)
                listed = catalog.list_precons()["precons"]
                by_id = {row["id"]: row for row in listed}

                partner_art = by_id["simicpartners_cmm"]["commander_art"]
                self.assertEqual(2, len(partner_art))
                self.assertEqual("Partner One", partner_art[0]["name"])
                self.assertEqual("11111111", partner_art[0]["cid"])
                self.assertEqual("Background One", partner_art[1]["name"])
                self.assertEqual("22222222", partner_art[1]["cid"])

                single_art = by_id["constructlegion_bro"]["commander_art"]
                self.assertEqual(1, len(single_art))
                self.assertEqual("Colorless Construct", single_art[0]["name"])
                self.assertEqual("66666666", single_art[0]["cid"])

                detail_art = catalog.precon_detail("simicpartners_cmm")["commander_art"]
                self.assertEqual(partner_art, detail_art)
            finally:
                db.close()

    def test_exact_token_printings_preserved_and_count_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, precon_cache = self._build_client(Path(tmp))
            payload = _sample_partner_deck_payload()
            payload["data"]["tokens"] = [
                {
                    "name": "Goblin",
                    "count": 0,  # Boxed count of 0 must not fail parsing or validity.
                    "colorIdentity": ["R"],
                    "setCode": "TCMM",
                    "number": "1",
                    "isFoil": True,
                    "identifiers": {
                        "scryfallId": "aaaa1111-2222-3333-4444-555555555555",
                        "scryfallOracleId": "77777777-7777-7777-7777-777777777777",
                    },
                },
                {
                    # Duplicate reference to the same exact token printing should deduplicate.
                    "name": "Goblin",
                    "count": 99,
                    "colorIdentity": ["R"],
                    "setCode": "TCMM",
                    "number": "1",
                    "isFoil": True,
                    "identifiers": {
                        "scryfallId": "aaaa1111-2222-3333-4444-555555555555",
                        "scryfallOracleId": "77777777-7777-7777-7777-777777777777",
                    },
                },
                {
                    # Different printing of a token missing from compact SQLite must still keep
                    # exact printing coordinates and MTGJSON scryfallOracleId without blocking play.
                    "name": "Missing Box Token",
                    "colorIdentity": ["C"],
                    "setCode": "TCMM",
                    "number": "99",
                    "identifiers": {
                        "scryfallId": "bbbb1111-2222-3333-4444-555555555555",
                        "scryfallOracleId": "99999999-9999-9999-9999-999999999999",
                    },
                },
            ]
            updated = parse_mtgjson_deck_payload(
                payload,
                file_name="SimicPartners_CMM",
                source_url="https://mtgjson.com/api/v5/decks/SimicPartners_CMM.json",
            )
            assert updated is not None
            save_precon_cache(precon_cache, [updated], meta_version="5.2.2")

            with client:
                detail = client.get("/api/v1/precons/simicpartners_cmm")
                self.assertEqual(200, detail.status_code, detail.text)
                body = detail.json()
                self.assertEqual(2, body["token_count"])
                self.assertEqual(0, body["readiness"]["catalog_unresolved_count"])
                self.assertTrue(body["readiness"]["format_valid"])

                token_rows = [e for e in body["entries"] if e["board"] == "tokens"]
                self.assertEqual(2, len(token_rows))
                self.assertTrue(all(e["quantity"] == 1 for e in token_rows))

                goblin = next(e for e in token_rows if e["name"] == "Goblin")
                self.assertEqual("aaaa1111-2222-3333-4444-555555555555", goblin["printing"]["scryfall_id"])
                self.assertEqual("tcmm", goblin["printing"]["set_code"])
                self.assertEqual("1", goblin["printing"]["collector_number"])
                self.assertEqual("foil", goblin["printing"]["finish"])
                self.assertEqual("77777777-7777-7777-7777-777777777777", goblin["token_oracle_id"])

                missing = next(e for e in token_rows if e["name"] == "Missing Box Token")
                self.assertEqual("bbbb1111-2222-3333-4444-555555555555", missing["printing"]["scryfall_id"])
                self.assertEqual("99999999-9999-9999-9999-999999999999", missing["token_oracle_id"])

                # Direct-play copy retains exact token printing metadata.
                direct_deck = client.app.state.runtime.precons.deck_for_play("simicpartners_cmm")
                direct_tokens = {e.name: e for e in direct_deck.entries if e.board == "tokens"}
                self.assertEqual("aaaa1111-2222-3333-4444-555555555555", direct_tokens["Goblin"].printing.scryfall_id)
                self.assertEqual("77777777-7777-7777-7777-777777777777", direct_tokens["Goblin"].token_oracle_id)
                self.assertEqual(1, direct_tokens["Goblin"].quantity)

                # Save-as-My-Deck fork preserves exact token printing metadata AND provenance name.
                headers = self._sign_in(client, "Alice")
                copy_resp = client.post(
                    "/api/v1/precons/simicpartners_cmm/copy",
                    json={"name": "Forked Token Test"},
                    headers=headers,
                )
                self.assertEqual(201, copy_resp.status_code, copy_resp.text)
                copied = copy_resp.json()["deck"]
                self.assertEqual("Simic Partners Precon", copied["precon_source"]["name"])
                self.assertEqual("CMM", copied["precon_source"]["code"])

                saved_detail = client.get(
                    f"/api/v1/me/decks/{copied['id']}",
                    params={"workspace": "true"},
                    headers=headers,
                )
                self.assertEqual(200, saved_detail.status_code, saved_detail.text)
                saved_body = saved_detail.json()
                self.assertEqual("Simic Partners Precon", saved_body["summary"]["precon_source"]["name"])
                saved_tokens = {e["name"]: e for e in saved_body["deck"]["entries"] if e["board"] == "tokens"}
                self.assertEqual(
                    "aaaa1111-2222-3333-4444-555555555555",
                    saved_tokens["Goblin"]["printing"]["scryfall_id"],
                )
                self.assertEqual("77777777-7777-7777-7777-777777777777", saved_tokens["Goblin"]["token_oracle_id"])
                self.assertEqual(
                    "bbbb1111-2222-3333-4444-555555555555",
                    saved_tokens["Missing Box Token"]["printing"]["scryfall_id"],
                )
                self.assertEqual(
                    "99999999-9999-9999-9999-999999999999",
                    saved_tokens["Missing Box Token"]["token_oracle_id"],
                )


class DeckClauseAuditTests(unittest.TestCase):
    def test_playable_and_owner_review_rows_stay_out_of_saved_and_appended_work(self):
        from scripts.deck_priority import merge_snapshot

        blocked = dict(disposition="blocked", preflight="partial")
        snapshot = [
            dict(oracle_id="ready", status="fully_playable", deck_priority=4),
            dict(oracle_id="native", status="candidate", deck_priority=3, review=dict(disposition="review_owner")),
            dict(oracle_id="strict", status="candidate", deck_priority=2,
                 review=dict(blocked, preflight="fully_playable", failures=["strict_binding"])),
            dict(oracle_id="gap", status="candidate", deck_priority=1, review=blocked),
            dict(oracle_id="error", status="candidate", deck_priority=1, blockers=["assessment_error"],
                 review=dict(disposition="blocked", failures=["assessment_error"], error="private")),
        ]
        ranked = [dict(oracle_id=r["oracle_id"], rank=i) for i, r in enumerate(snapshot, 1)]
        ranked.extend([dict(oracle_id="raw", status="fully_playable", rank=6),
                       dict(oracle_id="old", status="baseline_ready", rank=7),
                       dict(oracle_id="owner", review=dict(disposition="review_owner"), rank=8),
                       dict(oracle_id="raw", rank=9), dict(oracle_id="other", rank=10)])
        result = list(merge_snapshot(snapshot, ranked))
        self.assertEqual(["gap", "error", "other"], [r["oracle_id"] for r in result])
        self.assertEqual(["assessment_error"], result[1]["review"]["failures"])
        self.assertNotIn("private", json.dumps(result))

    def test_deck_first_full_audit_preserves_review_findings(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scripts.deck_priority import deck_first

        issues = {
            "ready": dict(status="candidate", review=dict(disposition="blocked", preflight="fully_playable")),
            "owner": dict(status="candidate", review=dict(disposition="review_owner")),
            "gap": dict(status="candidate", review=dict(disposition="blocked", preflight="partial")),
        }
        counts = {"ready": 4, "owner": 3, "clear": 2, "gap": 1}
        ranked = [dict(oracle_id=oid, rank=i) for i, oid in enumerate(counts, 1)]
        with patch("quorune.carddb.CardDatabase") as catalog, patch(
            "quorune.rules.capabilities.load_default_capability_registry"
        ), patch("scripts.deck_priority.demand", return_value=counts), patch(
            "scripts.deck_priority.screen_cards", return_value=issues
        ):
            db = catalog.return_value.__enter__.return_value
            db.by_oracle_id.return_value = SimpleNamespace(legalities={"commander": "legal"})
            work = list(deck_first(None, None, ranked))
            audit = list(deck_first(None, None, ranked, all_cards=True))
        self.assertEqual(["gap"], [r["oracle_id"] for r in work])
        self.assertEqual(["ready", "owner", "gap"], [r["oracle_id"] for r in audit])

    def test_live_demand_uses_definitions_including_green_and_supplemental_cards(self):
        from types import SimpleNamespace
        from scripts.deck_priority import demand

        class Catalog:
            @staticmethod
            def lookup(name, *, fuzzy):
                if fuzzy:
                    raise AssertionError("Cannot approximate a saved card")
                return SimpleNamespace(oracle_id={"One": "one", "Two": "two"}[name])

        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / "store.sqlite"
            with sqlite3.connect(store) as db:
                db.execute("create table decks(definition_json,preflight_json,library_removed_at)")
                active = dict(name="private", entries=[
                    dict(name="One", board="mainboard", quantity=4),
                    dict(name="One", board="sideboard"), dict(name="Two", board="maybeboard")])
                cached = dict(cards=[dict(oracle_id="stale", status="fully_playable")])
                for removed in (None, "yesterday"):
                    db.execute("insert into decks values (?,?,?)",
                               (json.dumps(active), json.dumps(cached), removed))
            db.close()
            original = store.read_bytes()
            self.assertEqual({"one": 1, "two": 1}, demand(store, Catalog()))
            self.assertEqual({"one": 2, "two": 2}, demand(store, Catalog(), include_removed=True))
            self.assertEqual(original, store.read_bytes())

    def test_second_clause_needs_its_own_binding_even_if_the_first_is_trusted(self):
        from dataclasses import dataclass
        from types import SimpleNamespace as Row
        from scripts.deck_clause_audit import clause_review

        @dataclass
        class Span:
            start: int

        nodes = [Row(node_id=str(i), text="Draw a card.", template_id="draw", span=Span(i),
                     effects=("draw",), handlers=(), lowerable=i == 0) for i in range(2)]
        ir = Row(faces=[Row(face_id="front", nodes=nodes)])
        program = Row(abilities=[Row(provenance=dict(face_id="front", template_id="draw",
                                                       source_span={"start": 0}))])
        missing = [["front", "1", "draw"]]
        self.assertEqual((missing, missing), clause_review(ir, program))
        nodes[1].lowerable = True
        self.assertEqual(([], missing), clause_review(ir, program))
        program.abilities.append(Row(provenance=dict(face_id="front", template_id="draw",
                                                     source_span={"start": 1})))
        self.assertEqual(([], []), clause_review(ir, program))

    def test_combined_spell_needs_matching_spans_and_ordered_effects(self):
        from dataclasses import dataclass
        from types import SimpleNamespace as Row
        from scripts.deck_clause_audit import owns_clause

        @dataclass
        class Span:
            start: int

        spans = [{"start": 1}, {"start": 2}]
        effects = [{"op": "draw"}, {"op": "life"}]
        parts = [dict(template_id=e["op"], source_span=s, effect_count=1)
                 for e, s in zip(effects, spans)]
        program = Row(effects=effects, provenance=dict(face_id="front", source_spans=spans, components=parts))
        node = Row(template_id="life", span=Span(2), effects=[{"op": "life"}])
        self.assertTrue(owns_clause(program, "front", node))
        self.assertFalse(owns_clause(program, "back", node))
        program.effects = list(reversed(effects))
        self.assertFalse(owns_clause(program, "front", node))
        program.effects = effects[:-1]
        self.assertFalse(owns_clause(program, "front", node))
        program.effects = effects
        parts[1]["source_span"] = spans[0]
        self.assertFalse(owns_clause(program, "front", node))

    def test_land_reminder_requires_every_subtype_on_the_correct_face(self):
        from types import SimpleNamespace as Row
        from scripts.deck_clause_audit import intrinsic_owner

        node = Row(template_id="intrinsic-basic-land-mana-reminder-v1", kind="reminder_text",
                   exact=True, effects=(), handlers=())
        face = Row(face_id="front")
        owners = [dict(face_id="front", source_kind="type_line", template_id="intrinsic_basic_land_mana",
                       card_form_descriptor={"basic_land_type": subtype}) for subtype in ("island", "plains")]
        line = "Land — Plains Island"
        self.assertTrue(intrinsic_owner(node, face, owners, line))
        self.assertFalse(intrinsic_owner(node, face, owners[:1], line))
        owners[1]["face_id"] = "back"
        self.assertFalse(intrinsic_owner(node, face, owners, line))

    def test_failed_deck_retains_every_unique_playable_card_for_diagnosis(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scripts.deck_priority import isolate_deck_issues

        cards = {name: SimpleNamespace(name=name, oracle_id=name.lower()) for name in ("First", "Second")}
        db = SimpleNamespace(lookup=lambda name, fuzzy: cards[name])
        deck = SimpleNamespace(entries=[
            SimpleNamespace(name="First", board="commander"),
            SimpleNamespace(name="First", board="mainboard"),
            SimpleNamespace(name="Second", board="mainboard"),
            SimpleNamespace(name="Sticker", board="stickers")])
        expected = {"first": {"review": {"disposition": "blocked", "failures": ["assessment_error"]}},
                    "second": {"review": {"disposition": "review_owner"}}}
        with patch("scripts.deck_priority.screen_cards", return_value=expected) as screen:
            rows = isolate_deck_issues(db, deck, "registry")
            screen.assert_called_once_with(db, list(cards.values()), "registry")
        self.assertEqual(["first", "second"], [row["oracle_id"] for row in rows])
        self.assertEqual(["assessment_error"], rows[0]["failures"])

    def test_summary_requires_registered_commander_and_hides_lists(self):
        from common import resolve_pinned_card_db
        from scripts.deck_priority import saved_deck_summary

        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / "decks.sqlite"
            db = sqlite3.connect(store)
            with db:
                db.execute("create table decks(definition_json,library_removed_at)")
                for name, land, removed in (("Isamaru, Hound of Konda", "Plains", None),
                                            ("Grizzly Bears", "Forest", None),
                                            ("Grizzly Bears", "Forest", "removed")):
                    deck = dict(name="private name", commanders=[name], entries=[
                        dict(name=name, quantity=1, board="commander"),
                        dict(name=land, quantity=99, board="mainboard")])
                    db.execute("insert into decks values (?,?)", (json.dumps(deck), removed))
            db.close()
            original = store.read_bytes()
            result = saved_deck_summary(store, resolve_pinned_card_db())
            self.assertEqual(2, result["rows"])
            self.assertEqual(0, result["errors"])
            self.assertEqual(2, result["card_rules_ready"])
            self.assertEqual(1, result["registration_ready"])
            self.assertEqual(1, result["legal_with_rules"])
            self.assertNotIn("private name", json.dumps(result))
            self.assertNotIn("Grizzly", json.dumps(result))
            self.assertEqual(original, store.read_bytes())

    def test_error_is_isolated_and_private(self):
        from types import SimpleNamespace
        from scripts.deck_priority import screen_batch

        cards = [SimpleNamespace(oracle_id=i, name=i, oracle_text="") for i in ("left", "bad", "right")]

        def assess(batch):
            if cards[1] in batch:
                raise ValueError("private detail")
            return {card.oracle_id: {} for card in batch}

        rows = screen_batch(cards, assess)
        self.assertEqual({"left", "bad", "right"}, set(rows))
        self.assertEqual("blocked", rows["bad"]["review"]["disposition"])
        self.assertNotIn("private detail", json.dumps(rows))


class CoveredPreconReportTests(unittest.TestCase):
    def test_grouping_counts_distinct_products_and_keeps_statuses_separate(self):
        from scripts.covered_precons import summarize

        member = dict(covered=True, legal=True, review=[], trusted_only_ready=False)
        rows = [
            dict(members=[member, dict(member, legal=False, review=["native"]) ]),
            dict(members=[dict(member, covered=False)]),
        ]
        self.assertEqual(dict(groups=2, products=3, covered_groups=1, covered_products=2,
                              legal_products=1, review_products=1, trusted_only_products=0),
                         summarize(rows))

    def test_missing_references_and_copy_mismatch_cannot_pass(self):
        from types import SimpleNamespace as Row
        from unittest.mock import patch
        from scripts.covered_precons import coverage

        resolved = Row(precon=Row(name="test", precon_id="a", release_date="2026-12-01"),
                       unresolved_cards=["unknown"], deck=object())
        self.assertFalse(coverage(None, resolved, None)["covered"])
        resolved.unresolved_cards = []
        report = dict(cards=[dict(oracle_id="a", quantity=1)])
        with patch("server.precon_catalog._precon_cardset_fingerprint", return_value=[("mainboard","a",2)]), \
             patch("scripts.deck_clause_audit.assess_commander_list", return_value=(report, {}, {})):
            row = coverage(None, resolved, None)
            self.assertFalse(row["covered"])
            self.assertIn("mismatch", row["error"])

    def test_split_printings_are_summed_and_a_single_binding_failure_blocks(self):
        from types import SimpleNamespace as Row
        from unittest.mock import patch
        from scripts.covered_precons import coverage

        resolved = Row(precon=Row(name="test", precon_id="a", release_date="2026-12-01"),
                       unresolved_cards=[], deck=object())
        report = dict(cards=[dict(oracle_id="a", quantity=1), dict(oracle_id="a", quantity=1)])
        checks = dict(format_issues=[], registration_ready=True, programs_ready=True,
                      card_rules_ready=True, trusted_only_ready=False)
        with patch("server.precon_catalog._precon_cardset_fingerprint", return_value=[("mainboard","a",2)]), \
             patch("scripts.deck_clause_audit.assess_commander_list", return_value=(report, {}, checks)), \
             patch("scripts.deck_clause_audit.inspect_card", side_effect=[None, dict(disposition="blocked")]):
            row = coverage(Row(by_oracle_id=lambda _: None), resolved, None)
            self.assertFalse(row["covered"])
            self.assertEqual((2, 1), (row["copies"], row["unique"]))


class PlaytestRefreshTests(unittest.TestCase):
    def setUp(self):
        from scripts import refresh_playtest_data

        self.tool = refresh_playtest_data
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.live = self.root / "managed"
        self.live.mkdir()
        self.stage = self.root / "stage"
        self.target = self.live / "precons"

    def build(self, names=("ConstructLegion_BRO",), index_names=None, *, verified=True):
        import gzip
        from unittest.mock import patch

        raw = _sample_colorless_deck_payload()
        index = dict(meta=raw["meta"], data=[
            dict(fileName=name, name=raw["data"]["name"], code="BRO", type=raw["data"]["type"])
            for name in (names if index_names is None else index_names)
        ])
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            for name in names:
                z.writestr(name + ".json", json.dumps(raw))
        sources = {"DeckList.json": json.dumps(index).encode(), "AllDeckFiles.zip": archive.getvalue()}
        card = dict(oracle_id="66666666-6666-6666-6666-666666666666", name="Colorless Construct",
                    mana_cost="{2}", cmc=2, type_line="Artifact", oracle_text="", colors=[], color_identity=[],
                    keywords=[], produced_mana=[], layout="normal", released_at="2022-11-18", legalities={})
        ruling = dict(oracle_id=card["oracle_id"], published_at="2022-11-18", source="wotc", comment="Example")
        blobs = {}
        records = []
        for kind in ("oracle_cards", "rulings", "all_cards"):
            prefix = kind.replace("_", "-")
            url = f"https://data.scryfall.io/{prefix}/{prefix}-20261227100000.jsonl.gz"
            blobs[kind] = gzip.compress((json.dumps(ruling if kind == "rulings" else card) + "\n").encode())
            records.append(dict(type=kind, name=prefix, updated_at="2026-12-27T10:00:00Z",
                                compressed_size=len(blobs[kind]), jsonl_download_uri=url))
        manifest = dict(object="list", data=records)
        tool = self.tool
        items = tool.bulk.parse_bulk_manifest(manifest)

        def download(item, folder, **kwargs):
            path = folder / item.download_uri.split("/")[-1]
            path.write_bytes(blobs[item.type])
            return path

        discovery = (items, manifest)
        with patch.object(tool.bulk, "fetch_bulk_manifest", return_value=discovery), \
             patch("scripts.verify_playtest_catalog.fetch_bulk_manifest",
                   return_value=discovery if verified else ({}, {})), \
             patch.object(tool.bulk, "_download_bulk_item", side_effect=download), \
             patch.object(tool.mtg, "_fetch_bytes", side_effect=lambda url, **kw: sources[url.split("/")[-1]]):
            return tool.stage(self.stage)["receipt_sha256"]

    def test_fresh_stage_and_exact_replacement_remove_stale_decks_only(self):
        receipt = self.build()
        self.assertTrue((self.stage / "catalog.sqlite3").is_file())
        with self.assertRaises(FileExistsError):
            self.tool.stage(self.stage)
        self.tool.replace_precons(self.stage, receipt, self.live)
        old = parse_mtgjson_deck_payload(
            _sample_partner_deck_payload(), file_name="Former_CMM",
            source_url="https://mtgjson.com/api/v5/decks/Former_CMM.json",
        )
        save_precon_cache(self.target, [old])
        other = self.live / "untouched"
        other.write_text("outside", encoding="utf8")
        self.tool.replace_precons(self.stage, receipt, self.live)
        self.assertEqual({"precons", "untouched"}, {p.name for p in self.live.iterdir()})
        self.assertEqual("outside", other.read_text(encoding="utf8"))
        self.assertEqual({"constructlegion_bro"}, self.tool.validate_precons(self.target))
        self.assertFalse((self.target / "decks/former_cmm.json").exists())

    def test_index_mismatch_or_duplicate_aborts_before_receipt(self):
        for i, names in enumerate((("Other",), ("Deck", "deck"), ())):
            self.stage = self.root / f"stage{i}"
            with self.subTest(names=names), self.assertRaises(ValueError):
                self.build(names, index_names=("Deck",))
            self.assertFalse((self.stage / "refresh.json").exists())

    def test_new_scryfall_observation_must_still_match(self):
        with self.assertRaisesRegex(ValueError, "Scryfall verification failed"):
            self.build(verified=False)
        self.assertFalse((self.stage / "refresh.json").exists())

    def test_unknown_files_and_unapproved_receipts_never_replace_cache(self):
        receipt = self.build()
        with self.assertRaisesRegex(ValueError, "Receipt hash"):
            self.tool.replace_precons(self.stage, "0" * 64, self.live)
        self.assertFalse(self.target.exists())
        self.tool.replace_precons(self.stage, receipt, self.live)
        foreign = self.target / "decks/personal.txt"
        foreign.write_bytes(b"retain")
        with self.assertRaises(ValueError):
            self.tool.replace_precons(self.stage, receipt, self.live)
        self.assertEqual(b"retain", foreign.read_bytes())
        (self.stage / "catalog.sqlite3").write_bytes(b"drift")
        with self.assertRaisesRegex(ValueError, "changed stage"):
            self.tool.replace_precons(self.stage, receipt, self.live)

    def test_validation_error_after_swap_restores_original_cache(self):
        from unittest.mock import patch

        receipt = self.build()
        old = parse_mtgjson_deck_payload(
            _sample_partner_deck_payload(), file_name="Old_CMM",
            source_url="https://mtgjson.com/api/v5/decks/Old_CMM.json",
        )
        save_precon_cache(self.target, [old])
        inspect = self.tool.cache_hashes
        original = inspect(self.target)

        def fail_after_install(folder, **kwargs):
            value = inspect(folder, **kwargs)
            if folder == self.target and value != original:
                raise ValueError("Injected validation error after activation")
            return value

        with patch.object(self.tool, "cache_hashes", side_effect=fail_after_install):
            with self.assertRaisesRegex(ValueError, "Injected validation"):
                self.tool.replace_precons(self.stage, receipt, self.live)
        self.assertEqual(original, inspect(self.target))

    def test_wrong_reuse_hash_and_stamped_roots_fail_closed(self):
        source = self.root / "DeckList.json"
        source.write_bytes(b"input")
        self.stage.mkdir()
        with self.assertRaisesRegex(ValueError, "Changed archive"):
            self.tool.copy_source([str(source), "d" * 64], self.stage / source.name)
        (self.live / "verified-release-candidate.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "stamped release"):
            self.tool.stage(self.live / "nested")
        self.assertFalse((self.live / "nested").exists())


if __name__ == "__main__":
    unittest.main()
