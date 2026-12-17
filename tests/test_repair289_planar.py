import unittest
from types import SimpleNamespace

from quorune.planar import PlanarSetup
from quorune.rules.variant_spec import Variant, VariantSpec
from tests.test_impl255_01 import prepare
from tests import test_repair274_planar as fixtures


class PlanarControls(unittest.TestCase):
    def test_repair289_planar_PlanarControls_priority(self):
        f = fixtures.PlanarRepair()
        f.setUp()
        f.state.planar_table = f.table
        f.turn(f.b)
        f.state.cards[f.table.deck_for(f.a).placed[0].uid] = object()
        with self.assertRaises(ValueError):
            f.table.stabilize_phenomena(f.host)
        self.assertIs(f.state.planar_table, f.table)
        del f.state.cards[f.table.deck_for(f.a).placed[0].uid]
        self.assertFalse(f.table.stabilize_phenomena(f.host))
        current = f.state.planar_table
        self.assertEqual(current.planes.control.seat, f.b)
        self.assertEqual(current.deck_for(f.a), f.table.deck_for(f.a))
        self.assertEqual(current.walks, ())

    def test_repair289_planar_PlanarControls_pass(self):
        ring = tuple("ABCDEFGH")
        plan = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
        state = SimpleNamespace(started=False, pending_decision=None, current_turn=None,
                                turn_order=plan.turn_order,
                                players={s: SimpleNamespace(mulligan_status="kept") for s in ring})
        opened = PlanarSetup.open_melee(plan, state)
        first, second = opened.sources()
        with self.assertRaises(ValueError):
            opened.finish_marker(99)
        moved = opened.finish_marker(1)
        self.assertEqual(moved.sources()[0].ref, first.ref)
        holder = moved.holders[0]
        self.assertNotEqual(holder, first.controller)
        self.assertEqual(moved.sources()[0].controller, holder)
        with self.assertRaises(ValueError):
            moved.reduce_on_exit(first.controller)
        reduced = moved.reduce_on_exit(holder)
        self.assertEqual(reduced.sources(), (second,))
        original = next(z for z in opened.zones if z.owner == first.controller)
        zone = next(z for z in reduced.zones if z.owner == first.controller)
        self.assertEqual(zone.deck, original.deck + original.placed)
        self.assertFalse(zone.placed)
        self.assertEqual(opened.sources(), (first, second))
        self.assertEqual(opened.finish_marker(1).reduce_on_exit(holder), reduced)
