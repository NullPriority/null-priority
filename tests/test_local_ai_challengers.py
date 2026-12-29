"""The comparison roster is a fixture. It never selects a strategy or admits a deck."""
import json
from itertools import combinations
import unittest
from uuid import UUID

from common import ROOT, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.deck import DeckLoader, parse_deck_text
from scripts.deck_clause_audit import assess_commander_list
from scripts.worktree_bootstrap import inspect_database


def _rows(path: str) -> list[dict]:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _challengers() -> list[dict]:
    return _rows("examples/local-ai-challengers.json")


class ChallengerRosterTests(unittest.TestCase):
    def test_fixed_split_and_distinct_mainboards(self):
        rows = _challengers()
        self.assertEqual(["tune"] * 4 + ["final"] * 8, [row["split"] for row in rows])
        prior = _rows("web/src/localAiDecks.json") + _rows("examples/local-ai-evaluation-decks.json")
        commanders = {row["cid"] for row in rows}
        self.assertEqual(len(rows), len(commanders))
        self.assertTrue(commanders.isdisjoint(row["cid"] for row in prior))
        self.assertEqual(len(rows), len({row["name"] for row in rows}))
        self.assertEqual(len(rows), len({row["style"] for row in rows}))
        mainboards = []
        for index, row in enumerate(rows + prior):
            with self.subTest(slot=index):
                self.assertEqual(str(UUID(row["cid"])), row["cid"])
                self.assertTrue(row["plan"].strip())
                deck = parse_deck_text(row["list"])
                self.assertEqual(99, deck.total_cards())
                self.assertTrue(all(e.board == "mainboard" for e in deck.entries))
                self.assertNotIn(row["commander"], deck.expanded())
                mainboards.append(set(deck.expanded()))
        # Count distinct names so adding copies of a basic land cannot create novelty.
        for i, j in combinations(range(len(mainboards)), 2):
            if i < len(rows):
                with self.subTest(slots=(i, j)):
                    a, b = mainboards[i], mainboards[j]
                    self.assertLess(2 * len(a & b), min(len(a), len(b)))

    def test_pinned_commander_admission_and_card_coverage(self):
        snapshot = resolve_pinned_card_db()
        if inspect_database(ROOT, argument=str(snapshot)).status != "current":
            self.skipTest("The challenge roster requires the full pinned Commander catalog")
        with CardDatabase(snapshot) as db, db.pinned_reads():
            loader = DeckLoader(db)
            for index, row in enumerate(_challengers()):
                with self.subTest(slot=index, split=row["split"]):
                    deck = parse_deck_text(row["list"], commander=row["commander"], name=row["name"], card_db=db)
                    loader.resolve_names(deck)
                    self.assertEqual([db.by_oracle_id(row["cid"]).name], deck.commanders)
                    report, _, checks = assess_commander_list(db, deck)
                    self.assertEqual([], checks["format_issues"])
                    self.assertTrue(checks["registration_ready"])
                    self.assertTrue(checks["programs_ready"])
                    self.assertTrue(checks["card_rules_ready"])
                    self.assertEqual(100, report["fully_playable_cards"])
                    self.assertEqual(0, report["expected_arbiter_calls"])
