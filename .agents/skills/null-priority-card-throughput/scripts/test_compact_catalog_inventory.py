"""Literal catalog review never changes either database or treats aliases as unique."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import compact_catalog_inventory as inventory


class CompactCatalogInventoryTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        (self.root / "tests").mkdir()

    def catalog(self, name, cards):
        file = self.root / name
        with closing(sqlite3.connect(file)) as db:
            db.execute("CREATE TABLE cards (oracle_id TEXT PRIMARY KEY, name TEXT)")
            db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT)")
            db.executemany("INSERT INTO cards VALUES (?, ?)", cards)
            db.commit()
        return file

    def test_exact_ids_and_ambiguous_names_remain_distinct(self):
        compact = self.catalog("ci.sqlite3", [("id1", "Shared")])
        pinned = self.catalog("pinned.sqlite3", [
            ("id1", "Shared"), ("id2", "Shared"), ("id3", "Ambiguous"), ("id4", "Ambiguous"),
        ])
        (self.root / "tests/test_lookup.py").write_text(
            'labels = ["Shared", "id2", "Ambiguous", "Unknown"]\n', encoding="utf-8",
        )
        before = compact.read_bytes(), pinned.read_bytes()
        result = inventory.compare(self.root, ["test_lookup"], compact, pinned)
        self.assertEqual(
            [(row["kind"], row["oracle_ids"]) for row in result["missing_literals"]],
            [("name", ["id3", "id4"]), ("oracle_id", ["id2"])],
        )
        self.assertEqual(before, (compact.read_bytes(), pinned.read_bytes()))
        with self.assertRaises(ValueError):
            inventory.compare(self.root, ["test_lookup"], pinned, pinned)

    def test_range_input_excludes_retired_modules_and_siblings(self):
        selection = self.root / "selection.json"
        selection.write_text(json.dumps({"changes": [
            {"path": "tests/test_working.py", "status": "M"},
            {"path": "tests/test_retired.py", "status": "D"},
            {"path": "tests/common.py", "status": "M"},
        ]}), encoding="utf-8")
        self.assertEqual(inventory.selected_modules(selection), ["test_working"])

    def test_text_selection_is_canonical_and_rejects_other_paths(self):
        selection = self.root / "selection.txt"
        selection.write_text("tests/test_a.py\ntests.test_a\ntest_b\n", encoding="utf-8")
        self.assertEqual(inventory.selected_modules(selection), ["test_a", "test_b"])
        selection.write_text("../test_bad.py", encoding="utf-8")
        with self.assertRaises(ValueError):
            inventory.selected_modules(selection)


if __name__ == "__main__":
    unittest.main()
