import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.planar import PlanarSetup
from quorune.rules.planes import Ability
from quorune.rules.random_selection import RandomMethodAgreement
from quorune.team import TeamLedger
from tests import test_repair274_planar as fixtures, test_repair284_planar as catalog
from tests import test_closure273_20_coins as coins
from tests.test_planar_roll import SAMPLE


class Continuations(unittest.TestCase):
    def test_repair288_planar_Continuations_pending(self):
        case = catalog.CatalogSession()
        case.setUp()
        f = case.f
        table = case.table.instruct_walk(f.host, f.a)
        captured = table.walks[-1].encounter_grant
        f.turn(f.b)
        self.assertEqual(table.grants(f.state, Ability.TRIGGERED), (captured,))
        forged = replace(captured, source=replace(captured.source, controller=f.b))
        with self.assertRaises(ValueError):
            table.before_priority(f.host, pending=(forged,))
        self.assertIs(f.state.planar_table, table)
        current = table.before_priority(f.host, pending=(captured,))
        self.assertEqual(current.planes.control.seat, f.b)
        self.assertEqual(current.recipients(captured), (f.a,))
        self.assertEqual(current.walks, table.walks)
        self.assertTrue(current.stabilize_phenomena(f.host))
        self.assertEqual(f.state.planar_table.walks[-1].controller, f.b)

    @patch(SAMPLE, return_value=4)
    def test_agreed(self, sample):
        f = fixtures.PlanarRepair()
        f.setUp()
        plan = f.unopened()
        votes = dict.fromkeys(plan.turn_order, True)
        for bad in ({}, {**votes, f.a: 1}, {**votes, f.c: False}):
            with self.assertRaises(ValueError):
                PlanarSetup.open_table(plan, f.state, die_votes=bad)
        ledger = TeamLedger(((f.a, f.b), (f.c, f.d)))
        table = PlanarSetup.open_table(plan, f.state, ledger=ledger, die_votes=votes)
        votes.clear()
        f.turn(f.a)
        biased = replace(table, die_method=replace(table.die_method, weights=(2,) + (1,) * 5))
        f.state.planar_table = biased
        with self.assertRaises(ValueError):
            biased.special(f.host, f.b)
        sample.assert_not_called()
        f.state.planar_table = table
        rolled, host = table.special(f.host, f.b)
        event, = rolled.events
        self.assertEqual((event.results, event.occurrence.face), ((), "blank"))
        self.assertEqual(rolled.offer(host.state, f.a), 0)
        self.assertIsNone(rolled.offer(host.state, f.b))
        rolled.commit_departure(host, (f.b,))
        self.assertEqual(host.state.planar_table.planes.control.seat, f.c)
        self.assertEqual(table.events, ())
        sample.assert_called_once()

    def test_repair288_planar_Continuations_votes(self):
        case = coins.CoinCommitTests()
        case.setUp()
        seats = tuple(case.host.state.players)
        votes = dict.fromkeys(reversed(seats), True)
        with self.assertRaises(ValueError):
            RandomMethodAgreement.unanimous(seats, {**votes, "C": False}, ("heads", "tails"))
        agreement = RandomMethodAgreement.unanimous(seats, votes, ("heads", "tails"))
        choice = replace(case.choice, agreement=agreement, forced_face="heads")
        result = case.bind(choice)
        self.assertEqual((result.natural, result.face, result.loser), ("tails", "heads", "C"))
        with self.assertRaises(ValueError):
            case.bind(replace(choice, forced_face=None), False)
        self.assertEqual(case.bind(choice, False), result)
        case.host._log.assert_called_once()

    def test_repair288_planar_Continuations_ring(self):
        from quorune.model import PlayerState
        from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup

        f = fixtures.PlanarRepair()
        f.setUp()
        die = f.unopened().die
        seats = tuple(Seat(s, tuple(Card(s + str(i), str(i), Kind.PLANE, True)
                                    for i in range(10))) for s in "ABCDEF")
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, f.state.config.seed, die=die)
        a, b, c, d, e, g = plan.turn_order
        f.state.turn_order = list(plan.turn_order)
        f.state.players = {s: PlayerState(s, s, life=20) for s in plan.turn_order}
        for player in f.state.players.values():
            player.mulligan_status = "kept"
        ledger = TeamLedger(((a, d), (c, g), (e, b)))
        table = PlanarSetup.open_table(plan, f.state, ledger=ledger)
        f.state.planar_table = table
        f.turn(a)
        with self.assertRaises(ValueError):
            table.commit_departure(f.host, (d, d))
        self.assertIs(f.state.planar_table, table)
        table.commit_departure(f.host, (d,))
        successor = f.state.planar_table
        self.assertEqual(successor.planes.control.seat, c)
        self.assertEqual(successor.walks[-1].destination.uid, table.deck_for(c).deck[0].uid)
        self.assertEqual(successor.deck_for(b), table.deck_for(b))
