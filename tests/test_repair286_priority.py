import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import test_repair284_turns as fixture
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError, StateInvariantError
from quorune.turn_priority_owner import TurnPriorityDecisionOwner


class PriorityTests(unittest.TestCase):
    def setUp(self):
        table = fixture.TeamWindows()
        table.setUp()
        self.host = table.host
        self.state = table.state
        self.owner = TurnPriorityDecisionOwner(self.host)

    def test_repeated_team(self):
        old = self.owner.issue_priority("D")
        old.responses["D"] = {"action": "pass"}
        self.host.permissions.invalidate_current()
        current = self.owner.issue_priority("D")
        self.assertEqual(("D", "C"), self.owner.current_priority_members(self.state, current))
        with self.assertRaises(GameRuleError):
            self.owner.current_priority_members(self.state, old)

    def test_target_placement(self):
        decision = self.owner.issue_priority("D")
        item = NS(ref="S1", context={"trigger_target_selection_pending": True})
        self.state.stack.append(item)
        with self.assertRaises(StateInvariantError):
            self.owner.current_priority_members(self.state, decision)
        self.state.stack.clear()
        self.assertEqual(("D", "C"), self.owner.current_priority_members(self.state, decision))

    def test_monarch(self):
        self.state.additional_end_steps = self.state.main_phase_extra_combats = None
        self.state.main_phase_combat_schedule = []
        self.host._monarch_trigger = Mock()
        self.host._grant_priority = Mock()
        with patch("quorune.engine.turn_counter_coordination.coordinate_turn_counter_step", return_value=()), patch(
            "quorune.engine.collect_trigger_items", side_effect=lambda *a, **kw: []
        ), patch("quorune.engine.enqueue_trigger_batch"):
            for seat in ("A", "C"):
                self.state.monarch = seat
                CommanderEngine._enter_step(self.host, phase="ending", step="end_step", active="D")
        self.host._monarch_trigger.assert_called_once()
        self.assertEqual("C", self.host._monarch_trigger.call_args.kwargs["controller"])

    def test_repair286_priority_PriorityTests_recheck(self):
        host = Mock()
        host.state = NS(game_over=False, cards={}, pending_trigger_batches=[object()], stack=[])
        host.turn_steps.pending_ending.return_value = None
        host.turn_steps.ending_choice_open.return_value = False
        host._remove_invalid_combat_objects.return_value = False
        host._repair_battle_protectors.return_value = "stable"
        host._begin_legacy_legend_choice_if_required.return_value = False
        plan = NS(state_changed=False, resolved_batch=None, principal=object())
        batch = NS(deathtouch_checks=())
        with patch.multiple(
            "quorune.engine", synchronize_principal_state=Mock(return_value=False),
            pending_commander_zone_state_choices=Mock(return_value=[]),
            prepare_state_based_pass=Mock(side_effect=[(batch, plan), None]),
            consume_deathtouch_damage_checks=Mock(),
            commit_principal_pass=Mock(return_value=False),
            begin_pending_trigger_batch=Mock(side_effect=lambda h: h.state.pending_trigger_batches.clear()),
            begin_trigger_target_selection=Mock(return_value=False),
        ), patch("quorune.rules.player_speed_state.start_player_speeds", return_value=False):
            self.assertTrue(CommanderEngine._stabilize(host))
            self.assertFalse(host.state.pending_trigger_batches)
