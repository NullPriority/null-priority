import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.model import StackItem
from quorune.rules.planes import Position
from quorune.turn_priority_owner import TurnPriorityDecisionOwner
from tests import test_repair284_planar as fixtures
from tests.test_planar_roll import SAMPLE


class PlanarReplay(unittest.TestCase):
    def setUp(self):
        case = fixtures.CatalogSession()
        case.setUp()
        self.f = case.f
        self.table = case.table

    def test_repair285_planar_PlanarReplay_priority(self):
        f = self.f
        table = self.table.instruct_walk(f.host, f.a)
        self.assertTrue(table.walks[-1].encounter)
        f.host._active_cleanup_frame = lambda: None
        owner = TurnPriorityDecisionOwner(f.host)
        with patch.object(owner, "prepare_priority_grant", return_value=None) as grant:
            owner.grant_stabilized_priority(f.a)
        grant.assert_called_once()
        current = f.state.planar_table
        self.assertEqual(current.walks[-1].cause, "phenomenon")
        self.assertEqual(current.walks[-1].origins, (table.walks[-1].destination,))
        self.assertEqual(current.begin_turn(f.state), current)

    def test_repair285_planar_PlanarReplay_history(self):
        f = self.f
        table = self.table.instruct_walk(f.host, f.a)
        event, = table.walks
        zone = table.deck_for(f.a)
        ref = table._ref(zone.deck[0].uid, Position.DECK)
        shuffled = replace(zone, deck=zone.deck[1:] + zone.deck[:1])
        for bad in (replace(table, walks=(replace(event, destination=ref, encounter=False),)),
                    replace(table, walks=(replace(event, encounter=False),)),
                    replace(table, plan=table.plan.with_zone(shuffled)),
                    replace(table, opening=None)):
            f.state.planar_table = bad
            with self.assertRaises(ValueError):
                bad.instruct_walk(f.host, f.a)
            self.assertIs(f.state.planar_table, bad)

    def test_repair285_planar_PlanarReplay_bottom(self):
        f = self.f
        zone = self.table.deck_for(f.a)
        ref = self.table._ref(zone.deck[0].uid, Position.DECK)
        table = replace(self.table, plan=self.table.plan.with_zone(zone.reveal_after(0)),
                        planes=self.table.planes.transition(ref, Position.FACE_UP))
        f.state.planar_table = table
        order = (ref.uid, zone.placed[0].uid)
        walked = table.instruct_walk(f.host, f.a, orders={f.a: order})
        self.assertEqual(walked.begin_turn(f.state), walked)
        event, = walked.walks
        self.assertEqual(event.bottom, order)
        bad = replace(walked, walks=(replace(event, bottom=order[::-1]),))
        f.state.planar_table = bad
        with self.assertRaises(ValueError):
            bad.begin_turn(f.state)

    def test_repair285_planar_PlanarReplay_transfer(self):
        f = self.f
        table = self.table.instruct_walk(f.host, f.a)
        item = StackItem("e", "e", "triggered_ability", f.a, "Encounter",
                         source_object_id=table.walks[-1].destination.uid,
                         semantic_key="encounter", context={"planar_generation": 0})
        f.state.stack.extend((item, replace(item, stack_id="alias")))
        with self.assertRaises(ValueError):
            table.commit_departure(f.host, (f.a,))
        self.assertIs(f.state.planar_table, table)
        self.assertEqual(item.controller, f.a)
        f.state.stack.pop()
        table.commit_departure(f.host, (f.a,))
        self.assertEqual(item.controller, f.b)
        f.state.players[f.a].in_game = False
        current = f.state.planar_table
        self.assertEqual(current.begin_turn(f.state), current)

    def test_repair285_planar_PlanarReplay_roll(self):
        f = self.f
        with patch(SAMPLE, return_value=2):
            table, host = self.table.forced(f.host, f.a)
        item, = host.state.stack
        bad = replace(table, events=table.events * 2)
        host.state.planar_table = bad
        with self.assertRaises(ValueError):
            bad.commit_walk(host, item)
        self.assertEqual(host.state.stack, [item])
        host.state.planar_table = table
        table.commit_walk(host, item)
        self.assertFalse(host.state.stack)
        self.assertTrue(host.state.planar_table.events[0].resolved)
