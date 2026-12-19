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

    def test_simultaneous_result_handler_validates_and_guards_outcomes(self):
        from types import SimpleNamespace
        from quorune.model import CardInstance, GameState
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.player_outcomes import SimultaneousResultHandler

        handler = SimultaneousResultHandler()
        self.assertEqual(("outcome.simultaneous.result",), handler.capability_dependencies)

        def ctx(actor, active, *, enforce=True):
            def require_active(seat):
                if enforce and seat not in active:
                    raise SemanticNodeError(f"Seat {seat} is not active")

            return SimpleNamespace(
                actor=actor, default_reason="simultaneous test",
                query=SimpleNamespace(require_active_seat=require_active),
            )

        game = self.fixture.engine(True)
        active = set(game.active_seats)
        draw_intent, = handler.lower({"op": "simultaneous_result", "result": "draw"}, ctx("A", active)).intents
        self.assertEqual(SimultaneousResultIntent("A", (), "simultaneous test", False), draw_intent)
        self_conflict, = handler.lower(
            {"op": "simultaneous_result", "result": "controller_win_and_loss"}, ctx("A", active)
        ).intents
        self.assertEqual(SimultaneousResultIntent("A", ("A",), "simultaneous test", True), self_conflict)
        win_intent, = handler.lower(
            {"op": "simultaneous_result", "result": "win", "losses": ["B", "C"]}, ctx("A", active)
        ).intents
        self.assertEqual(SimultaneousResultIntent("A", ("B", "C"), "simultaneous test", True), win_intent)

        for bad in (
            {"op": "win_game", "result": "draw"},
            {"op": "simultaneous_result", "result": "draw", "losses": ["B"]},
            {"op": "simultaneous_result", "result": "controller_win_and_loss", "losses": ["A"]},
            {"op": "simultaneous_result", "result": "win", "losses": []},
            {"op": "simultaneous_result", "result": "win", "losses": ["B", "B"]},
            {"op": "simultaneous_result", "result": "win", "losses": "B"},
            {"op": "simultaneous_result", "result": "loss"},
        ):
            with self.subTest(bad=bad), self.assertRaises(SemanticNodeError):
                handler.lower(bad, ctx("A", active))

        # Mutation guard: removing require_active_seat would admit an eliminated seat.
        eliminated = active - {"F"}
        with self.assertRaises(SemanticNodeError):
            handler.lower({"op": "simultaneous_result", "result": "win", "losses": ["F"]}, ctx("A", eliminated))
        self.assertEqual(
            SimultaneousResultIntent("A", ("F",), "simultaneous test", True),
            handler.lower(
                {"op": "simultaneous_result", "result": "win", "losses": ["F"]},
                ctx("A", eliminated, enforce=False),
            ).intents[0],
        )

        # CR 104.3f end-to-end (unlimited range): controller_win_and_loss eliminates controller, never grants win.
        unlimited = self.fixture.engine(False)
        unlimited.player_outcome_intent(self_conflict)
        self.assertEqual(["A"], unlimited.state.eliminated_players)
        self.assertIsNone(unlimited.state.winner)
        self.assertFalse(unlimited.state.game_over)

        # CR 104.3f + CR 801.14 (limited range 1): opponents in range lose while controller still loses.
        game.player_outcome_intent(self_conflict)
        self.assertEqual(["A", "B", "F"], game.state.eliminated_players)
        self.assertIsNone(game.state.winner)
        self.assertFalse(game.state.game_over)

        # CR 104.4e / 801.15 replay & privacy: scoped draw leaves outside seats and hidden zones intact.
        scoped = self.fixture.engine(True)
        secret_id = "hidden-d-card"
        scoped.state.cards[secret_id] = CardInstance(
            secret_id, "D01", "secret", "Secret D Card", "D", "D", "library",
        )
        scoped.state.players["D"].zones["library"].append(secret_id)
        scoped_draw, = handler.lower({"op": "simultaneous_result", "result": "draw"}, ctx("B", set(scoped.active_seats))).intents
        scoped.player_outcome_intent(scoped_draw)
        self.assertEqual(list("ABC"), scoped.state.eliminated_players)
        self.assertEqual(list("DEF"), list(scoped.active_seats))
        self.assertFalse(scoped.state.draw)
        event_text = str([event.to_dict() for event in scoped.state.events])
        self.assertNotIn("Secret D Card", event_text)
        self.assertNotIn(secret_id, event_text)
        restored = GameState.from_dict(scoped.state.to_dict())
        self.assertEqual(scoped.state.eliminated_players, restored.eliminated_players)
        self.assertEqual(scoped.state.draw, restored.draw)
        self.assertEqual(scoped.state.game_over, restored.game_over)
        self.assertEqual(["D01"], [restored.cards[oid].ref for oid in restored.players["D"].zones["library"]])
