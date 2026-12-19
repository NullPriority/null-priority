import random
import unittest

from quorune.model import MarkerPlan, SeatingPlan, StackItem
from quorune.rules.variant_spec import Variant, VariantSpec


class SeatsTests(unittest.TestCase):
    def setUp(self):
        self.names = tuple("abcdefghijkl")
        self.plan = SeatingPlan.sample(self.names, "b", 91)
        self.p = MarkerPlan(self.plan)
        self.s = self.p.live

    def test_seating(self):
        before = random.getstate()
        for variant in (Variant.FREE_FOR_ALL, Variant.GRAND_MELEE):
            spec = VariantSpec.randomized(variant, self.names, starter="b", seed=91)
            self.assertEqual(spec.seats, self.s)
        self.assertEqual(before, random.getstate())
        self.assertEqual(self.s[0], "b")
        self.assertCountEqual(self.s, self.names)
        self.assertGreater(len({SeatingPlan.sample(self.names, "b", i).order[1]
                                for i in range(20)}), 1)
        with self.assertRaises(ValueError):
            SeatingPlan.sample(("a", "b", "a"), "a", 1)
        with self.assertRaises(ValueError):
            SeatingPlan.sample(self.names, "b", True)

    def test_stagger(self):
        p, s = self.p, self.s
        self.assertEqual([(i, t.holder, t.sequence) for i, t in p.markers.items()],
                         [(1, s[0], 1), (2, s[4], 1), (3, s[8], 1)])
        p.finish(1)
        self.assertFalse(p.markers[1].active)
        self.assertEqual(p.markers[2].sequence, 1)
        with self.assertRaises(ValueError):
            p.finish(1)
        p.finish(2)
        self.assertTrue(p.markers[1].active)
        self.assertEqual(p.markers[1].holder, s[1])
        self.assertEqual(p.markers[1].sequence, 2)

    def test_removal(self):
        p, s = self.p, self.s
        p.depart((s[2],))
        p.depart((s[6],))
        self.assertEqual([t.removals for t in p.markers.values()], [1, 0, 0])
        self.assertEqual(p.range_ring, s)
        p.finish(1)
        self.assertNotIn(1, p.markers)
        self.assertEqual(len(p.markers), 2)
        other = MarkerPlan(self.plan)
        other.depart((s[9], s[1]))
        self.assertEqual(other.markers[1].removals, 1)
        with self.assertRaises(ValueError):
            other.depart((s[9],))

    def test_repair274_seats_SeatsTests_departure(self):
        p, s = self.p, self.s
        p.depart((s[4], s[5]))
        self.assertEqual(p.markers[2].holder, s[4])
        self.assertEqual(p.range_ring, s)
        p.finish(2)
        self.assertEqual(p.markers[2].holder, s[6])
        p.finish(1)
        p.finish(3)
        self.assertEqual(p.range_ring, p.live)

    def test_extra(self):
        p, s = self.p, self.s
        p.grant_extra(s[0])
        p.finish(1)
        self.assertTrue(p.markers[1].extra)
        self.assertEqual(p.markers[1].holder, s[0])
        p.grant_extra(s[1])
        p.finish(1)
        p.finish(2)
        self.assertTrue(p.markers[1].extra)
        p.finish(1)
        self.assertFalse(p.markers[1].extra)
        self.assertEqual(p.markers[1].holder, s[1])
        with self.assertRaises(ValueError):
            p.grant_extra("unknown")

    def test_stacks(self):
        p, s = self.p, self.s
        def entry(key, i):
            return StackItem(key, key, "spell", s[i], key)
        p.give_priority(1, s[1])
        p.push(entry("a", 1))
        with self.assertRaises(ValueError):
            p.give_priority(1, s[3])
        p.give_priority(1, s[2])
        p.push(entry("b", 2))
        p.give_priority(1, s[3])
        p.give_priority(2, s[3])
        with self.assertRaises(ValueError):
            p.push(entry("c", 3))
        p.push(entry("c", 3), choice=2)
        with self.assertRaises(ValueError):
            p.push(entry("d", 3), targets=("b", "c"))
        p.push(entry("d", 3), cause="b")
        with self.assertRaises(ValueError):
            p.finish(1)
        self.assertEqual(p.resolve_top(1).stack_id, "d")
        self.assertEqual(p.resolve_top(2).stack_id, "c")
        self.assertEqual(p.resolve_top(1).stack_id, "b")
