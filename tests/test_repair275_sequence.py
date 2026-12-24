import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.effect_runtime.damage_life_and_turns import HANDLERS
from quorune.errors import GameRuleError, StateInvariantError
from quorune.turn_priority_owner import TurnPriorityDecisionOwner
from quorune.turn_step_owner import TurnStepOwner, TURN_STEPS


class EndingSequenceTests(unittest.TestCase):
    def setUp(self):
        self.host = Mock()
        self.owner = self.host.turn_steps = TurnStepOwner(self.host)
        self.state = self.host.state = SimpleNamespace(
            phase="combat", step="declare_attackers", turn_sequence=3,
            stack=[SimpleNamespace(ref="s", card_object_id="c", context={}, kind="spell"),
                   SimpleNamespace(ref="copy", card_object_id=None, context={}, kind="spell_copy")],
            cards={"c": SimpleNamespace(zone="stack", ref="c")}, spell_resolution_name_ledger=None,
            priority_player="B", priority_passes=["A"], annotations=[], active_player="A",
            players={"A": {}, "B": {}, "C": {}}, pending_trigger_batches=["old"],
            extra_combat_phases=0, main_phase_extra_combats=None, main_phase_combat_schedule=None,
            additional_end_steps="scheduled", game_over=False, phase_index=5,
        )
        self.host._stabilize.return_value = False
        self.host._move_cards_simultaneously.side_effect = self.exile
        skip = patch("quorune.turn_skip_replacements.apply_step_skip_replacement", return_value=None)
        self.destination = skip.start()
        self.addCleanup(skip.stop)
        expiry = patch.object(self.owner, "_expire_boundary")
        self.expire = expiry.start()
        self.addCleanup(expiry.stop)

    def exile(self, moves, **kwargs):
        self.assertEqual([("c", "exile")], moves)
        self.assertEqual([], self.state.pending_trigger_batches)
        self.state.pending_trigger_batches.append("fresh")

    def end(self, **extra):
        HANDLERS["end_combat"](self.host, {"op": "end_combat", **extra},
                               actor="B", operation="end_combat", reason="test")

    def test_noop_and_malformed(self):
        with self.assertRaises(GameRuleError):
            self.end(extra=True)
        self.state.phase = "precombat_main"
        self.end()
        self.assertEqual(2, len(self.state.stack))
        self.assertEqual(["old"], self.state.pending_trigger_batches)
        self.host._stabilize.assert_not_called()

    def test_combat_destination(self):
        self.end()
        self.assertEqual([], self.state.stack)
        self.assertEqual(["fresh"], self.state.pending_trigger_batches)
        self.assertEqual("scheduled", self.state.additional_end_steps)
        self.assertEqual(("postcombat_main", "main"), TURN_STEPS[self.state.phase_index])
        self.expire.assert_called_once()
        self.host._finish_combat_phase.assert_called_once()
        self.assertEqual("main", self.destination.call_args.args[2])

    def test_suspended_combat(self):
        self.state.extra_combat_phases = 1
        self.host._stabilize.side_effect = [True, False]
        self.end()
        self.expire.assert_not_called()
        self.state.turn_sequence += 1
        with self.assertRaises(StateInvariantError):
            self.owner.enter_step()
        self.state.turn_sequence -= 1
        self.host._enter_step.side_effect = self.owner.enter_step
        TurnPriorityDecisionOwner(self.host).grant_stabilized_priority("A")
        self.assertEqual(("combat", "beginning_combat"), TURN_STEPS[self.state.phase_index])
        self.assertEqual(0, self.state.extra_combat_phases)
        self.assertEqual(["fresh"], self.state.pending_trigger_batches)
        self.assertIsNone(self.state.priority_player)
        self.assertIsNone(self.owner.pending_ending())

    def test_turn_destination(self):
        self.host._stabilize.side_effect = [True, False]
        self.owner.end_turn_now(actor="B", reason="test", check_state_actions=True)
        self.destination.assert_not_called()
        self.owner.enter_step()
        self.assertEqual(("ending", "cleanup"), TURN_STEPS[self.state.phase_index])
        self.assertEqual(["fresh"], self.state.pending_trigger_batches)
        self.assertIsNone(self.state.additional_end_steps)
