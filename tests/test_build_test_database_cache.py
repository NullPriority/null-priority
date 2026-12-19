from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from scripts import build_test_database


ROOT = Path(__file__).resolve().parents[1]
_DYNAMIC_METADATA_KEYS = frozenset({"oracle_source", "rulings_source"})


def _sample_card(
    name: str,
    oracle_id: str,
    *,
    mana_cost: str = "{1}{R}",
    oracle_text: str = "Deal 2 damage to any target.",
) -> dict[str, object]:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": mana_cost,
        "cmc": 2.0,
        "type_line": "Instant",
        "oracle_text": oracle_text,
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2024-01-01",
        "legalities": {"commander": "legal"},
    }


def _write_fixture(
    path: Path,
    cards: list[dict[str, object]],
    rulings: list[dict[str, object]] | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "cards": cards,
        "rulings": rulings or [],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _db_snapshot(path: Path) -> dict[str, object]:
    with closing(sqlite3.connect(path)) as conn:
        metadata = {
            key: value
            for key, value in conn.execute("SELECT key, value FROM metadata")
            if key not in _DYNAMIC_METADATA_KEYS
        }
        cards = conn.execute("SELECT * FROM cards ORDER BY oracle_id").fetchall()
        aliases = conn.execute(
            "SELECT * FROM aliases ORDER BY normalized_alias, oracle_id"
        ).fetchall()
        rulings = conn.execute(
            "SELECT oracle_id, published_at, source, comment FROM rulings "
            "ORDER BY oracle_id, published_at, source, comment"
        ).fetchall()
        images = conn.execute(
            "SELECT * FROM card_images ORDER BY oracle_id, face_index"
        ).fetchall()
        fts_rows = (
            conn.execute(
                "SELECT name, oracle_text, oracle_id FROM cards_fts "
                "ORDER BY oracle_id"
            ).fetchall()
            if metadata.get("fts_enabled") == "1"
            else []
        )
    return {
        "metadata": metadata,
        "cards": cards,
        "aliases": aliases,
        "rulings": rulings,
        "images": images,
        "fts": fts_rows,
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_writable_tree(root: Path) -> None:
    if not root.exists():
        return
    for entry in root.rglob("*"):
        try:
            os.chmod(entry, stat.S_IREAD | stat.S_IWRITE)
        except OSError:
            pass


class BuildTestDatabaseCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._cleanup_tmp)
        self.work = Path(self._tmp.name)
        self.cache_dir = self.work / "cache"

    def _cleanup_tmp(self) -> None:
        _make_writable_tree(Path(self._tmp.name))
        self._tmp.cleanup()

    def test_warm_hit_is_byte_identical_row_identical_and_not_hardlinked(self) -> None:
        fixture = _write_fixture(
            self.work / "cards.json",
            [_sample_card("Cache Bolt", "00000000-0000-4000-8000-00000000c001")],
            [
                {
                    "oracle_id": "00000000-0000-4000-8000-00000000c001",
                    "published_at": "2024-01-02",
                    "source": "wotc",
                    "comment": "Sample ruling.",
                }
            ],
        )
        uncached_db = self.work / "uncached.sqlite3"
        first_db = self.work / "first.sqlite3"
        second_db = self.work / "second.sqlite3"

        uncached = build_test_database.build_fixture_database(
            [fixture],
            uncached_db,
            use_cache=False,
        )
        first = build_test_database.build_fixture_database(
            [fixture],
            first_db,
            cache_dir=self.cache_dir,
        )
        cache_dbs = list(self.cache_dir.glob("*.sqlite3"))
        receipts = list(self.cache_dir.glob("*.json"))
        self.assertEqual(len(cache_dbs), 1)
        self.assertEqual(len(receipts), 1)
        cached_file = cache_dbs[0]
        self.assertEqual(cached_file.stat().st_mode & stat.S_IWRITE, 0)

        with patch.object(
            build_test_database,
            "build_card_database",
            side_effect=AssertionError("expected cache hit"),
        ):
            second = build_test_database.build_fixture_database(
                [fixture],
                second_db,
                cache_dir=self.cache_dir,
            )

        self.assertEqual(first["cards"], uncached["cards"])
        self.assertEqual(second["cards"], uncached["cards"])
        self.assertEqual(second["rulings"], uncached["rulings"])
        self.assertEqual(second["database"], str(second_db))
        self.assertEqual(_sha256(first_db), _sha256(cached_file))
        self.assertEqual(_sha256(second_db), _sha256(cached_file))
        self.assertEqual(_db_snapshot(first_db), _db_snapshot(uncached_db))
        self.assertEqual(_db_snapshot(second_db), _db_snapshot(uncached_db))

        # Verify distinct inodes / writable copies (never hard-linked).
        cache_stat = cached_file.stat()
        first_stat = first_db.stat()
        second_stat = second_db.stat()
        self.assertNotEqual(first_stat.st_ino, cache_stat.st_ino)
        self.assertNotEqual(second_stat.st_ino, cache_stat.st_ino)
        self.assertNotEqual(first_stat.st_ino, second_stat.st_ino)
        self.assertNotEqual(second_stat.st_mode & stat.S_IWRITE, 0)

        # Mutating caller output must not corrupt the cached DB or subsequent copies.
        with closing(sqlite3.connect(first_db)) as conn:
            conn.execute("DELETE FROM cards")
            conn.commit()
        third_db = self.work / "third.sqlite3"
        build_test_database.build_fixture_database(
            [fixture],
            third_db,
            cache_dir=self.cache_dir,
        )
        with CardDatabase(third_db) as db:
            self.assertEqual(
                db.lookup("Cache Bolt", fuzzy=False).oracle_id,
                "00000000-0000-4000-8000-00000000c001",
            )

    def test_same_content_different_paths_reuse_cache(self) -> None:
        card = _sample_card("Portable Spark", "00000000-0000-4000-8000-00000000c002")
        fixture_a = _write_fixture(self.work / "a" / "cards.json", [card])
        fixture_b = _write_fixture(self.work / "b" / "renamed.json", [card])
        out_a = self.work / "out-a.sqlite3"
        out_b = self.work / "out-b.sqlite3"

        build_test_database.build_fixture_database(
            [fixture_a], out_a, cache_dir=self.cache_dir
        )
        with patch.object(
            build_test_database,
            "build_card_database",
            side_effect=AssertionError("expected cache hit for identical content"),
        ):
            res_b = build_test_database.build_fixture_database(
                [fixture_b], out_b, cache_dir=self.cache_dir
            )

        self.assertEqual(res_b["fixture"], str(fixture_b))
        self.assertEqual(res_b["fixtures"], [str(fixture_b)])
        self.assertEqual(_sha256(out_a), _sha256(out_b))

    def test_invalidation_on_fixture_shared_pool_schema_and_builder_hash(self) -> None:
        shared_dir = self.work / "shared"
        shared_pool = shared_dir / "shared-card-records.json"
        shared_dir.mkdir(parents=True, exist_ok=True)
        shared_pool.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cards": {
                        "alpha": _sample_card(
                            "Shared Alpha",
                            "00000000-0000-4000-8000-00000000c010",
                            oracle_text="Draw a card.",
                        )
                    },
                }
            ),
            encoding="utf-8",
        )
        fixture = shared_dir / "uses-shared.json"
        fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cards": [{"fixture_card": "alpha"}],
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )

        out = self.work / "out.sqlite3"
        build_test_database.build_fixture_database(
            [fixture], out, cache_dir=self.cache_dir
        )
        self.assertEqual(len(list(self.cache_dir.glob("*.sqlite3"))), 1)

        # Updating shared-card-records.json must invalidate the cache key.
        shared_pool.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cards": {
                        "alpha": _sample_card(
                            "Shared Alpha",
                            "00000000-0000-4000-8000-00000000c010",
                            oracle_text="Draw two cards.",
                        )
                    },
                }
            ),
            encoding="utf-8",
        )
        build_test_database.build_fixture_database(
            [fixture], out, cache_dir=self.cache_dir
        )
        self.assertEqual(len(list(self.cache_dir.glob("*.sqlite3"))), 2)
        with CardDatabase(out) as db:
            self.assertEqual(
                db.lookup("Shared Alpha", fuzzy=False).oracle_text,
                "Draw two cards.",
            )

        # Updating fixture bytes must invalidate.
        fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cards": [
                        {"fixture_card": "alpha"},
                        _sample_card(
                            "Extra Beta", "00000000-0000-4000-8000-00000000c011"
                        ),
                    ],
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        build_test_database.build_fixture_database(
            [fixture], out, cache_dir=self.cache_dir
        )
        self.assertEqual(len(list(self.cache_dir.glob("*.sqlite3"))), 3)

        # Changing SCHEMA_VERSION must invalidate.
        with patch.object(build_test_database, "SCHEMA_VERSION", 999):
            build_test_database.build_fixture_database(
                [fixture], out, cache_dir=self.cache_dir
            )
        self.assertEqual(len(list(self.cache_dir.glob("*.sqlite3"))), 4)

        # Changing builder source digest must invalidate.
        with patch.object(
            build_test_database,
            "_builder_source_digest",
            return_value="0" * 64,
        ):
            build_test_database.build_fixture_database(
                [fixture], out, cache_dir=self.cache_dir
            )
        self.assertEqual(len(list(self.cache_dir.glob("*.sqlite3"))), 5)

    def test_bypass_controls_and_cli_no_cache(self) -> None:
        fixture = _write_fixture(
            self.work / "bypass.json",
            [_sample_card("Bypass Card", "00000000-0000-4000-8000-00000000c020")],
        )
        out = self.work / "bypass.sqlite3"

        build_test_database.build_fixture_database(
            [fixture], out, use_cache=False, cache_dir=self.cache_dir
        )
        self.assertFalse(self.cache_dir.exists())

        with patch.dict(
            os.environ,
            {build_test_database.FIXTURE_DB_CACHE_DISABLE_ENV: "1"},
            clear=False,
        ):
            build_test_database.build_fixture_database(
                [fixture], out, cache_dir=self.cache_dir
            )
        self.assertFalse(self.cache_dir.exists())

        with patch.dict(
            os.environ,
            {
                "QUORUNE_PINNED_CARD_DB": str(self.work / "other.sqlite3"),
                "QUORUNE_PINNED_ORACLE_SHA256": "a" * 64,
            },
            clear=False,
        ):
            build_test_database.build_fixture_database(
                [fixture], out, cache_dir=self.cache_dir
            )
        self.assertFalse(self.cache_dir.exists())

        # CLI --no-cache bypasses cache even when cache dir env is configured.
        env = dict(os.environ)
        env["PYTHONPATH"] = f"{ROOT}{os.pathsep}{ROOT / 'tests'}"
        env[build_test_database.FIXTURE_DB_CACHE_DIR_ENV] = str(self.cache_dir)
        env.pop(build_test_database.FIXTURE_DB_CACHE_DISABLE_ENV, None)
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "build_test_database.py"),
                "build",
                "--fixture",
                str(fixture),
                "--output",
                str(out),
                "--no-cache",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["cards"], 1)
        self.assertFalse(self.cache_dir.exists())

    def test_corrupt_cache_entry_rebuilds_and_heals(self) -> None:
        fixture = _write_fixture(
            self.work / "heal.json",
            [_sample_card("Heal Card", "00000000-0000-4000-8000-00000000c030")],
        )
        out1 = self.work / "heal1.sqlite3"
        out2 = self.work / "heal2.sqlite3"
        out3 = self.work / "heal3.sqlite3"

        build_test_database.build_fixture_database(
            [fixture], out1, cache_dir=self.cache_dir
        )
        cached_db = next(self.cache_dir.glob("*.sqlite3"))
        os.chmod(cached_db, stat.S_IREAD | stat.S_IWRITE)
        cached_db.write_bytes(b"corrupted-not-sqlite")

        build_test_database.build_fixture_database(
            [fixture], out2, cache_dir=self.cache_dir
        )
        with CardDatabase(out2) as db:
            self.assertEqual(
                db.lookup("Heal Card", fuzzy=False).oracle_id,
                "00000000-0000-4000-8000-00000000c030",
            )
        # Cache should now be healed and hit cleanly without rebuilding.
        self.assertEqual(cached_db.stat().st_mode & stat.S_IWRITE, 0)
        with patch.object(
            build_test_database,
            "build_card_database",
            side_effect=AssertionError("expected healed cache hit"),
        ):
            build_test_database.build_fixture_database(
                [fixture], out3, cache_dir=self.cache_dir
            )
        self.assertEqual(_sha256(out2), _sha256(out3))

    def test_concurrent_builds_produce_valid_isolated_outputs(self) -> None:
        fixture = _write_fixture(
            self.work / "concurrent.json",
            [
                _sample_card(
                    f"Concurrent Card {i}",
                    f"00000000-0000-4000-8000-00000000d{i:03d}",
                )
                for i in range(12)
            ],
        )

        def build_one(index: int) -> tuple[int, str]:
            out = self.work / "concurrent" / f"out-{index}.sqlite3"
            res = build_test_database.build_fixture_database(
                [fixture], out, cache_dir=self.cache_dir
            )
            with CardDatabase(out) as db:
                self.assertEqual(
                    db.lookup("Concurrent Card 0", fuzzy=False).oracle_id,
                    "00000000-0000-4000-8000-00000000d000",
                )
            return res["cards"], _sha256(out)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(build_one, range(16)))
        self.assertTrue(all(count == 12 for count, _ in results))
        self.assertEqual(len(list(self.cache_dir.glob("*.sqlite3"))), 1)

    def test_invalid_fixture_fails_without_populating_cache(self) -> None:
        bad_fixture = self.work / "bad.json"
        bad_fixture.write_text(
            json.dumps({"schema_version": 99, "cards": []}), encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "Unsupported public card fixture"):
            build_test_database.build_fixture_database(
                [bad_fixture], self.work / "bad.sqlite3", cache_dir=self.cache_dir
            )
        self.assertFalse(self.cache_dir.exists())


if __name__ == "__main__":
    unittest.main()
