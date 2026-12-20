import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.model import TurnEntry
from quorune.planar import PlanarSetup
from quorune.rules.planes import Ability, PlanarAbility, Position
from quorune.team import TeamLedger
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from tests import test_planar_roll as rolls


def cards(size, phenomena=0):
    return tuple(Card(f"hidden-{i}", f"English {i}",
                      Kind.PHENOMENON if i < phenomena else Kind.PLANE, True)
                 for i in range(size))


class PlanarRepair(unittest.TestCase):
    def setUp(self):
        fixture = rolls.PlanarRollTests()
        fixture.setUp()
        self.table, self.host = fixture.table, fixture.host
        self.a, self.b, self.c, self.d = self.table.plan.turn_order
        self.state = self.host.state

    def unopened(self):
        self.state.started = False
        self.state.current_turn = None
        zone = self.table.deck_for(self.a)
        return self.table.plan.with_zone(replace(zone, deck=zone.placed + zone.deck, placed=()))

    def turn(self, seat):
        self.state.started = True
        self.state.current_turn = TurnEntry("next", seat)
        self.state.turn_sequence += 1
        self.state.active_player = self.state.priority_player = seat

    def test_opening(self):
        plan = self.unopened()
        zone = next(z for z in plan.command if z.owner == self.a)
        deck = cards(10, 2)
        plan = plan.with_zone(replace(zone, deck=deck))
        self.state.pending_decision = object()
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(plan, self.state)
        self.state.pending_decision = None
        table = PlanarSetup.open_table(plan, self.state)
        self.assertEqual(table.deck_for(self.a).deck, deck[3:] + deck[:2])
        self.assertEqual(table.deck_for(self.a).placed, (deck[2],))
        self.assertFalse(table.walks)

    def test_catalog(self):
        plan = self.unopened()
        slots = tuple(PlanarAbility(path.name, path) for path in Ability)
        printed = {card.uid: slots for zone in plan.command for card in zone.deck}
        table = PlanarSetup.open_table(plan, self.state, printed=printed)
        self.turn(self.b)
        for path in Ability:
            grant, = table.grants(self.state, path)
            self.assertEqual(grant.source.controller, self.b)
            self.assertEqual(grant.source.ref.uid, table.deck_for(self.a).placed[0].uid)
        with self.assertRaises(ValueError):
            table.instruct_walk(self.host, self.a)
        walked = table.instruct_walk(self.host, self.b)
        self.assertEqual(walked.walks[0].origins, (grant.source.ref,))
        self.assertEqual(walked.walks[0].destination.uid, table.deck_for(self.b).deck[0].uid)
        with self.assertRaises(ValueError):
            walked.planes.activation(grant.source, "ACTIVATED")
        self.assertEqual(next(c.ref.generation for c in walked.planes.cards
                              if c.ref.uid == grant.source.ref.uid), 1)
        self.state.config = replace(self.state.config, format_name="commander")
        with self.assertRaises(ValueError):
            walked.grants(self.state, Ability.STATIC)

    def test_multiple(self):
        zone = self.table.deck_for(self.a)
        second = zone.deck[0].uid
        ref = self.table._ref(second, Position.DECK)
        table = replace(self.table, plan=self.table.plan.with_zone(zone.reveal_after(0)),
                        planes=self.table.planes.transition(ref, Position.FACE_UP))
        for orders in (None, {self.a: (second, second)}):
            with self.assertRaises(ValueError):
                table.instruct_walk(self.host, self.a, orders=orders)
        order = (second, zone.placed[0].uid)
        result = table.instruct_walk(self.host, self.a, orders={self.a: order})
        self.assertEqual({r.uid for r in result.walks[0].origins}, set(order))
        self.assertEqual(tuple(c.uid for c in result.deck_for(self.a).deck[-2:]), order)
        self.assertFalse(table.walks)

    def test_causes(self):
        with patch(rolls.SAMPLE, return_value=2):
            table, host = self.table.forced(self.host, self.a)
        walked, _ = table.resolve_walk(host, host.state.stack[-1].stack_id)
        self.assertEqual(walked.walks[0].cause, "trigger")
        result, _ = table.depart(host, (self.a, self.b))
        self.assertEqual(result.walks[0].cause, "departure")
        self.assertEqual(result.walks[0].controller, self.c)
        self.assertEqual(result.walks[0].destination.uid, table.deck_for(self.c).deck[0].uid)
        hidden, _ = table.depart(host, (self.b,))
        self.assertFalse(hidden.walks)
        zone = table.deck_for(self.a)
        top = replace(zone.deck[0], kind=Kind.PHENOMENON)
        table = replace(table, plan=table.plan.with_zone(replace(zone, deck=(top,) + zone.deck[1:])),
                        planes=replace(table.planes, cards=tuple(
                            replace(c, phenomenon=True) if c.ref.uid == top.uid else c
                            for c in table.planes.cards)))
        walked = table.instruct_walk(host, self.a)
        self.assertTrue(walked.walks[0].encounter)
        result = walked.before_priority(host, pending=())
        self.assertEqual(result.walks[-1].origins, (walked.walks[0].destination,))
        self.assertEqual(result.walks[-1].cause, "phenomenon")

    def test_repair274_planar_PlanarRepair_shared(self):
        self.assertIsNone(self.table.offer(self.state, self.b))
        ledger = TeamLedger(((self.a, self.b), (self.c, self.d)))
        table = PlanarSetup.open_table(self.unopened(), self.state, ledger=ledger)
        self.turn(self.b)
        self.assertEqual(table.offer(self.state, self.a), 0)
        self.assertIsNone(table.offer(self.state, self.c))
        result, _ = table.depart(self.host, (self.b,))
        self.assertEqual(result.planes.control.seat, self.c)
        self.assertEqual(result.planes.control.order, (self.c, self.d))

    def test_sizes(self):
        for players, size, count in ((3, 30, 6), (5, 40, 10)):
            deck = cards(size, count)
            PlanarSetup._validate_deck(deck, players)
            for bad in (deck[:-1], cards(size, count + 1),
                        deck[:-1] + (replace(deck[-1], english_name=deck[0].english_name),)):
                with self.assertRaises(ValueError):
                    PlanarSetup._validate_deck(bad, players)

    def test_repair274_planar_PlanarRepair_communal(self):
        self.assertIsNot(self.table.deck_for(self.a), self.table.deck_for(self.b))
        plan = self.unopened()
        seats = tuple(Seat(z.owner) for z in plan.command)
        def open_deck():
            return PlanarSetup.open_communal(seats, cards(40), plan.die, self.state)
        saved_clock = self.state.timestamp_sequence
        table = open_deck()
        self.state.timestamp_sequence = saved_clock
        self.assertEqual(table, open_deck())
        self.assertNotIn("hidden-", repr(table))
        self.turn(self.b)
        current = table.begin_turn(self.state)
        self.assertEqual({c.owner for c in current.planes.cards}, {self.b})
        self.assertIs(current.deck_for(self.a), current.deck_for(self.b))
        self.assertEqual(current.deck_for(self.b).deck, table.deck_for(self.a).deck)
        result, _ = current.depart(self.host, (self.b,))
        self.assertFalse(result.walks)
        self.assertEqual({c.owner for c in result.planes.cards}, {self.c})
        self.turn(self.c)
        walked = result.instruct_walk(self.host, self.c)
        self.assertEqual(walked.walks[0].destination.uid, table.deck_for(self.a).deck[0].uid)

    def test_schemes(self):
        from quorune.schemes import SchemeEngine, SchemeText
        from tests.test_schemes import table
        for profile, minimum, copies in ((Profile.ARCHENEMY, 20, 2),
                                         (Profile.ARCHENEMY_COMMANDER, 10, 1)):
            deck = tuple(Card(str(i), f"Scheme {i // copies}", Kind.SCHEME, True)
                         for i in range(minimum))
            def resolve(group):
                return VariantSetup.resolve(profile, (Seat("A", group), Seat("B"), Seat("C"), Seat("D")),
                                            21, archenemy="A")
            resolve(deck)
            for bad in (deck[:-1], deck[:-1] + (cards(1)[0],),
                        deck[:-1] + (replace(deck[-1], english_name=deck[0].english_name),)):
                with self.assertRaises(ValueError):
                    resolve(bad)
        host = table()
        plan = host.schemes.plan
        zone = next(z for z in plan.command if z.deck)
        plan = plan.with_zone(replace(zone, deck=zone.deck[:-1]))
        catalog = {c.uid: SchemeText(False, ()) for c in zone.deck[:-1]}
        with self.assertRaises(ValueError):
            SchemeEngine(None, host.state, plan=plan, catalog=catalog)
