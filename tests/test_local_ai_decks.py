"""The demo fixtures use ordinary Commander admission, including the held-out lists."""

import json
import unittest
from uuid import UUID

from common import ROOT, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.deck import DeckLoader, parse_deck_text
from scripts.deck_clause_audit import assess_commander_list
from scripts.worktree_bootstrap import inspect_database


PRESETS = ROOT / "web/src/localAiDecks.json"
EVALUATION = ROOT / "examples/local-ai-evaluation-decks.json"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class LocalAiDeckTests(unittest.TestCase):
    def test_room_copies_have_distinct_commanders_and_99_card_mainboards(self):
        presets = _read(PRESETS)
        held_out = _read(EVALUATION)
        self.assertGreaterEqual(len(presets), 4)
        self.assertTrue(held_out)
        decks = presets + held_out
        for field in ("cid", "name", "commander"):
            self.assertEqual(len(decks), len({row[field] for row in decks}), field)
        for row in decks:
            with self.subTest(deck=row["name"]):
                self.assertEqual(str(UUID(row["cid"])), row["cid"])
                self.assertTrue(row["style"].strip())
                self.assertTrue(row["plan"].strip())
                main = parse_deck_text(row["list"])
                self.assertEqual(99, main.total_cards())
                self.assertTrue(all(entry.board == "mainboard" for entry in main.entries))
                self.assertNotIn(row["commander"], main.expanded())

    def test_all_cards_are_playable_at_the_pinned_snapshot(self):
        # The compact CI database deliberately covers a different fixture set.
        snapshot = resolve_pinned_card_db()
        if inspect_database(ROOT, argument=str(snapshot)).status != "current":
            self.skipTest("The demo collection needs the full pinned Commander catalog")
        with CardDatabase(snapshot) as db, db.pinned_reads():
            loader = DeckLoader(db)
            for row in _read(PRESETS) + _read(EVALUATION):
                with self.subTest(deck=row["name"]):
                    deck = parse_deck_text(
                        row["list"], name=row["name"], commander=row["commander"], card_db=db,
                    )
                    loader.resolve_names(deck)
                    self.assertEqual([db.by_oracle_id(row["cid"]).name], deck.commanders)
                    report, _, checks = assess_commander_list(db, deck)
                    self.assertEqual([], checks["format_issues"])
                    self.assertTrue(checks["registration_ready"])
                    self.assertTrue(checks["programs_ready"], report.get("strict_binding_blockers"))
                    self.assertTrue(checks["card_rules_ready"], report.get("strict_binding_blockers"))
                    self.assertEqual(100, report["fully_playable_cards"])
                    self.assertEqual(0, report["expected_arbiter_calls"])
