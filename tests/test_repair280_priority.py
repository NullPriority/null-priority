import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_repair276_priority as fixtures
from quorune.errors import GameRuleError
from quorune.mana_payment_continuations import resume_mana_choice_capable_priority_action
from quorune.turn_priority_owner import commit_confirmed_concession


class TeamWindow(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.TeamPriorityTests()
        self.f.setUp()
        self.state = self.f.state

    def test_yield(self):
        self.state.turn_sequence = 2
        policy = SimpleNamespace(mode="until_my_turn", stop_phase=None,
                                 created_active_player="C")
        self.state.players["B"].yield_policy = policy
        self.assertEqual("phase", self.f.owner.yield_stop_reason("B"))
        policy.created_active_player = "A"
        policy.created_turn_sequence = 2
        policy.created_priority_epoch = 3
        policy.created_phase = "precombat_main"
        policy.created_step = "main"
        self.assertEqual("phase", self.f.owner.yield_stop_reason("B"))

    def test_partial_decline(self):
        decision = self.f.owner.issue_priority("A")
        grant = self.f.permissions.capability_for("pilot:B")
        self.state.priority_player = "C"
        with self.assertRaises(GameRuleError):
            self.f.submit("B")
        self.assertFalse(grant.consumed)
        self.assertFalse(decision.responses)
        self.state.priority_player = "A"
        self.f.submit("B")
        self.assertEqual({"B"}, set(decision.responses))
        self.assertFalse(self.state.priority_passes)
        self.f.submit("A")
        self.assertEqual(["A"], self.state.priority_passes)

    def test_resume(self):
        def resume():
            resume_mana_choice_capable_priority_action(
                self.f.host, seat="B", action="activate",
                response={"_mana_payment_id": "m", "expiry_revision": 5})
        with patch("quorune.mana_payment_continuations.execute_mana_choice_capable_priority_action") as run:
            with self.assertRaises(GameRuleError):
                resume()
            run.assert_not_called()
            self.state.priority_player = "B"
            resume()
            run.assert_called_once_with(self.f.host, seat="B", action="activate",
                                        response={"_mana_payment_id": "m"},
                                        payment_id="m", trusted_resume=True)

    def test_concession(self):
        self.f.host._eliminate_players = Mock()
        self.state.priority_passes = ["C"]
        with self.assertRaises(GameRuleError):
            commit_confirmed_concession(self.f.host, "B", {})
        self.f.host._eliminate_players.assert_not_called()
        self.assertEqual(["C"], self.state.priority_passes)
        commit_confirmed_concession(self.f.host, "B", {"confirm_concede": True})
        self.f.host._eliminate_players.assert_called_once_with(["A", "B"], reason="conceded")
        self.assertFalse(self.state.priority_passes)
