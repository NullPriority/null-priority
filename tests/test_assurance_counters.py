"""Boundary witnesses for counter rules on the shared state and zone owners."""

import unittest

import common  # Configure repository imports.
from quorune.state_based_actions import (
    PermanentSnapshot,
    StateBasedActionBatch,
    evaluate_permanent_state_based_actions,
    evaluate_state_based_actions,
)


class CounterBoundaryTests(unittest.TestCase):
    def assert_batch(self, rows, expected):
        for order in (rows, rows[::-1]):
            with self.subTest(order=tuple(row.object_id for row in order)):
                self.assertEqual(expected, evaluate_permanent_state_based_actions(order))
                self.assertEqual(expected, evaluate_state_based_actions(permanents=order, objects=()))

    def test_pair_minimum_is_per_permanent_and_kind(self):
        rows = (
            PermanentSnapshot("a", counters={"+1/+1": 5, "-1/-1": 3}),
            PermanentSnapshot("b", counters={"+1/+1": 1, "-1/-1": 6}),
            PermanentSnapshot("c", counters={"+1/+1": 2, "-1/-1": 2}),
            PermanentSnapshot("d", counters={"+1/+1": 1, "-0/-1": 1}),
            PermanentSnapshot("e", counters={"-1/-1": 1}),
            PermanentSnapshot("f", counters={"+1/+1": 4, "-1/-1": 4}, phased_out=True),
        )
        self.assert_batch(rows, StateBasedActionBatch(
            counter_pairs_to_remove=(("a", 3), ("b", 1), ("c", 2)),
        ))

    def test_maximum_removes_excess_only_for_bound_kinds(self):
        rows = (
            PermanentSnapshot("a", counters={"charge": 7, "stun": 2, "dream": 9},
                              counter_maximums={"charge": 3, "stun": 0}),
            PermanentSnapshot("b", counters={"charge": 3}, counter_maximums={"charge": 3}),
            PermanentSnapshot("c", counters={"charge": 2}, counter_maximums={"charge": 3}),
            PermanentSnapshot("d", counters={"charge": 7}),
            PermanentSnapshot("e", counters={"charge": 7}, counter_maximums={"charge": 3},
                              phased_out=True),
        )
        self.assert_batch(rows, StateBasedActionBatch(
            counter_maximums_to_remove=(("a", "charge", 4), ("a", "stun", 2)),
        ))
