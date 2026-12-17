from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from tests import test_granted_special_actions as fixtures
from quorune.errors import GameRuleError, StateInvariantError
from quorune.rules.action_catalog import commit_granted_special, discover_granted_specials, resume_special_discard
from quorune.replacement.ordering import ReplacementChoiceRequired
from quorune.turn_priority_owner import TurnPriorityDecisionOwner


class PriorityTests(TestCase):
    def setUp(self):
        fixture = fixtures.GrantedSpecialTests()
        fixture.setUp()
        self.host, self.card = fixture.host, fixture.card
        self.state = self.host.state
        self.host.permissions = Mock()
        self.state.players["B"].zones["battlefield"].clear()
        self.card.zone = "hand"
        self.card.owner = self.card.controller = "A"
        self.card.printed_name = "Circling Vultures"
        self.state.players["A"].zones["hand"].append("obj")
        self.host.card_record = lambda card: NS(
            name=card.printed_name, oracle_id=card.oracle_id,
            oracle_text="You may discard Circling Vultures any time you could cast an instant.",
        )
        self.host.turn_priority.granted_special_permissions = lambda seat: discover_granted_specials(self.host, seat)
        self.response = fixture.response()

    def suspend(self):
        required = ReplacementChoiceRequired(
            batch=Mock(), effects=(), pending=NS(choice=NS(chooser="A")),
        )
        with patch("quorune.zone_transitions.ZoneTransitionOwner.move_card", side_effect=required), patch(
            "quorune.replacement.ordering.replacement_choice_payload", return_value={"options": []}
        ):
            commit_granted_special(self.host, seat="A", response=self.response)
        self.host.turn_priority.complete_special_action.assert_not_called()
        self.host._log.assert_not_called()
        issued = self.host.permissions.issue.call_args.kwargs
        self.assertEqual(issued["actors"], ["A"])
        self.assertNotIn("special_discard", issued["payload_by_actor"]["A"])
        sealed = issued["continuation"]["special_discard"]
        return required, NS(thaw_effect=lambda: sealed, replacement_selections=())

    def test_resume_discard_once(self):
        required, restored = self.suspend()
        with patch("quorune.semantic_runtime.zone_replacements.prepare_zone_change_replacement",
                   side_effect=required), patch(
            "quorune.drawing.discard_coordination.same_draw_movement_choice", return_value=True
        ), patch("quorune.zone_transitions.ZoneTransitionOwner.move_card") as move:
            resume_special_discard(self.host, restored, "chosen", error_type=GameRuleError)
            self.assertEqual(move.call_args.kwargs["replacement_selections"], ("chosen",))
            move.assert_called_once()
        self.host.turn_priority.complete_special_action.assert_called_once_with("A")
        self.assertEqual([item.ref for item in self.state.stack], ["s1"])

    def test_expired_discard_cannot_resume(self):
        _, restored = self.suspend()
        self.state.turn_sequence += 1
        with self.assertRaises(GameRuleError):
            resume_special_discard(self.host, restored, "chosen", error_type=GameRuleError)
        self.host.turn_priority.complete_special_action.assert_not_called()

    def test_retention_waits_for_targeting_and_batches(self):
        owner = TurnPriorityDecisionOwner(self.host)
        self.state.priority_player = None
        self.state.pending_trigger_batches = [object()]
        with self.assertRaises(StateInvariantError):
            owner.retain_priority_after_action("A")
        self.state.pending_trigger_batches.clear()
        self.state.stack[-1].context["trigger_target_selection_pending"] = True
        with self.assertRaises(StateInvariantError):
            owner.retain_priority_after_action("A")
        self.assertIsNone(self.state.priority_player)
        self.state.stack[-1].context.clear()
        owner.retain_priority_after_action("A")
        self.assertEqual(self.state.priority_player, "A")
