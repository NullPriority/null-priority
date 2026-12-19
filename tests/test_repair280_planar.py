import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.model import StackItem
from quorune.planar import PlanarSetup, MeleeOpening
from quorune.rules.planes import Ability, PlanarAbility, PlanarGrant, Position
from quorune.team import TeamLedger
from tests import test_repair274_planar as fixtures


class PlanarChecks(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PlanarRepair()
        self.f.setUp()

    def test_repair280_planar_PlanarChecks_departure(self):
        f = self.f
        zone = f.table.deck_for(f.b)
        ref = f.table._ref(zone.deck[0].uid, Position.DECK)
        table = replace(f.table, plan=f.table.plan.with_zone(zone.reveal_after(0)),
                        planes=f.table.planes.transition(ref, Position.FACE_UP))
        f.state.planar_table = table
        with self.assertRaises(ValueError):
            table.depart(f.host, (f.a,), orders={f.b: ()})
        result, staged = table.depart(f.host, (f.a,))
        self.assertIs(f.state.planar_table, table)
        self.assertIs(staged.state.planar_table, result)
        self.assertEqual(result, table.depart(f.host, (f.a,))[0])
        event, = result.walks
        self.assertEqual(event.controller, f.b)
        first, = f.table.planes.sources(Ability.STATIC)
        self.assertEqual(event.origins, (first.ref, ref))
        self.assertEqual(result.deck_for(f.b).deck[-1], zone.deck[0])
        self.assertEqual(result.deck_for(f.b).placed, (zone.deck[1],))
        self.assertEqual(result._ref(ref.uid, Position.DECK).generation, 1)

    def test_repair280_planar_PlanarChecks_pairs(self):
        f = self.f
        plan = f.unopened()
        pairs = ((f.a, f.b), (f.c, f.d))
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(plan, f.state, ledger=TeamLedger(tuple(map(list, pairs))))
        table = PlanarSetup.open_table(plan, f.state, ledger=TeamLedger(pairs))
        f.turn(f.b)
        f.state.planar_table = table
        source, = table.planes.sources(Ability.TRIGGERED)
        grant = PlanarGrant(source, PlanarAbility("test", Ability.TRIGGERED))
        self.assertEqual(table.recipients(grant), pairs[0])
        with self.assertRaises(ValueError):
            table.recipients(replace(grant, source=replace(source, controller=f.b)))
        with self.assertRaises(ValueError):
            table.before_priority(f.host, pending=(replace(grant, source=replace(
                source, ref=replace(source.ref, generation=1))),))
        self.assertEqual(table.offer(f.state, f.a), 0)
        self.assertEqual(table.offer(f.state, f.b), 0)
        self.assertIsNone(table.offer(f.state, f.c))

    def test_repair280_planar_PlanarChecks_opening(self):
        f = self.f
        opening = MeleeOpening(f.table.plan.turn_order, (f.a,), f.table.plan.command)
        self.assertEqual(opening.sources()[0].controller, f.a)
        self.assertFalse(opening.reduce_on_exit(f.a).sources())
        with self.assertRaises(ValueError):
            replace(opening, holders=(f.b,)).reduce_on_exit(f.b)
        plan = f.unopened()
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(replace(plan, command=plan.command[:-1]), f.state)

    def test_repair280_planar_PlanarChecks_collision(self):
        f = self.f
        key = "planar:1:1"
        f.state.stack.append(StackItem(key, key, "triggered_ability", f.a, "Other"))
        with patch(fixtures.rolls.SAMPLE, return_value=2):
            with self.assertRaises(ValueError):
                f.table.forced(f.host, f.a)
            self.assertEqual(len(f.state.stack), 1)
            f.state.stack.clear()
            table, staged = f.table.forced(f.host, f.a)
        self.assertEqual(staged.state.stack[0].stack_id, key)
        self.assertEqual(table.events[0].trigger_id, key)
        self.assertFalse(f.state.stack)
