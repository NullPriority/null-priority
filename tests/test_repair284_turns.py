import unittest
from unittest.mock import patch

import test_repair283_team as fixture
from quorune.decision_completion import dispatch_completed_decision
from quorune.drawing import QueuedDraw
from quorune.errors import GameRuleError
from quorune.turn_priority_owner import TurnPriorityDecisionOwner
from quorune.turn_step_owner import TurnStepOwner


class TeamWindows(unittest.TestCase):
    def setUp(self):
        table = fixture.TeamRound()
        table.setUp()
        self.host = table.host
        self.state = s = table.state
        s.phase, s.step, s.phase_index = "beginning", "draw", 2
        s.priority_passes = []
        s.additional_beginning_phases = None
        self.host.apnap_order = lambda: list("DCAB")
        self.host.turn_steps = TurnStepOwner(self.host)

    def test_repair284_turns_TeamWindows_priority(self):
        owner = TurnPriorityDecisionOwner(self.host)
        decision = owner.issue_priority("D")
        decision.responses["D"] = {"action": "pass"}
        self.assertEqual(("D", "C"), owner.current_priority_members(self.state, decision))
        for invalid in (False, [], 0):
            decision.responses["D"]["yield"] = invalid
            with self.assertRaises(GameRuleError):
                owner.current_priority_members(self.state, decision)
        decision.responses["D"] = {"action": "pass"}
        self.state.priority_passes.append("A")
        with self.assertRaises(GameRuleError):
            owner.current_priority_members(self.state, decision)
        self.state.priority_passes.clear()
        decision.continuation["team_window"][0] = True
        with self.assertRaises(GameRuleError):
            owner.current_priority_members(self.state, decision)
        decision.continuation.clear()
        with self.assertRaises(GameRuleError):
            owner.current_priority_members(self.state, decision)

    def test_repair284_turns_TeamWindows_catalog(self):
        owner = TurnPriorityDecisionOwner(self.host)
        decision = owner.issue_priority("D", {"actions": [{"action": "roll_planar"}]})
        self.assertEqual(("D", "C"), owner.current_priority_members(self.state, decision))
        decision.responses["C"] = {"action": "roll_planar"}
        with self.assertRaises(GameRuleError):
            owner.complete_priority(decision)

    def test_repair284_turns_TeamWindows_draw(self):
        self.state.turn_sequence = 2
        self.state.priority_player = None
        extra = tuple(QueuedDraw(p, 1, "emblem") for p in "AB")
        with patch.object(TurnStepOwner, "_step_plan", return_value=None), patch(
            "quorune.semantic_runtime.command_step_emblems.command_draw_step_participants",
            return_value=extra,
        ), patch("quorune.drawing.begin_draw_batch") as batch:
            self.host.turn_steps.enter_draw_step("D")
            for expected in ("DC", "BA"):
                decision = self.host.permissions.close_decision()
                actor, = decision.actors
                self.assertEqual(decision.kind, "draw.team_order")
                self.assertCountEqual(decision.payload_by_actor[actor]["players"], expected)
                decision.responses[actor] = {"action": "order", "order": list("DA")}
                with self.assertRaises(GameRuleError):
                    dispatch_completed_decision(self.host, decision)
                decision.responses[actor]["order"] = list(expected)
                self.state.turn_sequence += 1
                with self.assertRaises(GameRuleError):
                    dispatch_completed_decision(self.host, decision)
                self.state.turn_sequence -= 1
                batch.assert_not_called()
                dispatch_completed_decision(self.host, decision)
            self.assertEqual(list("DCBA"), [draw.player for draw in batch.call_args.args[1]])
            self.assertIsNone(self.state.pending_decision)
