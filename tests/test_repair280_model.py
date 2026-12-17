import unittest
from dataclasses import replace

from quorune.model import GameConfig, GameState, MarkerPlan, PlayerState, StackItem
from quorune.rules.variant_spec import Variant
from tests.test_impl255_01 import prepare


class ModelTests(unittest.TestCase):
    def test_repair280_model_ModelTests_restore(self):
        for count in (11, 12):
            start = prepare(tuple("ABCDEFGHIJKL"[:count]), Variant.GRAND_MELEE).melee_turns()
            plan = start.marker_plan()
            self.assertEqual(tuple(plan.markers), tuple(range(1, count // 4 + 1)))
            self.assertEqual(start.holders, tuple(start.live[i * 4] for i in range(count // 4)))
            for bad in (replace(start, markers=start.markers[:-1]),
                        replace(start, markers=start.markers + start.markers[:1]),
                        replace(start, deferred=start.deferred * 2),
                        replace(start, range_ring=start.live[::-1]),
                        replace(start, markers=(replace(start.markers[0], sequence=True),
                                                *start.markers[1:]))):
                with self.assertRaises(ValueError):
                    bad.marker_plan()
            waiting = start.end(1)
            self.assertFalse(waiting.marker_plan().markers[1].active)
            self.assertEqual(waiting.markers[1], start.markers[1])
            self.assertTrue(waiting.end(2).marker_plan().markers[1].active)

    def test_repair280_model_ModelTests_pending(self):
        start = prepare(tuple("ABCDEFGHIJKL"), Variant.GRAND_MELEE).melee_turns()
        s = start.live
        gone = start.depart((s[9], s[1]))
        self.assertEqual(gone, start.depart((s[1], s[9])))
        self.assertEqual([m.removals for m in gone.markers], [1, 0, 0])
        self.assertEqual(gone.range_ring, s)
        self.assertEqual(gone.depart((s[3],)).end(1).holders, (s[4], s[8]))
        cascade = start.depart(s[1:4] + s[5:7]).end(1)
        cascade.marker_plan().validate()
        self.assertEqual(cascade.markers[-1].removals, 1)
        self.assertEqual(cascade.end(3).holders, (s[4],))

    def test_extras(self):
        plan = MarkerPlan.confirmed(tuple("ABCDEFGHIJKLM"))
        plan.depart(("B",))
        plan.grant_extra("A")
        plan.finish(1)
        self.assertTrue(plan.markers[1].waiting_extra)
        plan.finish(2)
        self.assertTrue(plan.markers[1].extra)
        self.assertEqual(plan.range_ring, plan.live)
        plan.grant_extra("C")
        plan.finish(1)
        self.assertFalse(plan.markers[1].extra)
        plan.finish(3)
        plan.finish(2)
        self.assertTrue(plan.markers[1].normal_due)
        plan.finish(1)
        self.assertEqual(plan.markers[1].holder, "C")
        self.assertFalse(plan.markers[1].extra)

    def test_repair280_model_ModelTests_priority(self):
        plan = MarkerPlan.confirmed(tuple("ABCDEFGHIJKL"))
        plan.give_priority(1, "B")
        plan.push(StackItem("one", "one", "spell", "B", "bridge"))
        plan.give_priority(1, "C")
        plan.resolve_top(1)
        self.assertIsNone(plan.markers[1].priority)
        with self.assertRaises(ValueError):
            plan.push(StackItem("two", "two", "spell", "C", "invalid"))

    def test_repair280_model_ModelTests_life(self):
        state = GameState("life", GameConfig(), {s: PlayerState(s, s) for s in "AB"},
                          {}, {}, {s: [] for s in "AB"}, list("AB"), None, None)
        self.assertNotIn("departed_life", state.to_dict())
        state.players["B"].in_game = False
        state.departed_life["B"] = -2
        raw = state.to_dict()
        restored = GameState.from_dict(raw)
        self.assertEqual(restored.departed_life, {"B": -2})
        for bad in ({"A": 10}, {"B": True}, {"Z": 10}, None):
            with self.assertRaises(ValueError):
                GameState.from_dict(dict(raw, departed_life=bad))
