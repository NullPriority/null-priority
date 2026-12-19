import unittest
from unittest.mock import patch

from quorune.errors import GameRuleError, StateInvariantError
from quorune.opening_hand_model import OpeningOrder
from quorune.team import TeamLedger
from tests import test_repair276_priority as priority


class Allies(unittest.TestCase):
    def setUp(self):
        self.case = priority.TeamPriorityTests()
        self.case.setUp()
        self.state = self.case.state
        self.owner = self.case.owner

    def test_repair279_allies_Allies_seating(self):
        self.state.config.giant_order = (("D", "C"), ("B", "A"))
        order = OpeningOrder.read(self.state)
        self.assertEqual(tuple("BADC"), order.seats)
        self.assertEqual(list("ACBD"), self.state.turn_order)
        order.validate(tuple("ABDC"), 0)
        with self.assertRaises(GameRuleError):
            order.validate(tuple("ABCD"), 0)
        ledger = TeamLedger.read(self.state)
        self.assertTrue(ledger.may_review_hand(self.state, "B", "A"))
        self.assertFalse(ledger.may_review_hand(self.state, "C", "A"))
        self.state.players["B"].in_game = False
        self.assertFalse(ledger.may_review_hand(self.state, "B", "A"))

    def test_pass_preflight(self):
        decision = self.owner.issue_priority("A")
        decision.responses = {s: {"action": "pass"} for s in "AB"}
        decision.responses["B"]["yield"] = "bogus"
        with self.assertRaises(GameRuleError):
            self.owner.complete_priority(decision)
        decision.responses["B"].pop("yield")
        self.state.priority_passes = ["B"]
        with self.assertRaises((GameRuleError, StateInvariantError)):
            self.owner.complete_priority(decision)
        self.assertFalse(hasattr(self.state.players["A"], "yield_policy"))
        self.assertEqual(["B"], self.state.priority_passes)

    def test_repair279_allies_Allies_payment(self):
        with self.assertRaises(GameRuleError):
            self.owner.issue_priority("C")
        decision = self.owner.issue_priority("A")
        with patch("quorune.turn_priority_owner.execute_mana_choice_capable_priority_action") as pay:
            for action in ("cast", "activate"):
                decision.responses = {"B": {"action": action}}
                def reject(host, **kw):
                    self.assertEqual("B", host.state.priority_player)
                    self.assertEqual("B", kw["seat"])
                    self.assertEqual(action, kw["action"])
                    raise GameRuleError("unpayable")
                pay.side_effect = reject
                with self.assertRaisesRegex(GameRuleError, "unpayable"):
                    self.owner.complete_priority(decision)
                self.assertEqual("A", self.state.priority_player)
            pay.side_effect = None
            self.owner.complete_priority(decision)
            self.assertEqual("B", self.state.priority_player)
            self.assertEqual(3, pay.call_count)

    def test_skips(self):
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticSourceContext
        from quorune.semantic_runtime.scheduled_turn_skip import ScheduledTurnSkipHandler
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
        order = tuple("ACBD")
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A", seats=order, active_seats=order, apnap_order=order,
            default_reason="skip", source=SemanticSourceContext("S"))
        handler = ScheduledTurnSkipHandler()
        def lower(**selector):
            effect = dict(op=handler.operation, spec=TurnSkipSpec(TurnBoundary.TURN).to_dict(),
                          **selector)
            return handler.lower(effect, context).intents[0]
        intent = lower(players="opponents")
        self.assertEqual(("C",), intent.recipients(self.state))
        self.assertEqual(("B",), lower(player="B").recipients(self.state))
        self.state.players["D"].in_game = False
        with self.assertRaises(ValueError):
            intent.recipients(self.state)
        self.state.players["D"].in_game = True
        self.state.config.format_name = "commander"
        self.state.config.giant_teams = None
        self.assertEqual(tuple("CBD"), intent.recipients(self.state))

    def test_draw_boundary(self):
        from quorune.turn_skip_replacements import apply_step_skip_replacement
        self.state.config.opening_draw_step_version = 1
        self.state.config.effective_first_player_draws = lambda count: False
        self.state.additional_beginning_phases = None
        self.state.scheduled_turn_skips = []
        with patch("quorune.turn_skip_replacements.current_step_is_skipped", return_value=False) as check:
            for turn, active in enumerate("ACA", start=1):
                self.state.turn_sequence = turn
                self.assertEqual(turn == 1, apply_step_skip_replacement(
                    self.case.host, active, "draw", ()))
            self.assertEqual(2, check.call_count)
