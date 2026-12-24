import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.planar import PlanarSetup, PlanarTable
from quorune.rules.planes import Ability, PlanarAbility, PlanarGrant
from quorune.turn_priority_owner import TurnPriorityDecisionOwner
from quorune.turn_step_owner import TurnStepOwner
from tests import test_repair274_planar as fixtures


class PlanarActions(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.PlanarRepair()
        f.setUp()
        f.state.planar_table = f.table
        f.host._check_priority = Mock()
        f.host._pay_for_cost = Mock()
        f.host._spendable_mana_pool = lambda seat, context: f.state.players[seat].mana_pool
        f.host._dispatch_semantic_event = Mock()

    def offer(self, seat):
        return PlanarTable.with_offer(self.f.host, seat, {"actions": [], "special_actions": []})

    def submit(self, face):
        f = self.f
        row, = self.offer(f.a)["actions"]
        action = row.pop("action")
        del row["id"]
        f.state.revision += 1
        with patch(fixtures.rolls.SAMPLE, return_value=face):
            TurnPriorityDecisionOwner(f.host)._dispatch_priority_action(None, f.a, row, action)
        self.assertEqual(f.state.priority_player, f.a)
        self.assertFalse(f.state.priority_passes)
        return f.state.planar_table.events[-1]

    def test_repair281_turns_PlanarActions_faces(self):
        f = self.f
        self.assertFalse(self.offer(f.b)["actions"])
        self.assertNotIn(f.table.deck_for(f.b).deck[0].uid, str(self.offer(f.a)))
        blank = self.submit(3)
        self.assertEqual((blank.price, blank.results), (0, ()))
        self.assertFalse(f.state.stack)
        self.assertFalse(self.offer(f.a)["actions"])
        f.state.players[f.a].mana_pool = {"C": 2}
        chaos = self.submit(1)
        self.assertTrue(chaos.chaos)
        self.assertEqual(chaos.price, 1)
        f.host._pay_for_cost.assert_called_once_with(
            f.a, {"GENERIC": 1}, {"pay": "manual", "allow_mana_abilities": False}, spend_context=None)
        walk = self.submit(2)
        top, = f.state.stack
        self.assertEqual((top.controller, top.source_object_id, top.stack_id), (f.a, None, walk.trigger_id))
        self.assertFalse(self.offer(f.a)["actions"])
        self.assertEqual(f.host._dispatch_semantic_event.call_count, 3)
        f.host._dispatch_semantic_event.assert_called_with("random.dice.rolled", {"player": f.a})

    def test_revalidation(self):
        f = self.f
        row, = self.offer(f.a)["actions"]
        del row["id"], row["action"]
        f.state.revision += 1
        for override in ({"price": False}, {"seat": f.b}, {"expiry_revision": -1}, {"face": "chaos"}):
            with self.assertRaises(GameRuleError):
                PlanarTable.commit_special(f.host, f.a, {**row, **override})
        f.state.step = "end"
        with self.assertRaises(GameRuleError):
            PlanarTable.commit_special(f.host, f.a, row)
        self.assertIs(f.state.planar_table, f.table)
        f.host._pay_for_cost.assert_not_called()
        f.host._dispatch_semantic_event.assert_not_called()

    def test_repair281_turns_PlanarActions_start(self):
        f = self.f
        f.unopened()
        PlanarSetup.require_start(f.state)
        f.state.planar_table = None
        with self.assertRaises(GameRuleError):
            TurnStepOwner(f.host).start_first_turn()
        self.assertFalse(f.state.started)

    def test_repair281_turns_PlanarActions_grants(self):
        f = self.f
        slot = PlanarAbility("watch", Ability.TRIGGERED)
        cards = tuple(replace(c, printed=(slot,)) for c in f.table.planes.cards)
        planes = replace(f.table.planes, cards=cards)
        table = replace(f.table, planes=planes, opening=(f.table.plan, planes))
        f.state.planar_table = table
        grant, = table.grants(f.state, Ability.TRIGGERED)
        self.assertIs(table.before_priority(f.host, pending=(grant,)), table)
        forged = PlanarGrant(grant.source, replace(slot, key="other"))
        with self.assertRaises(ValueError):
            table.before_priority(f.host, pending=(forged,))
        f.turn(f.b)
        current, = table.grants(f.state, Ability.TRIGGERED)
        self.assertEqual(current.source.controller, f.b)
        self.assertEqual(grant.source.controller, f.a)
        self.assertEqual(current.source.ref, grant.source.ref)
