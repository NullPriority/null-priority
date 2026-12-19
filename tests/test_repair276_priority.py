import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

from quorune.errors import GameRuleError, StateInvariantError
from quorune.permissions import CapabilityManager
from quorune.turn_priority_model import manual_main_priority, priority_members
from quorune.turn_priority_owner import TurnPriorityDecisionOwner


class TeamPriorityTests(unittest.TestCase):
    def setUp(self):
        config = NS(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "xxyy")),
                    manual_active_main_phase=True)
        self.state = state = NS(config=config, turn_sequence=1, turn_order=list("ACBD"), active_player="A",
            players={s: NS(seat=s, in_game=True, stats={}, mana_pool={}, zones={"library": []}) for s in "ABCD"},
            priority_player="A", priority_passes=[], priority_epoch=3, phase="precombat_main",
            step="main", stack=[], revision=1, ref_counters={}, pending_decision=None,
            capabilities={}, game_over=False, pending_trigger_batches=[], started=True,
            post_resolution_priority_version=1)
        self.permissions = CapabilityManager(state)
        self.host = NS(state=state, active_seats=state.turn_order, permissions=self.permissions,
            _log=Mock(), _advance_step=Mock(), _prepare_stack_resolution=Mock(),
            _priority_action_hints=lambda s: {"actions": [{"action": "activate", "id": s}]})
        self.owner = TurnPriorityDecisionOwner(self.host)

    def submit(self, actor, action="pass", **payload):
        manager = self.permissions
        principal = manager.pilot_principal(actor)
        cap = manager.capability_for(principal, actor=actor)
        cmd = manager.authorize(token=cap.token, principal=principal, action=action, payload=payload)
        manager.record_response(cmd)
        if manager.decision_complete():
            self.owner.complete_priority(manager.close_decision())

    def test_window(self):
        decision = self.owner.issue_priority("A")
        self.assertEqual(["A", "B"], decision.actors)
        self.assertEqual("B", decision.payload_by_actor["B"]["legal"]["actions"][0]["id"])
        self.assertIsNone(self.permissions.capability_for("pilot:D"))
        self.assertTrue(manual_main_priority(self.state, "B"))
        self.assertFalse(manual_main_priority(self.state, "C"))
        with self.assertRaises(GameRuleError):
            self.submit("A", **{"yield": "invalid"})
        self.submit("A")
        self.assertEqual([], self.state.priority_passes)
        self.assertIsNotNone(self.permissions.concession_capability("pilot:C", decision.decision_id))
        self.owner._dispatch_priority_action = Mock()
        self.submit("B", "activate")
        self.owner._dispatch_priority_action.assert_called_once_with(decision, "B", {}, "activate")
        self.assertEqual("B", self.state.priority_player)
        self.assertEqual(3, self.state.priority_epoch)

    def test_round(self):
        self.owner.issue_priority("A")
        self.submit("B")
        self.submit("A")
        self.assertEqual(["A"], self.state.priority_passes)
        self.assertEqual("C", self.state.priority_player)
        self.owner.issue_priority("C")
        self.submit("C")
        self.submit("D")
        self.host._advance_step.assert_called_once_with()
        self.host._prepare_stack_resolution.assert_not_called()
        self.assertEqual([], self.state.priority_passes)

    def test_repair276_priority_TeamPriorityTests_resolution(self):
        self.state.priority_player = "D"
        self.state.priority_passes = ["B"]
        self.state.stack = [NS(ref="S", label="spell", controller="B")]
        self.owner.issue_priority("D")
        self.submit("D")
        self.submit("C")
        self.host._prepare_stack_resolution.assert_called_once_with()
        self.host._advance_step.assert_not_called()

    def test_repair276_priority_TeamPriorityTests_stale(self):
        self.state.priority_passes = ["B"]
        with self.assertRaises(StateInvariantError):
            self.owner.prepare_priority_pass("A")
        with self.assertRaises(GameRuleError):
            self.owner.pass_priority("A", automatic=True)
        self.state.priority_passes = []
        decision = self.owner.issue_priority("A")
        decision.responses = {"A": {"action": "pass"}}
        with self.assertRaises(GameRuleError):
            self.owner.complete_priority(decision)
        self.state.config = NS(format_name="commander")
        self.assertEqual(("A",), priority_members(self.state, "A"))

    def test_stabilization(self):
        self.host._stabilize = Mock(return_value=True)
        self.state.priority_player = None
        self.owner.grant_priority("A")
        self.assertIsNone(self.state.priority_player)
        plan = self.owner.prepare_priority_grant("A", cleanup_frame=False)
        self.state.pending_trigger_batches = ["waiting"]
        with self.assertRaises(StateInvariantError):
            self.owner.commit_priority_grant(plan)
        self.state.pending_trigger_batches.clear()
        self.owner.commit_priority_grant(plan)
        self.assertEqual("A", self.state.priority_player)
