"""Commander bracket constraints for the Codex review and proposal templates."""

import json
import unittest

from server.deck_discovery import library_deck_summary

from server.review_brackets import bracket_guidance, bracket_issues, review_target


class ReviewBracketTests(unittest.TestCase):
    def test_only_owner_library_receives_compact_bracket_evidence(self):
        entries = [
            {"name": "Griselbrand", "board": "commander", "quantity": 1},
            {"name": "Gaea’s Cradle", "board": "mainboard", "quantity": 2},
            {"name": "Ancient Tomb", "board": "maybeboard", "quantity": 1},
            {"name": "Plains", "board": "mainboard", "quantity": 60},
        ]
        row = {"definition_json": json.dumps({"entries": entries}), "preflight_json": "{}",
               "deck_id": "one", "name": "Test", "library_public": True}
        self.assertNotIn("game_changers", library_deck_summary(row))
        self.assertEqual(library_deck_summary(row, owner_list=True)["game_changers"], [
            {"name": "Griselbrand", "quantity": 1}, {"name": "Gaea's Cradle", "quantity": 2},
        ])

    def test_target_precedence(self):
        self.assertEqual(review_target(4, "Bracket 3 tokens", 2), 4)
        self.assertEqual(review_target(None, "  bracket 3 tokens", 2), 3)
        self.assertEqual(review_target(None, "Avoid bracket 3", 2), 2)
        self.assertIsNone(review_target(None, "Bracket 30", None))

    def test_target_specific_guidance(self):
        clash = bracket_guidance(3)
        self.assertIn("Clash", clash)
        self.assertIn("No two-card combos at any turn", clash)
        self.assertIn("Mana Vault", clash)
        self.assertIn("at most 0 Permanent Fast Mana", clash)
        self.assertNotIn("No two-card combos", bracket_guidance(4))
        self.assertIn("No bracket caps", bracket_guidance(5))
        self.assertIsNone(bracket_guidance(None))

    def test_fast_mana_counts_towards_both_limits(self):
        slow = ["Rhystic Study", "The One Ring", "Farewell"]
        fast = ["Ancient Tomb", "Mana Vault", "Mox Amber"]
        self.assertFalse(bracket_issues(slow, 3))
        self.assertTrue(bracket_issues(fast, 3))
        self.assertFalse(bracket_issues(slow + fast, 4))
        self.assertTrue(bracket_issues(fast + ["Mox Diamond"], 4))
        self.assertTrue(bracket_issues(slow + fast + ["Mana Drain"], 4))
        self.assertFalse(bracket_issues(slow + fast + ["Mox Diamond"], 5))
