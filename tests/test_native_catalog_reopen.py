"""Real native app continuity when new rooms select a different verified pack."""

from dataclasses import asdict, replace
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from quorune.deck import DeckDefinition, DeckEntry
from quorune.runtime import GameActorUnavailable
from server import create_app
from server.native_catalog_archive import CatalogIdentity, CatalogPin, NativeCatalogArchive
from server.native_game import NativeGames
from server.room_rules import BROWSER_REVIEW_PROFILE
from server.store import RoomStartSpec, StoreConflict
from tests.test_native_game_app import NATIVE_APP_INPUTS, NativeApplicationFixture


def _catalog_identity(
    version: int,
    *,
    profile: str = BROWSER_REVIEW_PROFILE,
    fingerprint: str | None = None,
    schema_version: int | None = None,
    oracle_sha: str = "2" * 64,
    rulings_sha: str = "3" * 64,
) -> CatalogIdentity:
    return CatalogIdentity(
        fingerprint=fingerprint if fingerprint is not None else f"{version:064x}",
        source_revision="verified-source",
        profile=profile,
        schema_version=version if schema_version is None else schema_version,
        rules_source_sha256="1" * 64,
        oracle_source_sha256=oracle_sha,
        rulings_source_sha256=rulings_sha,
        capability_registry_fingerprint="4" * 64,
        capability_evidence_fingerprint="5" * 64,
        compiler_version="compiler-version",
        card_program_schema_version=2,
    )


class _StubCatalog:
    def __init__(self, identity: CatalogIdentity, *, create_error: Exception | None = None) -> None:
        self._identity = identity
        self._create_error = create_error

    def fingerprint(self) -> str:
        return self._identity.fingerprint

    def profile(self) -> str:
        return self._identity.profile

    def schema_version(self) -> int:
        return self._identity.schema_version

    def _archive_identity(self) -> bytes:
        return json.dumps(asdict(self._identity)).encode()

    def supports_priority_controls(self) -> bool:
        return True

    def card_snapshot(self) -> tuple[str, str]:
        return (self._identity.oracle_source_sha256, self._identity.rulings_source_sha256)

    def create(self, setup: bytes):
        if self._create_error is not None:
            raise self._create_error
        raise AssertionError("unexpected catalog.create call")


class _StubDatabase:
    def __init__(self, oracle_sha: str = "2" * 64, rulings_sha: str = "3" * 64) -> None:
        self._oracle_sha = oracle_sha
        self._rulings_sha = rulings_sha

    def lookup(self, name: str) -> object | None:
        if name == "Mountain":
            return SimpleNamespace(
                name="Mountain",
                type_line="Basic Land — Mountain",
                oracle_text="{T}: Add {R}.",
                faces=(),
                layout="normal",
                set_code="lea",
                collector_number="291",
                oracle_id="00000000-0000-0000-0000-000000000001",
                color_identity=("R",),
                legalities={"commander": "legal"},
                is_basic_land=True,
                is_commander=False,
                mana_cost="",
            )
        return None

    def metadata(self) -> dict[str, str]:
        return {
            "oracle_source_sha256": self._oracle_sha,
            "rulings_source_sha256": self._rulings_sha,
        }


class NativeCatalogReopenSecurityTests(unittest.TestCase):
    def _make_native_games(
        self,
        root: Path,
        pack: Path | None,
        *,
        database: object | None = None,
    ) -> NativeGames:
        records = SimpleNamespace(root=root)
        store = SimpleNamespace(_connection=None)
        hub = SimpleNamespace()
        return NativeGames(
            pack,
            records,  # type: ignore[arg-type]
            database if database is not None else _StubDatabase(),  # type: ignore[arg-type]
            store,  # type: ignore[arg-type]
            hub,  # type: ignore[arg-type]
        )

    def test_archived_catalog_reopens_exact_pin_and_reuses_cache(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            pack_path = root / "current.pack"
            v3_bytes = b"approved-v3-pack"
            v4_bytes = b"approved-v4-pack"
            pack_path.write_bytes(v4_bytes)
            v3_id = _catalog_identity(3)
            v4_id = _catalog_identity(4)
            v3_catalog = _StubCatalog(v3_id)
            v4_catalog = _StubCatalog(v4_id)

            games = self._make_native_games(root, pack_path)
            v3_pin = games._catalog_archive.retain(v3_bytes, v3_id)
            games._catalog_archive.retain(v4_bytes, v4_id)

            verify_calls = 0

            def verify(raw: bytes):
                nonlocal verify_calls
                verify_calls += 1
                if raw == v3_bytes:
                    return v3_catalog, v3_id
                if raw == v4_bytes:
                    return v4_catalog, v4_id
                raise AssertionError(f"unexpected pack bytes: {raw!r}")

            saved = {"catalog": v3_id.fingerprint, "catalog_pin": asdict(v3_pin)}
            with patch.object(NativeGames, "_verify_pack", side_effect=verify):
                loaded_first, pin_first = games._load_saved_catalog(saved)
                loaded_second, pin_second = games._load_saved_catalog(saved)

            self.assertIs(v3_catalog, loaded_first)
            self.assertIs(v3_catalog, loaded_second)
            self.assertEqual(v3_pin, pin_first)
            self.assertEqual(v3_pin, pin_second)
            self.assertEqual(1, verify_calls)

    def test_reopen_legacy_save_requires_matching_selected_catalog_and_pack(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            pack_path = root / "selected.pack"
            raw = b"selected-pack"
            pack_path.write_bytes(raw)
            selected_id = _catalog_identity(3)
            other_id = _catalog_identity(4)
            selected_catalog = _StubCatalog(selected_id)

            disabled = self._make_native_games(root, None)
            with self.assertRaisesRegex(GameActorUnavailable, "pinned game pack"):
                disabled._load_saved_catalog({"catalog": selected_id.fingerprint})

            games = self._make_native_games(root, pack_path)
            with self.assertRaisesRegex(GameActorUnavailable, "missing its catalog identity"):
                games._load_saved_catalog({"catalog": ""})

            with patch.object(NativeGames, "_verify_pack", return_value=(selected_catalog, selected_id)):
                with self.assertRaisesRegex(GameActorUnavailable, "original approved native catalog"):
                    games._load_saved_catalog({"catalog": other_id.fingerprint})
                loaded, pin = games._load_saved_catalog({"catalog": selected_id.fingerprint})
                self.assertIs(selected_catalog, loaded)
                self.assertEqual(selected_id.fingerprint, pin.identity.fingerprint)

            fresh_root = root / "fresh"
            fresh_root.mkdir()
            fresh_games = self._make_native_games(fresh_root, pack_path)
            with patch.object(NativeGames, "_verify_pack", return_value=(selected_catalog, selected_id)):
                with self.assertRaisesRegex(GameActorUnavailable, "original approved native catalog"):
                    fresh_games._load_saved_catalog({
                        "catalog": selected_id.fingerprint,
                        "catalog_pin": asdict(CatalogPin(selected_id, sha256(raw).hexdigest())),
                    })

    def test_schema_and_profile_mismatches_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            _catalog_identity(3, schema_version=0)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            _catalog_identity(3, schema_version=True)  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            _catalog_identity(3, profile="")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            replace(_catalog_identity(3), source_revision="")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            replace(_catalog_identity(3), compiler_version="")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            replace(_catalog_identity(3), card_program_schema_version=0)

        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            pack_path = root / "current.pack"
            raw = b"foreign-profile-pack"
            pack_path.write_bytes(raw)
            foreign_id = _catalog_identity(3, profile="legacy_unverified")
            foreign_catalog = _StubCatalog(foreign_id)

            games = self._make_native_games(root, pack_path)
            with self.assertRaisesRegex(StoreConflict, "verified review profile"):
                games._require_review_profile(foreign_catalog)

            pin = games._catalog_archive.retain(raw, foreign_id)
            saved = {"catalog": foreign_id.fingerprint, "catalog_pin": asdict(pin)}
            with patch.object(NativeGames, "_verify_pack", return_value=(foreign_catalog, foreign_id)):
                with self.assertRaisesRegex(StoreConflict, "verified review profile"):
                    games._load_saved_catalog(saved)

            with self.assertRaisesRegex(ValueError, "original verified provenance"):
                games._catalog_archive.open(
                    foreign_id.fingerprint,
                    pin,
                    lambda data: (data, replace(foreign_id, schema_version=4)),
                )
            with self.assertRaisesRegex(ValueError, "original verified provenance"):
                games._catalog_archive.open(
                    foreign_id.fingerprint,
                    pin,
                    lambda data: (data, replace(foreign_id, profile=BROWSER_REVIEW_PROFILE)),
                )

            valid_catalog = _StubCatalog(_catalog_identity(3, oracle_sha="a" * 64, rulings_sha="b" * 64))
            with self.assertRaisesRegex(StoreConflict, "original card snapshot"):
                games._verify_catalog_snapshot(valid_catalog)

    def test_tampered_fingerprint_and_pin_are_denied(self):
        with self.assertRaisesRegex(ValueError, "Invalid native catalog pin"):
            CatalogPin.from_saved({"identity": asdict(_catalog_identity(3)), "raw_sha256": "a" * 64, "extra": True})
        with self.assertRaisesRegex(ValueError, "Invalid native catalog pin"):
            CatalogPin.from_saved({"identity": "not-a-dict", "raw_sha256": "a" * 64})
        with self.assertRaisesRegex(ValueError, "Invalid native pack byte seal"):
            CatalogPin.from_saved({"identity": asdict(_catalog_identity(3)), "raw_sha256": "BAD"})

        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            pack_path = root / "current.pack"
            raw = b"authentic-pack"
            pack_path.write_bytes(raw)
            archive = NativeCatalogArchive(root)
            valid_id = _catalog_identity(3)
            pin = archive.retain(raw, valid_id)

            for bad_fp in ("", "short", "A" * 64, "../" + "a" * 61):
                with self.assertRaisesRegex(ValueError, "Invalid native catalog fingerprint"):
                    archive.open(bad_fp, None, lambda data: (data, valid_id))

            wrong_id = _catalog_identity(4)
            with self.assertRaisesRegex(ValueError, "original verified provenance"):
                archive.open(valid_id.fingerprint, pin, lambda data: (data, wrong_id))

            wrong_seal = CatalogPin(valid_id, sha256(b"different-seal").hexdigest())
            with self.assertRaisesRegex(ValueError, "original native pack bytes"):
                archive.open(valid_id.fingerprint, wrong_seal, lambda data: (data, valid_id))

            member = root / ".native-catalogs" / valid_id.fingerprint / (pin.raw_sha256 + ".pack")
            member.write_bytes(b"tampered-pack-bytes")
            with self.assertRaisesRegex(ValueError, "bytes changed"):
                archive.open(valid_id.fingerprint, pin, lambda data: (data, valid_id))

            member.write_bytes(raw)
            games = self._make_native_games(root, pack_path)
            with self.assertRaisesRegex(ValueError, "original native pack bytes"):
                games._load_saved_catalog({
                    "catalog": valid_id.fingerprint,
                    "catalog_pin": asdict(wrong_seal),
                })
            tampered_id_pin = CatalogPin(wrong_id, pin.raw_sha256)
            with patch.object(NativeGames, "_verify_pack", return_value=(_StubCatalog(valid_id), valid_id)):
                with self.assertRaisesRegex(ValueError, "original verified provenance"):
                    games._load_saved_catalog({
                        "catalog": valid_id.fingerprint,
                        "catalog_pin": asdict(tampered_id_pin),
                    })

    def test_incomplete_and_unsupported_decks_are_denied(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            pack_path = root / "current.pack"
            pack_path.write_bytes(b"pack")
            games = self._make_native_games(root, pack_path)

            with self.assertRaisesRegex(StoreConflict, "outside the native profile"):
                games._setup_seat(
                    "A",
                    DeckDefinition("Sideboard", [DeckEntry("Mountain", 1, board="sideboard")], ["Krenko, Mob Boss"]),
                )
            with self.assertRaisesRegex(StoreConflict, "outside the native profile"):
                games._setup_seat(
                    "A",
                    DeckDefinition(
                        "Circled",
                        [DeckEntry("Cryptic Spires", 1, board="mainboard", circled=("R", "G"))],
                        ["Krenko, Mob Boss"],
                    ),
                )
            with self.assertRaisesRegex(StoreConflict, "outside the native profile"):
                games._setup_seat(
                    "A",
                    DeckDefinition("Represented", [], ["Krenko, Mob Boss"], represented_slots=(0,)),
                )
            with self.assertRaisesRegex(StoreConflict, "outside the native profile"):
                games._setup_seat(
                    "A",
                    DeckDefinition("Paired", [], ["Krenko, Mob Boss"], commander_pairing="partner"),
                )
            with self.assertRaisesRegex(StoreConflict, "single registered commander"):
                games._setup_seat("A", DeckDefinition("MissingCommander", [DeckEntry("Mountain", 10)], []))
            with self.assertRaisesRegex(StoreConflict, "single registered commander"):
                games._setup_seat("A", DeckDefinition("EmptyMissingCommander", [], []))

            catalog = _StubCatalog(_catalog_identity(3), create_error=RuntimeError("incomplete deck"))
            spec = RoomStartSpec(
                profile="commander_duel",
                seed=7,
                roster=(),
                decks={
                    "A": DeckDefinition("ShortA", [], ["CmdA"]),
                    "B": DeckDefinition("ShortB", [], ["CmdB"]),
                },
                codex_seats=(),
            )
            with (
                patch.object(games, "_check_compatible_room", return_value={}),
                patch.object(games, "_load_catalog", return_value=catalog),
                patch.object(games, "_setup_seat", return_value={"label": "A", "library": [], "commanders": ["c"]}),
            ):
                with self.assertRaisesRegex(StoreConflict, "cannot start one or more of the submitted decks"):
                    games._start("room-1", spec, "A", None, "tok-1", False)


@unittest.skipUnless(NATIVE_APP_INPUTS and os.environ.get("NP_NATIVE_NEXT_CERT_PACK"),
                     "requires exact old and new approved native packs")
class NativeCatalogReopenTests(NativeApplicationFixture, unittest.TestCase):
    def test_original_archive_resumes_old_match_when_new_room_uses_new_catalog(self):
        next_pack = Path(os.environ["NP_NATIVE_NEXT_CERT_PACK"])
        with TestClient(create_app(self.settings)) as client:
            host = self.guest(client, "Original pack pilot")
            room, _ = self.local_room(client, host)
            old = self.start(client, room, host, priority=True)
            path = f"/api/v1/games/{old}"
            first = self.observe(client, old, host)
            self.assertTrue(self.submit(client, old, host, self.action(first, old, "keep", "archive-keep"))["ok"])
            original = self.wait_for_packet(client, old, host, lambda packet: (
                packet["view_revision"] >= 4 and packet["decision"] is not None
            ))
            stopped = client.post(path + "/stop", headers=host, json={"reason": "Archive compatibility"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            old_disk = self.settings.game_root / ".native-games" / old / "native-match.json"
            old_catalog = json.loads(old_disk.read_bytes())["catalog"]

        with TestClient(create_app(replace(self.settings, native_game_pack=next_pack))) as client:
            resumed = client.post(path + "/resume", headers=host, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])
            reopened = client.get(path + "/state?full=true", headers=host).json()
            self.assertFalse(reopened["game"]["native_pilot_recovery_required"])
            self.assertEqual(original["decision"]["id"], reopened["packet"]["decision"]["id"])
            self.assertNotEqual(original["decision"]["cap"], reopened["packet"]["decision"]["cap"])
            self.assertEqual(old_catalog, json.loads(old_disk.read_bytes())["catalog"])

            a, b = [self.guest(client, name) for name in ("New pack host", "New pack pilot")]
            room = self.room(client, [a, b], 13)
            new = self.start(client, room, a)
            new_disk = self.settings.game_root / ".native-games" / new / "native-match.json"
            self.assertNotEqual(old_catalog, json.loads(new_disk.read_bytes())["catalog"])

        with TestClient(create_app(replace(self.settings, native_game_pack=None))) as client:
            disabled = client.get(path + "/state?full=true", headers=host)
            self.assertEqual(503, disabled.status_code, disabled.text)
