import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from quorune.model import StackItem
from quorune.rules.planes import Ability
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from tests import test_repair283_planar as teams, test_repair284_planar as catalog
from tests.test_planar_roll import SAMPLE


class PlanarBindings(unittest.TestCase):
    def setUp(self):
        case = catalog.CatalogSession()
        case.setUp()
        self.f, self.table = case.f, case.table

    def test_repair286_planar_PlanarBindings_encounter(self):
        f = self.f
        table = self.table.instruct_walk(f.host, f.a)
        event, = table.walks
        grant, = table.grants(f.state, Ability.TRIGGERED)
        self.assertEqual(event.encounter_grant, grant)
        self.assertEqual(table.recipients(grant), (f.a,))
        self.assertEqual(table.before_priority(f.host, pending=(grant,)), table)
        item = StackItem("e", "e", "triggered_ability", f.b, "Encounter",
                         source_object_id=event.destination.uid, semantic_key="encounter",
                         context={"planar_generation": event.destination.generation})
        f.state.stack.append(item)
        with self.assertRaises(ValueError):
            table.stabilize_phenomena(f.host)
        self.assertIs(f.state.planar_table, table)
        item.controller = f.a
        self.assertFalse(table.stabilize_phenomena(f.host))
        f.state.stack.pop()
        self.assertTrue(table.stabilize_phenomena(f.host))
        self.assertEqual(len(f.state.planar_table.walks), 2)
        bad = replace(table, walks=(replace(event, encounter_grant=None),))
        f.state.planar_table = bad
        with self.assertRaises(ValueError):
            bad.begin_turn(f.state)

    def test_repair286_planar_PlanarBindings_alias(self):
        f = self.f
        zone = self.table.deck_for(f.a)
        for card in (zone.placed[0], zone.deck[0]):
            for attr in ("ref", "object_id"):
                f.state.cards["other"] = SimpleNamespace(**{attr: card.uid})
                with self.assertRaises(ValueError):
                    self.table.instruct_walk(f.host, f.a)
                self.assertIs(f.state.planar_table, self.table)
        f.state.cards.clear()
        self.assertTrue(self.table.instruct_walk(f.host, f.a).walks[-1].encounter)

    def test_repair286_planar_PlanarBindings_avatar(self):
        seats = tuple(Seat(s, (Card(s, s, Kind.VANGUARD, True),)) for s in "AB")
        plan = VariantSetup.resolve(Profile.VANGUARD, seats, 1)
        zone = plan.command[0]
        self.assertEqual(plan.with_zone(zone), plan)
        for bad in (replace(zone, placed=()), replace(zone, deck=zone.placed),
                    replace(zone, placed=plan.command[1].placed)):
            with self.assertRaises(ValueError):
                plan.with_zone(bad)
        with self.assertRaises(ValueError):
            self.table.plan.with_zone(replace(zone, owner=self.f.a))

    @patch(SAMPLE, return_value=1)
    def test_team_history(self, sample):
        case = teams.HostWalk()
        case.setUp()
        f = case.f
        f.turn(f.a)
        table, host = case.table.special(f.host, f.b)
        roll, = table.events
        source, = roll.chaos
        self.assertEqual(source.controller, f.a)
        self.assertEqual(table.offer(host.state, f.a), 0)
        for event in (replace(roll, price=False), replace(roll, price=1),
                      replace(roll, chaos=(source, source)),
                      replace(roll, chaos=(replace(source, controller=f.b),))):
            bad = replace(table, events=(event,))
            host.state.planar_table = bad
            self.assertIsNone(bad.offer(host.state, f.a))
            with self.assertRaises(ValueError):
                bad.commit_departure(host, (f.b,))
            self.assertIs(host.state.planar_table, bad)
        self.assertEqual(sample.call_count, 1)
        host.state.planar_table = table
        table.commit_departure(host, (f.b,))
        self.assertEqual(host.state.planar_table.planes.control.seat, f.c)
