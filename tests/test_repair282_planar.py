import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.planar import PlanarSetup
from quorune.rules.planes import Ability, PlanarAbility, PlanarGrant
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.team import TeamLedger
from quorune.variant_setup import Kind
from tests.test_impl255_01 import prepare
from tests import test_repair274_planar as fixtures


class BoundPlanes(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PlanarRepair()
        self.f.setUp()

    def test_repair282_planar_BoundPlanes_start(self):
        f = self.f
        f.unopened()
        f.state.planar_table = f.table
        PlanarSetup.require_start(f.state)
        zone = f.table.deck_for(f.a)
        f.state.cards[zone.placed[0].uid] = object()
        with self.assertRaises(GameRuleError):
            PlanarSetup.require_start(f.state)
        f.state.cards.clear()
        f.state.planar_table = replace(f.table, plan=f.table.plan.with_zone(
            replace(zone, deck=zone.deck[1:])))
        with self.assertRaises(GameRuleError):
            PlanarSetup.require_start(f.state)

    def test_repair282_planar_BoundPlanes_pairs(self):
        f = self.f
        table = PlanarSetup.open_table(f.unopened(), f.state,
                                       ledger=TeamLedger(((f.a, f.b), (f.c, f.d))))
        f.turn(f.b)
        f.state.planar_table = table
        source, = table.planes.sources(Ability.TRIGGERED)
        grant = PlanarGrant(source, PlanarAbility("watch", Ability.TRIGGERED))
        self.assertEqual(table.recipients(grant), (f.a, f.b))
        self.assertEqual(table.offer(f.state, f.b), 0)
        with self.assertRaises(ValueError):
            table.recipients(replace(grant, source=replace(
                source, ref=replace(source.ref, uid=table.deck_for(f.b).deck[0].uid))))
        walked = table.instruct_walk(f.host, f.a)
        self.assertEqual(walked.recipients(grant), (f.a, f.b))
        with self.assertRaises(ValueError):
            replace(walked, walks=()).recipients(grant)

    def test_generation(self):
        f = self.f
        plan = f.unopened()
        zone = f.table.deck_for(f.a)
        top = replace(zone.deck[0], kind=Kind.PHENOMENON)
        plan = plan.with_zone(replace(zone, placed=(), deck=zone.placed + (top,) + zone.deck[1:]))
        table = PlanarSetup.open_table(plan, f.state)
        f.turn(f.a)
        f.state.planar_table = table
        encounter = table.instruct_walk(f.host, f.a)
        item = StackItem("p", "p", "triggered_ability", f.a, "Encounter",
                         source_object_id=top.uid, context={"planar_generation": 0})
        f.state.stack.append(item)
        self.assertFalse(encounter.stabilize_phenomena(f.host))
        away = encounter.instruct_walk(f.host, f.a)
        self.assertEqual(away.walks[-1].origins, (encounter.walks[-1].destination,))
        self.assertEqual(away.depart(f.host, (f.a,))[1].state.stack[0].controller, f.b)
        item.context["planar_generation"] = 1
        with self.assertRaises(ValueError):
            away.commit_departure(f.host, (f.a,))
        self.assertIs(f.state.planar_table, away)
        self.assertEqual(item.controller, f.a)

    def test_markers(self):
        ring = tuple("ABCDEFGH")
        plan = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
        state = SimpleNamespace(started=False, pending_decision=None, current_turn=None,
                                turn_order=plan.turn_order,
                                players={s: SimpleNamespace(mulligan_status="kept") for s in ring})
        opened = PlanarSetup.open_melee(plan, state)
        first, second = opened.holders
        scheduler = opened.marker_plan
        scheduler.give_priority(1, first)
        scheduler.push(StackItem("x", "x", "triggered_ability", first, "Private"))
        self.assertNotIn("Private", repr(opened))
        self.assertFalse(scheduler.markers[2].stack)
        reduced = opened.reduce_on_exit(first)
        self.assertEqual(reduced.sources()[0].controller, second)
        self.assertFalse(reduced.marker_plan.markers[1].stack)
        self.assertEqual(scheduler.resolve_top(1).controller, first)
        scheduler.finish(1)
        with self.assertRaises(ValueError):
            opened.sources()
