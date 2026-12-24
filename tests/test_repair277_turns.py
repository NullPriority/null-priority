import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.model import StackItem
from quorune.rules.planes import Ability
from quorune.variant_setup import Kind
from tests import test_planar_roll as rolls
from tests import test_repair274_planar as repair
from tests import test_repair274_planar_host as hosts


class AttachedTurns(unittest.TestCase):
    def setUp(self):
        fixture = hosts.PlanarHostTests()
        fixture.setUp()
        self.table, self.host = fixture.table, fixture.engine
        self.state = self.host.state
        self.a, self.b, self.c, self.d = self.table.plan.turn_order

    def test_roll(self):
        for face in (1, 2, 3):
            with patch(rolls.SAMPLE, return_value=face):
                self.assertIsNone(self.table.offer(self.state, self.b, team=(self.a, self.b)))
                table, staged = self.table.forced(self.host, self.a)
                self.assertIs(staged.state.planar_table, table)
                self.assertIs(staged.card_db, self.host.card_db)
                self.assertIsNone(self.table.offer(staged.state, self.a))
                self.assertEqual(bool(table.events[-1].chaos), face == 1)
                if face == 2:
                    table.commit_walk(staged, staged.state.stack[-1])
                    self.assertFalse(staged.state.stack)
                    self.assertEqual(staged.state.planar_table.walks[-1].cause, "trigger")
                else:
                    self.assertEqual(table.offer(staged.state, self.a), 0)
        self.assertFalse(self.state.stack)

    def test_repair277_turns_AttachedTurns_departure(self):
        with patch(rolls.SAMPLE, return_value=2):
            table, staged = self.table.forced(self.host, self.a)
        trigger = staged.state.stack[-1]
        trigger.controller = self.b
        with self.assertRaises(ValueError):
            table.commit_departure(staged, (self.b,))
        self.assertIs(staged.state.planar_table, table)
        self.assertIs(staged.state.stack[-1], trigger)
        trigger.controller = self.a
        table.commit_departure(staged, (self.b,))
        # CR 901.10a: self.b owns only face-down deck cards, so C-9's planeswalk stays.
        self.assertEqual([trigger], staged.state.stack)
        self.assertFalse(staged.state.planar_table.walks)
        # When the owner of the face-up plane (self.a) departs, planeswalk is removed.
        staged.state.planar_table.commit_departure(staged, (self.a,))
        self.assertFalse(staged.state.stack)
        self.assertEqual(staged.state.planar_table.walks[-1].cause, "departure")

    def test_encounter(self):
        zone = self.table.deck_for(self.a)
        top = replace(zone.deck[0], kind=Kind.PHENOMENON)
        table = replace(self.table,
                        plan=self.table.plan.with_zone(replace(zone, deck=(top,) + zone.deck[1:])),
                        planes=replace(self.table.planes, cards=tuple(
                            replace(c, phenomenon=True) if c.ref.uid == top.uid else c
                            for c in self.table.planes.cards)))
        self.state.planar_table = table
        origin = table.planes.sources(Ability.STATIC)[0].ref
        walked = table.instruct_walk(self.host, self.a)
        self.assertIs(self.state.planar_table, walked)
        self.assertEqual(walked.walks[-1].origins, (origin,))
        self.assertEqual(next(c.ref.generation for c in walked.planes.cards
                              if c.ref.uid == origin.uid), origin.generation + 1)
        with self.assertRaises(ValueError):
            table.instruct_walk(self.host, self.a)
        item = StackItem("x", "x", "triggered_ability", self.a, "Encounter",
                         source_object_id=top.uid, context={"planar_generation": 0})
        self.state.stack.append(item)
        self.assertIs(walked.before_priority(self.host, pending=()), walked)
        _, staged = walked.depart(self.host, (self.a,))
        self.assertEqual(staged.state.stack[-1].controller, self.b)
        self.assertEqual(item.controller, self.a)
        self.state.stack.pop()
        result = walked.before_priority(self.host, pending=())
        self.assertIs(self.state.planar_table, result)
        self.assertEqual(result.walks[-1].origins, (walked.walks[-1].destination,))

    def test_repair277_turns_AttachedTurns_communal(self):
        fixture = repair.PlanarRepair()
        fixture.setUp()
        plan = fixture.unopened()
        seats = tuple(repair.Seat(z.owner) for z in plan.command)
        table = repair.PlanarSetup.open_communal(seats, repair.cards(40), plan.die, fixture.state)
        fixture.turn(self.a)
        fixture.state.planar_table = table
        table.commit_departure(fixture.host, (self.a,))
        result = fixture.state.planar_table
        self.assertEqual({c.owner for c in result.planes.cards}, {self.b})
        self.assertIs(result.deck_for(self.b), result.deck_for(self.c))
        self.assertEqual(result.deck_for(self.c).deck, table.deck_for(self.a).deck)
