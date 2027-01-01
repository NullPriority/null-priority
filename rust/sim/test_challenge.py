"""The paired benchmark compares the original input slot through rotations."""
import unittest

from challenge import schedule, timing


class Challenges(unittest.TestCase):
    def test_one_slot_remains_isolated(self):
        left, right = schedule(baseline="A", candidate="B", focus=2)
        self.assertEqual(left, ["A"] * 4)
        self.assertEqual(right, ["A", "A", "B", "A"])
        with self.assertRaises(ValueError):
            schedule(baseline="A", candidate="A", focus=None)

    def test_crossover_preserves_equal_exposure(self):
        a, b = schedule(baseline="A", candidate="B", focus=None)
        self.assertEqual([a.count("A"), b.count("A")], [2, 2])
        self.assertTrue(all(x != y for x, y in zip(a, b)))

    def test_timing_does_not_reward_failures(self):
        game = dict(stop="terminal", decisions=30, execution_ms=800, game_ms=1000)
        stats = timing([game, dict(game, game_ms=500), dict(stop="fault"), dict(stop="budget")], 1000)
        self.assertEqual(stats["attempts"], 4)
        self.assertEqual(stats["terminal"], 2)
        self.assertEqual(stats["above_or_at_limit"], 1)
        self.assertEqual(stats["median_ms"], 750)
        self.assertEqual(stats["p95_ms"], 1000)
        self.assertEqual(stats["decisions_per_second"], 37.5)
        with self.assertRaises(ValueError):
            timing([dict(game, game_ms=float("nan"))], 1000)
        self.assertIsNone(timing([dict(stop="budget")], 1000)["median_ms"])
