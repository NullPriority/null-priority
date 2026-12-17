import unittest
from unittest.mock import Mock, patch

from tests import test_repair276_priority as fixtures
from tests import test_granted_special_actions as grants
from quorune.errors import StateInvariantError
from quorune.rules.action_catalog import _granted_actions
from quorune.turn_priority_model import PriorityWindowHolds


class PriorityBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.TeamPriorityTests()
        self.f.setUp()
        self.state = self.f.state

    def test_partner_catalog(self):
        g = grants.GrantedSpecialTests()
        g.setUp()
        self.state.cards = g.state.cards
        self.state.turn_sequence = 4
        self.state.delayed_triggers = g.state.delayed_triggers
        self.state.players.update(g.state.players)
        self.state.priority_player = "B"
        self.f.host.turn_priority = g.host.turn_priority
        self.f.host._priority_action_hints = lambda seat: {
            "actions": [offer.to_dict() for _, offer in _granted_actions(self.f.host, seat).values()]
        }
        decision = self.f.owner.issue_priority("B")
        self.assertFalse(decision.payload_by_actor["B"]["legal"]["actions"])
        self.assertEqual("granted_special", decision.payload_by_actor["A"]["legal"]["actions"][0]["action"])
        self.assertEqual("B", self.state.priority_player)
        self.assertNotIn("granted_special", self.f.permissions.capability_for("pilot:B").allowed_actions)
        self.assertIn("granted_special", self.f.permissions.capability_for("pilot:A").allowed_actions)

    def test_inspection_failure(self):
        self.f.host._priority_action_hints = Mock(side_effect=[{}, ValueError()])
        with self.assertRaises(ValueError):
            self.f.owner.issue_priority("A")
        self.assertEqual("A", self.state.priority_player)
        self.assertIsNone(self.state.pending_decision)
        self.assertFalse(self.state.capabilities)

    def test_declined_concession(self):
        decision = self.f.owner.issue_priority("A")
        grant = lambda: self.f.permissions.concession_capability("pilot:A", decision.decision_id)
        self.assertIsNone(grant())
        self.f.submit("A")
        cap = grant()
        self.state.revision += 1
        self.f.owner.grant_priority = Mock()
        with patch("quorune.turn_priority_owner.commit_confirmed_concession",
                   side_effect=lambda host, seat, response: host.active_seats.remove(seat)):
            self.f.owner.concede_out_of_turn(cap, {"decision_id": decision.decision_id,
                "confirm_concede": True}, finish_cleanup=Mock())
        self.f.owner.grant_priority.assert_called_once_with("B")
        self.assertIsNone(self.state.pending_decision)

    def test_phenomena(self):
        self.state.annotations = []
        self.state.planar_table = Mock()
        self.f.host._active_cleanup_frame = Mock(return_value=None)
        self.f.host._stabilize = Mock(return_value=True)
        self.state.pending_trigger_batches = [object()]
        with self.assertRaises(StateInvariantError):
            self.f.owner.issue_priority("A")
        with self.assertRaises(StateInvariantError):
            self.f.owner.grant_stabilized_priority("A")
        self.state.planar_table.stabilize_phenomena.assert_not_called()
        self.state.pending_trigger_batches.clear()
        self.f.owner.grant_stabilized_priority("A")
        self.state.planar_table.stabilize_phenomena.assert_called_once_with(self.f.host)
        self.f.host._stabilize.assert_called_once_with()
        self.assertEqual(3, self.state.priority_epoch)

    def test_holds(self):
        self.state.turn_sequence = 3
        holds = PriorityWindowHolds((), False, resume_turn_after=2)
        self.assertTrue(holds.matches(self.state, "B"))
        self.assertFalse(holds.matches(self.state, "D"))
