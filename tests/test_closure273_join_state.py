import unittest

from tests.test_impl255_05 import Table
from quorune.rules.influence_snapshot import InfluenceSnapshot
from quorune.semantic_runtime.intents import WinGameIntent
from quorune.state_based_execution import (
    OutcomeRoster, StateBasedExecutionError, commit_effect_outcomes,
)


class StateJoinTests(unittest.TestCase):
    def table(self, radius=None):
        table = Table()
        config = table.state.config
        config.format_name = "emperor"
        config.giant_teams = None
        seats = table.active_seats
        config.emperor_roster = OutcomeRoster(
            seats, seats, (("D", "C"), ("B", "A")), frozenset("DB"),
        )
        if radius is not None:
            table.state.influence_snapshot = InfluenceSnapshot(seats, (radius,) * 4)
        return table

    def test_scoped_win(self):
        for _ in range(2):
            table = self.table(1)
            table.player_outcome_intent(WinGameIntent("D", "D"))
            self.assertEqual(table.events, [("win effect", ("A",))])
            self.assertFalse(table.state.game_over)
            self.assertEqual(table.active_seats, tuple("DCB"))
            self.assertNotIn("B", dict(OutcomeRoster.current(table).ranges)["D"])

    def test_stale_scope(self):
        table = self.table(1)
        old = OutcomeRoster.current(table)
        table.state.influence_snapshot = InfluenceSnapshot(table.active_seats, (0,) * 4)
        with self.assertRaises(StateBasedExecutionError):
            commit_effect_outcomes(table, old, wins=("D",), reason="win")
        self.assertFalse(table.events)
        self.assertFalse(table.state.game_over)

    def test_role_results(self):
        for seat, expected in (("D", ("D", "C")), ("C", ("C",))):
            for key, field in (("wins", "winners"), ("losses", "losses"),
                               ("draw_controllers", "draws")):
                with self.subTest(seat=seat, field=field):
                    table = self.table(0 if field == "draws" else None)
                    batch = commit_effect_outcomes(
                        table, OutcomeRoster.current(table), reason=key, **{key: (seat,)},
                    )
                    self.assertEqual(getattr(batch, field), expected)

    def test_prior_loss(self):
        table = self.table()
        table.active_seats = tuple("DBA")
        roster = OutcomeRoster.current(table)
        self.assertFalse(roster.resolve().winners)
        batch = commit_effect_outcomes(table, roster, losses=("B",), reason="effect")
        self.assertEqual(batch.winners, ("D", "C"))
        self.assertEqual(table.state.winner, "D")

    def test_overlap(self):
        table = self.table(1)
        table.state.config.format_name = "commander"
        table.state.config.emperor_roster = None
        batch = commit_effect_outcomes(
            table, OutcomeRoster.current(table), draw_controllers=("D", "C"), reason="loop",
        )
        self.assertEqual(batch.draws, tuple("DCBA"))
        self.assertTrue(table.state.draw)
        self.assertFalse(batch.losses)

    def test_repeated_cursor(self):
        from quorune.mandatory_loop_model import (
            MandatoryLinkedLoopWatch, LINKED_EXILE_LOOP_FAMILY,
        )
        from quorune.trigger_targeting import _observe_mandatory_position

        table = self.table(0)
        table.state.config.format_name = "commander"
        table.state.config.emperor_roster = None
        table.state.active_player = "A"
        table.state.mandatory_linked_loop = MandatoryLinkedLoopWatch()

        def observe(cursor):
            return _observe_mandatory_position(
                table, "a" * 64, cursor, reason="loop", family=LINKED_EXILE_LOOP_FAMILY,
                controllers=lambda: ("A", "C", "A"),
            )

        self.assertFalse(observe("one"))
        self.assertFalse(observe("one"))
        self.assertFalse(table.events)
        from types import SimpleNamespace
        from quorune.trigger_targeting import record_linked_loop_decision
        record_linked_loop_decision(table.state, SimpleNamespace(kind="optional"))
        self.assertFalse(observe("two"))
        record_linked_loop_decision(
            table.state, SimpleNamespace(kind="priority", responses={"B": {"action": "pass"}}),
        )
        self.assertTrue(observe("three"))
        self.assertEqual(table.active_seats, ("D", "B"))
        self.assertFalse(table.state.game_over)
        self.assertIsNone(table.state.mandatory_linked_loop.anchor)
