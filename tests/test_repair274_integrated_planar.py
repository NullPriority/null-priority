import unittest
from copy import deepcopy
from unittest.mock import patch

from quorune.planar import PlanarSetup
from quorune.variant_setup import Profile, Seat, VariantSetup
from tests import test_repair274_planar as fixtures


class IntegratedPlanar(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PlanarRepair()
        self.f.setUp()

    def test_repair274_integrated_planar_IntegratedPlanar_departure(self):
        f = self.f
        f.state.planar_table = f.table
        with patch(fixtures.rolls.SAMPLE, return_value=2):
            table, host = f.table.forced(f.host, f.a)
        self.assertIs(host.state.planar_table, table)
        trigger = host.state.stack[-1].stack_id
        table.commit_departure(host, (f.b,))
        self.assertEqual(host.state.stack[-1].stack_id, trigger)
        self.assertFalse(host.state.planar_table.events[-1].resolved)
        with self.assertRaises(ValueError):
            table.commit_departure(host, (f.a,))
        host.state.players[f.b].in_game = False
        host.state.planar_table.commit_departure(host, (f.a,))
        self.assertFalse(host.state.stack)
        self.assertEqual(host.state.planar_table.walks[-1].controller, f.c)
        self.assertFalse(f.state.stack)

    def test_communal(self):
        f = self.f
        plan = f.unopened()
        seats = tuple(Seat(z.owner) for z in plan.command)

        def prepare(deck):
            return VariantSetup.resolve(Profile.PLANECHASE, seats, f.state.config.seed,
                                        die=plan.die, communal_deck=deck)

        for invalid in (fixtures.cards(39), fixtures.cards(40, 9)):
            with self.assertRaises(ValueError):
                prepare(invalid)
        shared = prepare(fixtures.cards(40))
        pre_open = deepcopy(f.state)
        table = PlanarSetup.open_table(shared, f.state, communal=True)
        self.assertEqual(table, PlanarSetup.open_communal(
            seats, fixtures.cards(40), plan.die, pre_open))
        expected = table.deck_for(f.d).deck[0].uid
        f.turn(f.b)
        f.state.planar_table = table.begin_turn(f.state)
        with patch(fixtures.rolls.SAMPLE, return_value=2):
            current, host = f.state.planar_table.forced(f.host, f.b)
        self.assertEqual({c.owner for c in current.planes.cards}, {f.b})
        with self.assertRaises(ValueError):
            current.commit_walk(host, object())
        current.commit_walk(host, host.state.stack[-1])
        self.assertEqual(host.state.planar_table.walks[-1].destination.uid, expected)
        self.assertFalse(host.state.stack)
        self.assertNotIn("hidden-", repr(host.state.planar_table))
