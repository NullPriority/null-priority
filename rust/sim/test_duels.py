"""Matched duel comparisons retain both physical seat assignments."""
import unittest

from duels import schedule, summarize


class Duels(unittest.TestCase):
    def test_symmetric_schedule(self):
        cells = list(schedule(4))
        self.assertEqual(len(set(cells)), 48)
        for index, (a, b, first, pilot) in enumerate(cells):
            self.assertNotEqual(a, b)
            self.assertEqual(cells[index ^ 1], (a, b, first, 1 - pilot))
            self.assertIn((b, a, 1 - first, 1 - pilot), cells)

    @staticmethod
    def pair(a, b, first=0):
        return [dict(slots=[2, 3], first=first, seed=1, challenger=i, winner=w,
                     opening=[[0, "Keep"]], game_ms=50)
                for i, w in enumerate([a, b])]

    def test_changed_winner_and_draw(self):
        games = self.pair(0, 1) + self.pair(1, 0) + self.pair(0, 0, 1) + self.pair(None, 1)
        games[1]["opening"] = [[0, "Mulligan"]]
        games[0]["game_ms"] = 1000
        result = summarize(games)
        self.assertEqual([result[k] for k in ["candidate", "baseline", "draws"]], [4, 3, 1])
        self.assertEqual([result[k] for k in ["won_both", "lost_both"]], [1, 1])
        self.assertEqual([result[k] for k in ["wins_on_play", "wins_on_draw"]], [1, 3])
        self.assertEqual(result["changed_opening_pairs"], 1)
        self.assertEqual(result["over_or_at_second"], 1)

    def test_incomplete_or_changed_schedules_cannot_count(self):
        games = self.pair(0, 1)
        with self.assertRaises(ValueError):
            summarize(games[:1])
        for key, value in (("first", 1), ("seed", 3), ("slots", [3, 2]),
                           ("challenger", 0), ("game_ms", float("inf"))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize([games[0], dict(games[1], **{key: value})])
