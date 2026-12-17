import unittest
from unittest.mock import Mock

from tests import test_repair276_priority as fixture
from quorune.errors import GameRuleError, StateInvariantError
from quorune.turn_step_owner import TurnStepOwner


class Priority(unittest.TestCase):
    def setUp(self):
        self.f = fixture.TeamPriorityTests()
        self.f.setUp()
        self.s = self.f.state
        self.s.annotations = []
        self.s.turn_sequence = 5

    def test_repair282_priority_Priority_departure(self):
        self.s.players["A"].in_game = False
        self.f.host.active_seats = list("CBD")
        self.f.host._next_active_after = Mock(return_value="C")
        owner = self.f.owner
        owner.commit_priority_grant(owner.prepare_priority_grant("A", cleanup_frame=False))
        self.assertEqual("B", self.s.priority_player)
        self.s.players["B"].in_game = False
        self.f.host.active_seats = list("CD")
        self.assertEqual("C", owner.prepare_priority_grant("A", cleanup_frame=False).seat)

    def test_repair282_priority_Priority_restore(self):
        self.f.host._priority_action_hints = lambda seat: {
            "actions": [{"action": "roll_planar"}] if seat == "B" else []}
        decision = self.f.owner.issue_priority("A")
        decision.responses["A"] = {"action": "roll_planar"}
        with self.assertRaises(GameRuleError):
            self.f.owner.complete_priority(decision)
        decision.responses.clear()
        self.f.submit("A")
        self.s.pending_trigger_batches.append(object())
        with self.assertRaises(StateInvariantError):
            self.f.submit("B", "activate")
        self.assertEqual(["A"], list(decision.responses))
        self.s.pending_trigger_batches.clear()
        self.f.submit("B")
        self.assertEqual("C", self.s.priority_player)

    def test_ending(self):
        self.s.priority_player = None
        owner = self.f.owner
        plan = owner.prepare_priority_grant("A", cleanup_frame=False)
        pending = dict(kind="end_turn_cleanup_pending", schema_version=1, turn_sequence=5)
        self.s.annotations.append(pending)
        steps = TurnStepOwner(self.f.host)
        self.assertFalse(steps.validate_pending_ending(pending))
        with self.assertRaises(StateInvariantError):
            owner.commit_priority_grant(plan)
        pending["schema_version"] = True
        with self.assertRaises(StateInvariantError):
            steps.validate_pending_ending(pending)
        self.s.annotations.clear()
        owner.commit_priority_grant(plan)
        self.assertEqual(4, self.s.priority_epoch)

    def test_repair282_priority_Priority_combat(self):
        self.s.main_phase_extra_combats = None
        self.s.current_turn = object()
        self.f.host._require_seat = Mock()
        steps = TurnStepOwner(self.f.host)
        steps.schedule_main_phase_combat("B", source="S", grant="G")
        queue = self.s.main_phase_extra_combats
        self.assertEqual(["G"], [entry.grant for entry in queue.pending])
        with self.assertRaises(GameRuleError):
            steps.schedule_main_phase_combat("C", source="S", grant="H")
        self.assertIs(queue, self.s.main_phase_extra_combats)
