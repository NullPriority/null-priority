import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.planar import PlanarSetup
from quorune.rules.planes import Ability, PlanarAbility, PlanarGrant, Position
from quorune.team import TeamLedger
from tests import test_repair274_planar as fixtures
from tests.test_planar_roll import SAMPLE


class HostWalk(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.PlanarRepair()
        f.setUp()
        self.table = PlanarSetup.open_table(
            f.unopened(), f.state, ledger=TeamLedger(((f.a, f.b), (f.c, f.d))))
        f.state.planar_table = self.table

    def test_layout(self):
        f = self.f
        PlanarSetup.require_start(f.state)
        for bad in (replace(self.table, communal=True),
                    replace(self.table, ledger=TeamLedger(((f.a, f.b), (f.c, f.b))))):
            f.state.planar_table = bad
            with self.assertRaises(GameRuleError):
                PlanarSetup.require_start(f.state)

    @patch(SAMPLE, return_value=3)
    def test_partner(self, sample):
        f = self.f
        f.turn(f.a)
        table, host = self.table.special(f.host, f.a)
        table, host = table.special(host, f.b)
        for seat in (f.a, f.b):
            host.state.players[seat].mana_pool["G"] = 1
            self.assertEqual(table.offer(host.state, seat), 1)
        table, host = table.special(host, f.b, payment={"G": 1})
        self.assertEqual(table.offer(host.state, f.a), 1)
        self.assertIsNone(table.offer(host.state, f.b))
        self.assertEqual(sample.call_count, 3)
        self.assertFalse(f.state.planar_table.events)

    def test_walk(self):
        f = self.f
        f.turn(f.a)
        first = self.table.deck_for(f.a)
        other = self.table.deck_for(f.c)
        crossed = replace(
            self.table.plan,
            command=tuple(
                replace(first, deck=other.deck) if z is first
                else replace(other, deck=first.deck) if z is other
                else z
                for z in self.table.plan.command
            ),
        )
        bad = replace(self.table, plan=crossed)
        f.state.planar_table = bad
        with self.assertRaises(ValueError):
            bad.instruct_walk(f.host, f.a)
        self.assertIs(f.state.planar_table, bad)
        self.assertFalse(bad.walks)
        second = other.deck[0].uid
        planes = self.table.planes.transition(
            self.table._ref(second, Position.DECK), Position.FACE_UP)
        table = replace(self.table, planes=planes,
                        plan=self.table.plan.with_zone(other.reveal_after(0)))
        f.state.planar_table = table
        sources = planes.sources(Ability.TRIGGERED)
        walked = table.instruct_walk(f.host, f.a)
        event, = walked.walks
        self.assertEqual(event.origins, tuple(s.ref for s in sources))
        self.assertEqual(event.destination.uid, first.deck[0].uid)
        for source in sources:
            grant = PlanarGrant(source, PlanarAbility("observe", Ability.TRIGGERED))
            self.assertEqual(walked.recipients(grant), (f.a, f.b))
        walked.commit_departure(f.host, (f.b,))
        after = f.state.planar_table
        self.assertEqual(after.planes.control.seat, f.c)
        self.assertEqual(after.walks[-1].origins, (event.destination,))
        self.assertEqual(after.walks[-1].destination.uid, other.deck[1].uid)
