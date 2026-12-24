import unittest
from types import SimpleNamespace

from tests.test_impl255_05 import Table
from quorune.rules.influence_snapshot import InfluenceSnapshot
from quorune.state_based_execution import (
    OutcomeRoster, StateBasedExecutionError, commit_effect_outcomes, commit_game_win,
)


class OutcomeRepairTests(unittest.TestCase):
    def table(self, *, scoped=False, emperor=False):
        table = Table()
        config = table.state.config
        config.format_name = "emperor" if emperor else "commander"
        config.giant_teams = None
        seats = table.active_seats
        if scoped:
            table.state.influence_snapshot = InfluenceSnapshot(seats, (0,) * 4)
        if emperor:
            config.emperor_roster = OutcomeRoster(
                seats, seats, (("D", "C"), ("B", "A")), frozenset("DB"),
            )
        return table

    def test_removed_scope(self):
        for key in ("wins", "draw_controllers"):
            table = self.table(scoped=True)
            captured = OutcomeRoster.current(table)
            table.state.influence_snapshot = None
            with self.assertRaisesRegex(StateBasedExecutionError, "influence"):
                commit_effect_outcomes(table, captured, reason="effect", **{key: ("D", "B")})
            self.assertEqual(table.events, [])
            self.assertFalse(table.state.game_over)

    def test_removed_roles(self):
        for key in ("wins", "losses", "draw_controllers"):
            table = self.table(emperor=True)
            captured = OutcomeRoster.current(table)
            table.state.config.format_name = "commander"
            table.state.config.emperor_roster = None
            with self.assertRaisesRegex(StateBasedExecutionError, "team"):
                commit_effect_outcomes(table, captured, reason="effect", **{key: ("D",)})
            self.assertFalse(table.events)

    def test_repair274_outcomes_OutcomeRepairTests_terminal(self):
        for key in ("wins", "draw_controllers"):
            table = self.table()
            state = table.state
            state.priority_passes = ["A"]
            state.pending_decision = SimpleNamespace(kind="other")
            state.priority_player = "B"
            commit_effect_outcomes(table, OutcomeRoster.current(table), reason="effect", **{key: ("D",)})
            self.assertTrue(state.game_over)
            self.assertEqual(state.draw, key == "draw_controllers")
            self.assertIsNone(state.pending_decision)
            self.assertIsNone(state.priority_player)
            self.assertEqual(state.priority_passes, [])
            with self.assertRaises(StateBasedExecutionError):
                commit_game_win(table, "B")
            self.assertEqual(len(table.events), 1)

    def test_loss_reason(self):
        table = self.table(scoped=True)
        roster = OutcomeRoster.current(table)
        with self.assertRaisesRegex(StateBasedExecutionError, "suppress"):
            commit_effect_outcomes(table, roster, losses=("D",), reason="draw")
        self.assertFalse(table.events)
        batch = commit_effect_outcomes(table, roster, draw_controllers=("D",), reason="draw")
        self.assertEqual(batch.draws, ("D",))
        self.assertFalse(batch.losses)
        self.assertEqual(table.active_seats, tuple("CBA"))
