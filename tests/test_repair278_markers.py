import unittest

from quorune.rules.variant_spec import Variant
from tests.test_impl255_01 import prepare


class MarkerDispatchTests(unittest.TestCase):
    def opening(self, count=12):
        return prepare(tuple("ABCDEFGHIJKL"[:count]), Variant.GRAND_MELEE)

    def test_repair278_markers_MarkerDispatchTests_draw(self):
        setup = self.opening(10)
        turns = setup.melee_turns()
        self.assertEqual(turns, self.opening(10).melee_turns())
        self.assertNotEqual(setup.multiplayer.seats, tuple("ABCDEFGHIJ"))
        self.assertEqual(turns.live, setup.turn_order)
        self.assertEqual(turns.holders, (turns.live[0], turns.live[4]))
        self.assertFalse(setup.view()["deploy"])
        self.assertFalse(setup.attack_multiple)
        self.assertEqual(len(setup.opening.opponents(setup.first)), 9)
        self.assertEqual(turns.defenders(1), (turns.live[1],))
        self.assertFalse(setup.opening.influence.reaches(setup.first, turns.live[2]))
        for zone in setup.command:
            self.assertTrue(all(card.uid.startswith(f"unseen-{zone.owner}-") for card in zone.deck))
        self.assertNotIn("unseen-", repr(turns))
        with self.assertRaises(ValueError):
            self.opening(3)

    def test_repair278_markers_MarkerDispatchTests_extra(self):
        start = self.opening().melee_turns()
        self.assertEqual(start.holders, start.live[::4])
        extra = start.grant_extra(start.live[0]).end(1)
        self.assertTrue(extra.markers[0].extra)
        self.assertEqual(extra.holders, start.holders)
        self.assertEqual([m.sequence for m in extra.markers], [2, 1, 1])
        waiting = extra.end(1)
        with self.assertRaises(ValueError):
            waiting.end(1)
        self.assertEqual(waiting.end(2).defenders(1), (start.live[2],))
        self.assertEqual(start, self.opening().melee_turns())
        with self.assertRaises(ValueError):
            start.grant_extra("unknown")

    def test_refresh(self):
        start = self.opening(11).melee_turns()
        gone = start.depart((start.live[1],))
        self.assertEqual(gone.defenders(1), ())
        self.assertEqual(gone.end(2).defenders(1), (start.live[2],))
        self.assertEqual(gone.defenders(1), ())
        with self.assertRaises(ValueError):
            gone.depart((start.live[1],))

    def test_designate(self):
        start = self.opening().melee_turns()
        s = start.live
        state = start.depart((s[4],))
        self.assertEqual([m.removals for m in state.markers], [1, 0, 0])
        self.assertEqual(state.depart((s[5],)).end(1).holders, (s[4], s[8]))
        cascade = start.depart(s[1:4] + s[5:7]).end(1)
        self.assertEqual(cascade.markers[-1].removals, 1)
        self.assertEqual(cascade.end(3).holders, (s[4],))
