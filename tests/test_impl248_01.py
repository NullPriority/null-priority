"""Integration at the principal SBA boundary with synthetic shared-pair config."""
import unittest
from dataclasses import replace
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.counter_state import CounterChange, commit_counter_changes, plan_counter_changes
from quorune.record import authoritative_state_hash
from quorune.state_based_execution import (
    OutcomeRoster, StateBasedExecutionError, commit_effect_outcomes,
    commit_game_draw, commit_game_win, commit_state_based_principal_changes,
)


class OutcomeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def engine(self, *, pairs=True):
        game = make_session(
            self.db, self.first, self.second, players=4, seed=10403,
            auto_pass_empty=False, prepared_rules_by_players=self.prepared,
        )
        keep_all(game)
        engine = game.engine
        if pairs:
            engine.state.config = replace(
                engine.state.config, format_name="two_headed_giant",
                giant_teams={"A": "red", "B": "red", "C": "blue", "D": "blue"},
            )
        return engine

    @staticmethod
    def poison(engine, *changes):
        requests = tuple(CounterChange("player", s, "poison", n) for s, n in changes)
        commit_counter_changes(engine, plan_counter_changes(engine, requests))

    def test_pair_poison_crossing_rolls_back_and_replays(self):
        engine = self.engine()
        self.poison(engine, ("A", 10))
        commit_state_based_principal_changes(engine)
        self.assertEqual(4, len(engine.active_seats))
        self.poison(engine, ("A", 4))
        commit_state_based_principal_changes(engine)
        self.assertEqual(4, len(engine.active_seats))
        before = authoritative_state_hash(engine.state)

        def cross():
            self.poison(engine, ("B", 1))
            self.assertEqual([15, 15], [engine.state.players[s].poison for s in "AB"])
            self.assertEqual(4, len(engine.active_seats))
            self.assertTrue(commit_state_based_principal_changes(engine))
            self.assertCountEqual("CD", engine.active_seats)
            self.assertTrue(engine.state.game_over)
            self.assertFalse(engine.state.draw)
            self.assertIn(engine.state.winner, "CD")
            self.assertIsNone(engine.state.priority_player)
            return authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(RuntimeError, "rollback"), engine.transaction():
            expected = cross()
            raise RuntimeError("rollback")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(expected, cross())

    def test_simultaneous_poison_defeats_draw(self):
        engine = self.engine()
        self.poison(engine, ("A", 15), ("D", 15))
        self.assertTrue(commit_state_based_principal_changes(engine))
        self.assertEqual([], engine.active_seats)
        self.assertTrue(engine.state.game_over)
        self.assertTrue(engine.state.draw)
        self.assertIsNone(engine.state.winner)

    def test_ordinary_poison_is_individual(self):
        engine = self.engine(pairs=False)
        self.poison(engine, ("A", 9), ("B", 10))
        self.assertTrue(commit_state_based_principal_changes(engine))
        self.assertCountEqual("ACD", engine.active_seats)
        self.assertFalse(engine.state.game_over)

    def test_pair_win_publishes_only_public_roster_once(self):
        engine = self.engine()
        with patch.object(engine, "_log", wraps=engine._log) as log:
            commit_game_win(engine, "B")
            commit_game_draw(engine, reason="late result")
        win, = [call for call in log.call_args_list if call.args[1] == "game.win"]
        self.assertEqual({"winners": win.kwargs["changed_players"]}, win.args[3])
        self.assertCountEqual("AB", win.args[3]["winners"])
        self.assertFalse(engine.state.draw)
        self.assertTrue(engine.state.game_over)
        self.assertIsNone(engine.state.priority_player)

    def test_effect_draw_departs_without_loss_trigger_or_remote_priority_loss(self):
        from quorune.player_result_events import PLAYER_LOST_GAME_EVENT

        engine = self.engine(pairs=False)
        roster = OutcomeRoster.current(engine)
        roster = replace(roster, ranges=tuple(
            (s, frozenset("B" if s == "A" else "")) for s in roster.active
        ))
        engine.state.priority_player = "A"
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            result = commit_effect_outcomes(engine, roster, draw_controllers=("A",), reason="draw effect")
        self.assertCountEqual("AB", result.draws)
        self.assertNotIn(PLAYER_LOST_GAME_EVENT, [call.args[0] for call in events.call_args_list if call.args])
        self.assertCountEqual("CD", engine.active_seats)
        self.assertIn(engine.state.priority_player, engine.active_seats)
        self.assertFalse(engine.state.game_over)
        self.assertFalse(engine.state.draw)
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(StateBasedExecutionError, "Stale"):
            commit_effect_outcomes(engine, roster, draw_controllers=("A",), reason="repeated")
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_scoped_win_uses_only_nearby_opponents(self):
        engine = self.engine(pairs=False)
        roster = OutcomeRoster.current(engine)
        roster = replace(roster, teams=(("A", "B"), ("C", "D")), ranges=tuple(
            (s, frozenset("BC" if s == "A" else "")) for s in roster.active
        ))
        result = commit_effect_outcomes(engine, roster, wins=("A",), reason="win effect")
        self.assertEqual(("C",), result.losses)
        self.assertCountEqual("ABD", engine.active_seats)
        self.assertFalse(engine.state.game_over)
        self.assertIsNone(engine.state.winner)

    def test_loss_overrides_win_before_terminal_write(self):
        engine = self.engine(pairs=False)
        batch = commit_effect_outcomes(
            engine, OutcomeRoster.current(engine), wins=("B",), losses=("B",), reason="one effect",
        )
        self.assertFalse(batch.winners)
        self.assertEqual(("B",), batch.losses)
        self.assertCountEqual("ACD", engine.active_seats)
        self.assertFalse(engine.state.game_over)

    def test_emperor_losses_close_once(self):
        engine = self.engine(pairs=False)
        roster = replace(
            OutcomeRoster.current(engine), teams=(("A", "B"), ("C", "D")),
            emperors=frozenset("AC"),
        )
        with patch.object(engine, "_log", wraps=engine._log) as log:
            batch = commit_effect_outcomes(engine, roster, losses=("C",), reason="one effect")
        self.assertCountEqual("CD", batch.losses)
        self.assertCountEqual("AB", batch.winners)
        self.assertTrue(engine.state.game_over)
        self.assertFalse(engine.state.draw)
        win, = [call for call in log.call_args_list if call.args[1] == "game.win"]
        self.assertEqual(list(batch.winners), win.args[3]["winners"])

    def test_mixed_departure_rejected_before_mutation(self):
        engine = self.engine(pairs=False)
        roster = OutcomeRoster.current(engine)
        roster = replace(roster, ranges=tuple((s, frozenset()) for s in roster.active))
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(StateBasedExecutionError, "Mixed draw and win/loss instruction"):
            commit_effect_outcomes(engine, roster, losses=("C",), draw_controllers=("B",), reason="mixed")
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_departed_partner_in_final_win_and_no_context_leak(self):
        engine = self.engine(pairs=False)
        engine._eliminate_players(["A"], reason="earlier loss")
        roster = replace(OutcomeRoster.current(engine), teams=(("A", "B"), ("C", "D")))
        with patch.object(engine, "_log", wraps=engine._log) as log:
            with self.assertRaisesRegex(RuntimeError, "abort"), engine.transaction():
                commit_effect_outcomes(engine, roster, losses=("D", "C"), reason="last opponents")
                self.assertEqual("B", engine.state.winner)
                win, = [call for call in log.call_args_list if call.args[1] == "game.win"]
                self.assertCountEqual("AB", win.args[3]["winners"])
                raise RuntimeError("abort")
        self.assertFalse(engine.state.game_over)
        engine._eliminate_players(["B", "C"], reason="other event")
        self.assertEqual("D", engine.state.winner)
