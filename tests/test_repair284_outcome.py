import unittest
from dataclasses import replace

from tests import test_repair274_integrated_result as fixtures
from quorune.compiler.resolution_effect_templates import typed_resolution_effect_template
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.state_based_execution import (
    OutcomeRoster, StateBasedExecutionError, commit_principal_pass, prepare_principal_pass,
)


class OutcomeTests(unittest.TestCase):
    engine = fixtures.ResultIntegrationTests.engine
    seats = fixtures.ResultIntegrationTests.seats

    def resolve(self, engine, text):
        template = typed_resolution_effect_template(text, card_name="Result")
        (effect,) = template[1]
        engine.apply_effect(effect, actor="A")

    def test_repair284_outcome_OutcomeTests_order(self):
        for pair in ("win and lose", "lose and win"):
            engine = self.engine()
            self.resolve(engine, f"You {pair} the game simultaneously.")
            self.assertEqual(["A"], engine.state.eliminated_players)
            self.assertIsNone(engine.state.winner)
        roster = OutcomeRoster.current(self.engine())
        self.assertEqual(("A",), roster.resolve(wins=("A",)).winners)
        self.assertFalse(roster.resolve(wins=("A",), win_prohibited=("A",)).winners)

    def test_repair284_outcome_OutcomeTests_draw(self):
        engine = self.engine()
        self.resolve(engine, "The game is a draw.")
        self.assertTrue(engine.state.draw)
        self.assertIsNone(engine.state.winner)
        self.assertFalse(engine.active_seats)

    def test_repair284_outcome_OutcomeTests_scope(self):
        engine = self.engine(True)
        frame = StackItem("S1", "S1", "spell", "A", "Result")
        engine.state.stack.append(frame)
        for invalid in (0, "", None):
            frame.context["currently_resolving"] = invalid
            with self.assertRaises(GameRuleError):
                self.resolve(engine, "The game is a draw.")
            self.assertFalse(engine.state.eliminated_players)
        engine.state.stack.pop()
        self.resolve(engine, "The game is a draw.")
        self.assertEqual(tuple("CDE"), tuple(engine.active_seats))
        self.assertFalse(engine.state.game_over)

    def test_repair284_outcome_OutcomeTests_union(self):
        roster = OutcomeRoster.current(self.engine(True))
        for controllers in ("AB", "BA"):
            self.assertEqual(tuple("ABCF"), roster.resolve(draw_controllers=tuple(controllers)).draws)
            with self.assertRaises(StateBasedExecutionError):
                roster.resolve(draw_controllers=tuple(controllers), wins=("E",), win_prohibited=("E",))

    def test_repair284_outcome_OutcomeTests_frozen(self):
        engine = self.engine()
        engine.state.players["A"].life = 0
        plan = prepare_principal_pass(engine)
        with self.assertRaises(StateBasedExecutionError):
            commit_principal_pass(engine, replace(plan, candidates=("A", "A")))
        self.assertFalse(engine.state.eliminated_players)
        self.assertTrue(commit_principal_pass(engine, plan))
        self.assertEqual(["A"], engine.state.eliminated_players)
