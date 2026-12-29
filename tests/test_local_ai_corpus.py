"""Private lists are deduplicated in memory, without exporting cards, owners or games."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts.local_ai_corpus import definitions, examine, inventory


class AnonymousInventoryTests(TestCase):
    def test_closed_read_only_query_and_active_default(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.sqlite3"
            conn = sqlite3.connect(path)
            with conn:
                conn.execute("CREATE TABLE decks (definition_json, library_removed_at, private_value)")
                conn.executemany("INSERT INTO decks VALUES (?, ?, 'secret')", [("a", None), ("b", 0)])
            conn.close()
            original = path.read_bytes()
            self.assertEqual([("a", 1)], definitions(path))
            self.assertEqual([("a", 1), ("b", 0)], definitions(path, True))
            self.assertEqual(original, path.read_bytes())
            with self.assertRaises(FileNotFoundError):
                definitions(path.with_name("absent.sqlite3"))

    def test_only_roster_and_commanders_distinguish_content(self):
        def make(*names, leader="captain"):
            return SimpleNamespace(commanders=[leader], entries=[
                SimpleNamespace(name=n, board="mainboard", quantity=1) for n in names])
        rows = [(make("a", "b"), True), (make("b", "a"), False), (make("b", "a", leader="other"), False),
                (make(), True), (None, True)]
        totals, decks = inventory(rows, lambda row: row)
        self.assertEqual(2, len(decks))
        self.assertEqual(1, totals["distinct_active"])
        self.assertEqual(1, totals["unreadable"])
        self.assertEqual(1, totals["empty"])
        self.assertEqual(3, sum(sum(copies.values()) for _, copies in decks))
        self.assertNotIn("captain", json.dumps(totals))

    def test_failure_messages_cannot_disclose_a_list_in_checkpoint_files(self):
        from collections import Counter
        from contextlib import nullcontext
        args = SimpleNamespace(seed=1, seats=2, commands=1)
        db = SimpleNamespace(pinned_reads=nullcontext)
        pool = Counter(distinct=1), [("private deck", Counter(active=1))]
        with (TemporaryDirectory() as tmp, patch("scripts.local_ai_corpus.load", return_value=pool),
              patch("scripts.local_ai_corpus.assess", side_effect=ValueError("private card"))):
            report = examine(args, db, [], Path(tmp))
            self.assertFalse(report["clean"])
            self.assertEqual(1, report["outcomes"]["preparation_failure"])
            for file in Path(tmp).glob("*.json"):
                self.assertNotIn("private", file.read_text(encoding="utf-8"))
