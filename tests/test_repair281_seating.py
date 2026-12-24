import unittest
from dataclasses import replace

from quorune.rules.variant_spec import Variant, VariantSpec
from tests.test_impl255_01 import prepare


class SeatingTests(unittest.TestCase):
    def test_setup(self):
        names = tuple("ABCDEFGH")
        with self.assertRaises(ValueError):
            prepare(names[:3], VariantSpec.resolve(Variant.GRAND_MELEE, names[:3]))
        setup = prepare(names, Variant.GRAND_MELEE)
        turns = setup.melee_turns()
        self.assertEqual(turns, setup.multiplayer.melee_turns(setup.first, planechase=True))
        self.assertEqual(turns.holders, setup.turn_order[::4])
        self.assertEqual(turns.defenders(1), (setup.turn_order[1],))
        self.assertFalse(setup.attack_multiple or setup.multiplayer.deploy)
        self.assertEqual(len(setup.opening.opponents(setup.first)), 7)
        with self.assertRaises(ValueError):
            VariantSpec.resolve(Variant.FREE_FOR_ALL, names).melee_turns(names[0])

    def test_repair281_seating_SeatingTests_restore(self):
        start = prepare(tuple("ABCDEFGHIJKL"), Variant.GRAND_MELEE).melee_turns()
        waiting = start.end(1)
        resumed = waiting.end(2)
        self.assertEqual(resumed.defenders(1), (start.live[2],))
        gone = start.depart((start.live[1],))
        self.assertEqual(gone.markers[0].removals, 1)
        self.assertEqual(gone.defenders(1), ())
        refreshed = gone.end(2)
        # No new turn started (CR 807.4h): marker 2 waits at distance 2 from marker 3.
        self.assertEqual(refreshed.defenders(1), ())
        stale = replace(refreshed.markers[0], turn=replace(refreshed.markers[0].turn, seats=refreshed.live))
        for bad in (replace(refreshed, markers=(stale, *refreshed.markers[1:])),
                    replace(start, ring=start.ring[::-1], live=start.live[::-1],
                            range_ring=start.range_ring[::-1], deferred=start.deferred[::-1]),
                    replace(start, markers=start.markers[:-1])):
            with self.assertRaises(ValueError):
                bad.defenders(1)
            with self.assertRaises(ValueError):
                bad.end(1)
            with self.assertRaises(ValueError):
                _ = bad.holders
        self.assertEqual(refreshed, start.depart((start.live[1],)).end(2))
