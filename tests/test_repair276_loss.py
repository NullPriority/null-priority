import unittest

from quorune.engine import CommanderEngine
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.semantic_runtime.intents import SimultaneousResultIntent, WinGameIntent
from quorune.state_based_execution import OutcomeRoster, commit_effect_outcomes
from quorune.turn_priority_owner import commit_confirmed_concession


class LiveResultTests(unittest.TestCase):
    def engine(self, variant=Variant.EMPEROR, teams="xxxyyy", **options):
        seats = tuple("ABCDEF")
        spec = VariantSpec.resolve(variant, seats, teams=tuple(teams), **options)
        state = GameState("results", GameConfig(multiplayer=spec),
                          {s: PlayerState(s, s) for s in seats}, {}, {},
                          {s: [] for s in seats}, list(seats), None, None)
        engine = CommanderEngine(None, state)
        engine._begin_turn(TurnEntry("T1", "E"))
        return engine

    def test_repair276_loss_LiveResultTests_roles(self):
        game = self.engine()
        self.assertEqual(OutcomeRoster.current(game).emperors, frozenset("BE"))
        commit_confirmed_concession(game, "A", {"confirm_concede": True})
        self.assertEqual(game.state.eliminated_players, ["A"])
        self.assertFalse(game.state.game_over)
        commit_confirmed_concession(game, "B", {"confirm_concede": True})
        self.assertEqual(game.state.eliminated_players, list("ABC"))
        self.assertEqual(game.state.winner, "D")
        self.assertIsNone(game.state.priority_player)

    def test_replacement(self):
        game = self.engine()
        game.player_outcome_intent(WinGameIntent("B", "B"))
        self.assertEqual(game.state.eliminated_players, ["D", "F"])
        self.assertEqual(tuple(game.active_seats), tuple("ABCE"))
        self.assertFalse(game.state.game_over)

    def test_emperor_draw(self):
        game = self.engine()
        game.player_outcome_intent(SimultaneousResultIntent("A", (), "draw effect", False))
        self.assertEqual(game.state.eliminated_players, list("ABCF"))
        self.assertFalse(game.state.draw)
        self.assertEqual(game.state.winner, "D")

    def test_alliance(self):
        game = self.engine(Variant.ALTERNATING_TEAMS, "xyzxyz", radius=None)
        for seat, expected in (("D", ()), ("A", (("A", "D"),))):
            result = commit_effect_outcomes(game, OutcomeRoster.current(game),
                                            losses=(seat,), reason="loss effect")
            self.assertEqual(result.lost_teams, expected)
            self.assertFalse(game.state.game_over)

    def test_union(self):
        game = self.engine(Variant.ALTERNATING_TEAMS, "xyzxyz", radius=1)
        roster = OutcomeRoster.current(game)
        self.assertFalse(roster.resolve(draw_controllers=("A",)).drawn_teams)
        result = commit_effect_outcomes(game, roster, draw_controllers=("B", "A", "B"),
                                        reason="mandatory recurrence")
        self.assertEqual(result.drawn_teams, (("C", "F"),))
        self.assertEqual(result.draws, tuple("ABCF"))
        self.assertEqual(tuple(game.active_seats), ("D", "E"))
        self.assertFalse(game.state.game_over)

    def test_repair276_loss_LiveResultTests_conflict(self):
        for losses in (("A", "B"), ("B", "A")):
            game = self.engine(Variant.ALTERNATING_TEAMS, "xyzxyz", radius=None)
            game.player_outcome_intent(SimultaneousResultIntent("A", losses, "effect", True))
            self.assertEqual(game.state.eliminated_players, ["A", "B"])
            self.assertFalse(game.state.game_over)
