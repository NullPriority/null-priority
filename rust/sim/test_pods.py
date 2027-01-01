"""The eight-list rotation must have equal pair exposure."""
from collections import Counter
from itertools import combinations
from unittest import TestCase

from pods import checked_pod, pods
from test_pairs import OLD, schedule, stream


class BalancedPods(TestCase):
    def test_all_decks_meet_each_other_equally(self):
        decks = list("abcdefgh")
        rows = list(pods(decks))
        self.assertEqual(rows[:2], [decks[:4], decks[4:]])
        self.assertEqual(len(set(map(tuple, rows))), 14)
        self.assertTrue(all(len(row) == 4 for row in rows))
        self.assertEqual(Counter(x for row in rows for x in row), {x: 7 for x in decks})
        self.assertEqual(Counter(pair for row in rows for pair in combinations(row, 2)),
                         {pair: 3 for pair in combinations(decks, 2)})

    def test_incomplete_games_keep_their_original_outcome_and_reason(self):
        source = schedule([OLD] * 4, {3: "fault", 5: "budget", 7: 1})
        _, games = checked_pod(stream(source))
        self.assertEqual(games[3]["stop"], "fault")
        self.assertEqual(games[5]["stop"], "budget")
        self.assertEqual(games[7]["outcome"], {"winner": 1})
        source[-1]["complete"] = True
        with self.assertRaises(ValueError):
            checked_pod(stream(source))

    def test_duplicate_decks_or_less_than_eight_slots_do_not_qualify(self):
        for bad in ["abc", "aabcdefg", "abcdefghi"]:
            with self.assertRaises(ValueError):
                list(pods(bad))
