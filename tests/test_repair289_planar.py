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
        # CR 807.4c/e: holder was waiting, so marker 1 passes left while
        # marker 2 is designated for removal at the end of its turn.
        next_holder = reduced.holders[0]
        self.assertNotEqual(next_holder, holder)
        self.assertEqual(reduced.sources()[0].ref, first.ref)
        self.assertEqual(reduced.sources()[0].controller, next_holder)
        self.assertEqual(reduced.sources()[1], second)
        self.assertEqual(reduced.marker_plan.markers[2].removals, 1)
        original = next(z for z in opened.zones if z.owner == first.controller)
        zone = next(z for z in reduced.zones if z.owner == first.controller)
        self.assertEqual(zone.placed, original.placed)
        self.assertEqual(opened.sources(), (first, second))
        self.assertEqual(opened.finish_marker(1).reduce_on_exit(holder), reduced)

    def test_reduce_on_exit_bottoms_removed_marker_plane(self):
        from unittest.mock import patch

        ring = tuple("ABCDEFGH")
        plan = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
        state = SimpleNamespace(started=False, pending_decision=None, current_turn=None,
                                turn_order=plan.turn_order,
                                players={s: SimpleNamespace(mulligan_status="kept") for s in ring})
        opened = PlanarSetup.open_melee(plan, state)
        moved = opened.finish_marker(1)
        holder = moved.holders[0]  # waiting marker 1 holder (owner != holder)
        removed_owner = moved._owners()[1]  # marker 2 owner (distinct from marker 1's owner)
        original_zone = next(z for z in moved.zones if z.owner == removed_owner)
        orig_depart = type(moved.marker_plan).depart

        def drop_second(self_sched, seats):
            orig_depart(self_sched, seats)
            # Simulate scheduler removing marker 2 (distinct from departing holder's owner).
            self_sched.markers.pop(2)
            self_sched.markers[1].holder = next(s for s in self_sched.live if s not in seats)

        with (patch.object(type(moved.marker_plan), "depart", drop_second),
              patch.object(type(moved.marker_plan), "live_holders",
                           lambda s: tuple(s.markers[k].holder for k in sorted(s.markers)))):
            reduced = moved.reduce_on_exit(holder)
        self.assertEqual(len(reduced.holders), 1)
        self.assertEqual(reduced._owners(), (moved._owners()[0],))
        after_zone = next(z for z in reduced.zones if z.owner == removed_owner)
        self.assertEqual(after_zone.placed, ())
