"""Interventions are conditional experiments, never player-visible evidence."""
import unittest

from interventions import group, grade


class BranchTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(index=13, actor=2, command={"offer_id": 1})
        self.next = dict(**self.row, changed=False, decisions=22, stop="terminal", outcome={"winner": 0})

    def evaluate(self, **edits):
        return grade(self.row, {**self.next, **edits}, {"winner": 0}, 22)

    def test_identical_move_requires_unchanged_game(self):
        self.assertEqual(self.evaluate(), "unchanged")
        for delta in [dict(index=14), dict(actor=0), dict(outcome={"winner": 2}),
                      dict(decisions=23), dict(changed=True)]:
            with self.assertRaises(ValueError):
                self.evaluate(**delta)

    def test_partial_and_other_seat_results_are_never_wins(self):
        move = dict(command={"offer_id": 4}, changed=True)
        self.assertEqual(self.evaluate(**move, stop="budget", outcome=None), "incomplete")
        self.assertEqual(self.evaluate(**move, outcome={"winner": 1}), "other_outcome_changed")
        self.assertEqual(self.evaluate(**move, outcome={"winner": 2}), "gained_win")

    def test_reject_duplicate_probe_ids_and_paths(self):
        r = dict(game="a01", index="1", actor="2", category="attack")
        self.assertEqual(group([r])["a01"][1], (2, "attack"))
        for invalid in [[r, r], [], [dict(r, game="../a01")], [dict(r, actor="9")]]:
            with self.assertRaises(ValueError):
                group(invalid)
