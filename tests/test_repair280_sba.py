import unittest

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.semantic_runtime.intents import SimultaneousResultIntent
from quorune.state_based_execution import (
    StateBasedExecutionError, commit_principal_pass, prepare_principal_pass,
)
from tests import test_repair274_integrated_result as results


class ResultChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = results.ResultIntegrationTests()

    def test_actor(self):
        for limited in (False, True):
            game = self.fixture.engine(limited)
            frame = StackItem("one", "S1", "triggered_ability", "B", "draw",
                              context={"currently_resolving": True})
            game.state.stack.append(frame)
            with self.assertRaises(GameRuleError):
                game.player_outcome_intent(SimultaneousResultIntent("A", (), "effect", False))
            self.assertEqual([frame], game.state.stack)
            self.assertFalse(game.state.eliminated_players)
            game.player_outcome_intent(SimultaneousResultIntent("B", (), "effect", False))
            self.assertEqual(list("ABC") if limited else list("ABCDEF"), game.state.eliminated_players)
            self.assertEqual(not limited, game.state.draw)

    def test_repair280_sba_ResultChecks_shape(self):
        game = self.fixture.engine()
        for invalid in ("AB", "", None, ("A", "A"), ("A", []), {"B": True}):
            with self.subTest(invalid=invalid), self.assertRaises(GameRuleError):
                game.player_outcome_intent(SimultaneousResultIntent("A", invalid, "effect", bool(invalid)))
            self.assertFalse(game.state.eliminated_players)
            self.assertFalse(game.state.game_over)

    def test_repair280_sba_ResultChecks_collision(self):
        for order in (("B", "A"), ("A", "B")):
            game = self.fixture.engine()
            game.state.stack.extend(StackItem(s, "S" + s, "triggered_ability", s, "old")
                                    for s in "ABC")
            self.fixture.apply_result(game, result="win", losses=order)
            self.assertEqual(["A", "B"], game.state.eliminated_players)
            self.assertEqual(["C"], [frame.controller for frame in game.state.stack])
            self.assertFalse(game.state.game_over)
        game = self.fixture.engine()
        self.fixture.apply_result(game, result="win", losses=("B",))
        self.assertEqual("A", game.state.winner)

    def test_repair280_sba_ResultChecks_pass(self):
        game = self.fixture.engine(True)
        game.state.players["A"].life = 0
        plan = prepare_principal_pass(game)
        game._eliminate_players(["C"], reason="conceded")
        with self.assertRaises(StateBasedExecutionError):
            commit_principal_pass(game, plan)
        self.assertEqual(["C"], game.state.eliminated_players)
        game._stabilize()
        self.assertEqual(["C", "A"], game.state.eliminated_players)

    def test_repair280_sba_ResultChecks_discovery(self):
        from tests.test_received_damage_loop import ReceivedDamageLoopTests

        ReceivedDamageLoopTests.setUpClass()
        self.addCleanup(ReceivedDamageLoopTests.tearDownClass)
        helper = ReceivedDamageLoopTests()
        for limited in (False, True):
            game, _, _ = helper._scene(61127042)
            if limited:
                # All four seats can see each other. Preserve the reciprocal
                # damage path while exercising scoped controller discovery.
                seats = tuple(game.state.turn_order)
                spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, radius=2)
                game.state.config.multiplayer = spec
                game.state.influence_snapshot = spec.turn_start(seats).influence
            for _ in range(10):
                if game.state.game_over:
                    break
                helper.resolve_top(game)
            self.assertTrue(game.state.draw)
            self.assertEqual(1, len(helper._loop_draws(game)))
            self.assertFalse(game.engine.active_seats)
