import unittest
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

from quorune.planar import PlanarSetup
from quorune.team import TeamLedger
from tests import test_repair274_planar as fixtures


class PlanarBindings(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PlanarRepair()
        self.f.setUp()

    def test_repair276_planar_PlanarBindings_alias(self):
        f = self.f
        plan = f.unopened()
        first, second = plan.command[:2]
        uid = first.deck[0].uid
        duplicate = replace(second.deck[0], uid=uid)
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(plan.with_zone(
                replace(second, deck=(duplicate,) + second.deck[1:])), f.state)
        f.state.cards[uid] = object()
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(plan, f.state)
        del f.state.cards[uid]
        pre_open = deepcopy(f.state)
        pre_open.timestamp_sequence = 0
        self.assertEqual(PlanarSetup.open_table(plan, pre_open), f.table)

    def test_resolve(self):
        f = self.f
        f.state.planar_table = f.table
        with patch(fixtures.rolls.SAMPLE, return_value=2):
            table, host = f.table.forced(f.host, f.a)
        trigger = host.state.stack[-1].stack_id
        result, staged = table.resolve_walk(host, trigger)
        self.assertIs(staged.state.planar_table, result)
        self.assertEqual(result.walks[-1].destination.uid, table.deck_for(f.a).deck[0].uid)
        self.assertEqual(len(result.walks[-1].origins), 1)
        self.assertFalse(staged.state.stack)
        self.assertIs(host.state.planar_table, table)
        self.assertEqual(host.state.stack[-1].stack_id, trigger)
        host.state.planar_table = result
        with self.assertRaises(ValueError):
            table.resolve_walk(host, trigger)
        self.assertEqual(host.state.stack[-1].stack_id, trigger)

    def test_depart(self):
        f = self.f
        ledger = TeamLedger(((f.a, f.b), (f.c, f.d)))
        table = PlanarSetup.open_table(f.unopened(), f.state, ledger=ledger)
        f.turn(f.b)
        f.state.planar_table = table
        for bad in ((f.b, f.b, f.c), [f.b, f.c], ()):
            with self.assertRaises(ValueError):
                table.commit_departure(f.host, bad)
            self.assertIs(f.state.planar_table, table)
        result, staged = table.depart(f.host, (f.b,))
        self.assertIs(staged.state.planar_table, result)
        self.assertEqual(result.planes.control.order, (f.c, f.d))
        self.assertEqual(result.walks[-1].controller, f.c)
        self.assertIs(f.state.planar_table, table)
        table.commit_departure(f.host, (f.b, f.c))
        self.assertIsNone(f.state.planar_table)
