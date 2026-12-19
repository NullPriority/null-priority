import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.turn_step_owner import TurnStepOwner
from quorune.rules.team_combat import TeamCombat
from quorune.errors import GameRuleError


class SharedTurns(unittest.TestCase):
    def setUp(self):
        order = list("ABCD")
        config = NS(format_name="two_headed_giant", giant_teams=dict(zip(order, "xyyx")), auto_draw=True)
        state = NS(config=config, active_player="A", last_normal_turn_player="A",
                   turn_order=order, turn_sequence=2, extra_turns=[], additional_beginning_phases=None,
                   players={s: NS(in_game=True) for s in order}, current_turn=True, phase="combat")
        self.host = Mock(state=state, active_seats=order)
        self.host._next_active_after.side_effect = lambda s: order[(order.index(s)+1)%4]
        self.host.apnap_order.return_value = order
        self.owner = TurnStepOwner(self.host)

    def test_rotation(self):
        self.assertEqual(self.owner.next_normal_player(), "B")
        self.host.state.last_normal_turn_player = "B"
        self.assertEqual(self.owner.next_normal_player(), "A")
        self.assertTrue(self.owner.in_current_own_combat("D"))
        self.assertFalse(self.owner.in_current_own_combat("C"))
        self.assertEqual(TeamCombat.read(self.host).defending, ("B", "C"))
        self.host.state.config.giant_teams = None
        with self.assertRaises(GameRuleError):
            self.owner.next_normal_player()

    def test_awards(self):
        entries = self.owner.schedule_extra_turns(("D", "A", "B", "A"))
        self.assertEqual([e.player for e in entries], ["A", "A", "B"])
        self.owner.schedule_extra_turn("D")
        self.assertEqual(len(self.host.state.extra_turns), 4)
        self.host.state.config = NS(format_name="commander")
        self.assertEqual(self.owner.schedule_extra_turn("D").player, "D")

    def test_draw(self):
        with patch.object(TurnStepOwner, "_step_plan", return_value=None), patch(
            "quorune.semantic_runtime.command_step_emblems.command_draw_step_participants", return_value=()
        ), patch("quorune.drawing.begin_draw_batch") as batch:
            self.owner.enter_draw_step("A")
            self.assertEqual([(d.player, d.count) for d in batch.call_args.args[1]], [("A", 1), ("D", 1)])
            self.host._begin_draw_sequence.assert_not_called()
            self.host.state.config.auto_draw = False
            self.owner.enter_draw_step("A")
            batch.assert_called_once()
