"""The optimizer sees prices and relationships, never even a card name or a live rules object."""
from collections import Counter
from copy import deepcopy
from random import getstate
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.local_ai import Budget
from quorune.local_ai_native import _indices, _kernel, rank, search_input
from quorune.local_ai_next import NextPilot
from test_local_ai import choose, decision, position
from test_local_ai_horizon import land, play
from test_local_ai_policy import issue


def projection():
    view = position()
    state = view["state"]
    state["turn"].update(step="main", phase="precombat_main")
    state["players"]["A"].update(life=20, bf=[land("f", "W", "U"), land("u", "U"), land("g", "G")],
        hand=[
            dict(id="source", n="Private name", t="Enchantment", m="{U}", mv=1,
                 forecast={"cast": {"own_cast": True, "cast_types": ["artifact"], "trigger": "spell.cast"}},
                 effects={"cast": {"draw": 1, "_engine": 1}}),
            dict(id="one", t="Artifact", m="{W}", mv=1),
            dict(id="two", t="Artifact", m="{G}", mv=1),
        ])
    request = decision("priority", ["pass", issue("one", price={"W": 1}), issue("two", price={"G": 1}),
                                    issue("source", price={"U": 1})])
    return view, request


def planner_inputs(view, request):
    board = NextPilot().history.read(view, request, True)
    plays = [play("source"), play("one"), play("two")]
    prices = {id(p): Counter({color: 1}) for p, color in zip(plays, "UWG", strict=True)}
    return board, plays, prices


class NativeFrontierTests(TestCase):
    def test_only_detached_numeric_facts_cross_the_extension_boundary(self):
        obs, request = projection()
        before = deepcopy((obs, request))
        state = getstate()
        def numbers(value):
            if isinstance(value, (list, tuple)):
                for part in value:
                    numbers(part)
            else:
                self.assertIs(type(value), int)
        data = search_input(*planner_inputs(obs, request))
        numbers(data)
        self.assertEqual([2, 3, 16], sorted(data[3]))
        self.assertEqual([0, 500, 500], data[5][0])
        self.assertFalse(any(data[5][2]))
        hidden = deepcopy(obs)
        hidden["state"]["players"]["B"].update(hand=[{"id": "opposing-only", "n": "never disclosed"}],
                                               library=["secret order"])
        self.assertEqual(data, search_input(*planner_inputs(hidden, request)))
        self.assertEqual((obs, request), before)
        self.assertEqual(getstate(), state)

    def test_bounds_stop_duplicate_steps_and_invalid_indices(self):
        self.assertEqual([(1, 0)], _indices([
            ([True, 0], 200), ([-1, 1], 200), ([3, 2], 200), ([0, 0], 1), ([1, 0], 3), ([1, 0], 4),
        ], 3, 6))
        self.assertEqual([], _indices([([0, 1], 3)] * 13, 2, 12))
        view, request = projection()
        pilot = NextPilot()
        with patch("quorune.local_ai_native._kernel", return_value=lambda *args: ([], 5000, True)):
            reply = choose(pilot, view, request)
        self.assertIn(reply.action_id, {"source", "one", "two"})
        self.assertEqual(0, pilot.last_metrics["native_nodes"])
        self.assertTrue(pilot.last_metrics["native_skipped"])
        with patch("quorune.local_ai_native._kernel", return_value=None):
            previous = choose(NextPilot(), view, request)
        self.assertEqual(reply.action_id, previous.action_id)

    def test_decision_budget_and_cancellation_reach_the_ranker(self):
        current = planner_inputs(*projection())
        planner = SimpleNamespace(native=True)
        with patch("quorune.local_ai_native._kernel", return_value=lambda *args: self.fail("Unbounded search")):
            self.assertEqual([], rank(*current, Budget(100, 20, lambda: False, False), planner))
            with self.assertRaises(InterruptedError):
                rank(*current, Budget(100, 512, lambda: True, False), planner)

    def test_actual_bounded_ordering_and_engine_payment_recheck(self):
        self.assertIsNotNone(_kernel(), "Rebuild the repository extension for the search tests")
        view, grant = projection()
        budget = Budget(500, 160, lambda: False, False)
        planner = SimpleNamespace(native=True)
        frontier = rank(*planner_inputs(view, grant), budget, planner)
        self.assertLessEqual(planner.native_nodes, 80)
        self.assertEqual("source", frontier[0][0].candidate.action["card"])
        self.assertEqual(3, len(frontier[0]))
        results = []
        for secret in ("concealed1", "concealed2"):
            altered = deepcopy(view)
            altered["state"]["players"]["B"]["hand"] = [dict(id=secret, mv=12, t="Instant")]
            pilot = NextPilot(milliseconds=500)
            reply = choose(pilot, altered, grant)
            results.append((reply.action_id, reply.choices))
            self.assertGreater(pilot.last_metrics["native_nodes"], 0)
            self.assertGreater(pilot.last_metrics["mana_previews"], 0)
            self.assertLessEqual(pilot.last_metrics["expansions"], pilot.max_expansions)
        self.assertEqual(results[0], results[1])
        self.assertEqual("source", results[0][0])
