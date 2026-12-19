from dataclasses import replace
import unittest

from quorune.compiler.resolution_effect_templates import typed_resolution_effect_template
from quorune.errors import GameRuleError, StateInvariantError
from quorune.model import StackItem
from quorune.state_based_execution import (
    StateBasedExecutionError, commit_principal_pass, prepare_principal_pass,
)
from tests import test_repair274_integrated_result as fixtures


class Conditions(unittest.TestCase):
    def scene(self, text, limited=False):
        engine = fixtures.ResultIntegrationTests().engine(limited)
        _, effects, schema, _ = typed_resolution_effect_template(text, card_name="Outcome")
        self.assertIsNone(schema)
        frame = StackItem("one", "S1", "triggered_ability", "B", "Outcome")
        engine.state.stack.append(frame)
        engine.state.priority_player = None
        return engine, dict(stack_ref=frame.ref, effects=list(effects), destination=None, note="")

    def test_repair282_condition_Conditions_collision(self):
        for text in ("You simultaneously win and lose the game.",
                     "You win and lose the game simultaneously."):
            engine, args = self.scene(text)
            engine._continue_resolution(**args)
            self.assertEqual(["B"], engine.state.eliminated_players)
            self.assertFalse(engine.state.game_over)
            self.assertIsNone(engine.state.winner)
        for text in ("You win the game. You lose the game.", "The game is a draw unless you pay {1}."):
            template = typed_resolution_effect_template(text, card_name="Outcome")
            self.assertTrue(template is None or template[0] != "simultaneous-result-v1")

    def test_repair282_condition_Conditions_terminal(self):
        for _ in range(2):
            engine, args = self.scene("The game is a draw.")
            engine._counter_stack_item("S1", as_rule=True)
            with self.assertRaises((GameRuleError, StateInvariantError)):
                engine._continue_resolution(**args)
            self.assertFalse(engine.state.game_over)
            self.assertFalse(engine.state.eliminated_players)
            engine, args = self.scene("The game is a draw.")
            engine._continue_resolution(**args)
            self.assertTrue(engine.state.draw)
            self.assertIsNone(engine.state.winner)
            self.assertFalse(engine.active_seats)

    def test_range(self):
        engine, args = self.scene("The game is a draw.", True)
        engine.state.stack[-1].controller = "C"
        engine._continue_resolution(**args)
        self.assertEqual(list("BCD"), engine.state.eliminated_players)
        self.assertFalse(engine.state.game_over)
        self.assertEqual("E", engine.state.priority_player)

    def test_repair282_condition_Conditions_union(self):
        from quorune.mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, MandatoryLinkedLoopWatch
        from quorune.trigger_targeting import _observe_mandatory_position

        for order in ("AC", "CA"):
            engine = fixtures.ResultIntegrationTests().engine(True)
            engine.state.mandatory_linked_loop = MandatoryLinkedLoopWatch(schema_version=2)
            for cursor in ("S1", "S2"):
                observed = _observe_mandatory_position(
                    engine, "b" * 64, cursor, family=LINKED_EXILE_LOOP_FAMILY,
                    reason="mandatory recurrence", controllers=lambda: tuple(order),
                )
                self.assertEqual(cursor == "S2", observed)
                if not observed:
                    self.assertFalse(engine.state.eliminated_players)
            self.assertEqual(list("ABCDF"), engine.state.eliminated_players)
            self.assertEqual("E", engine.state.winner)

    def test_repair282_condition_Conditions_pass(self):
        engine = fixtures.ResultIntegrationTests().engine()
        for seat in "AB":
            engine.state.players[seat].life = 0
        plan = prepare_principal_pass(engine)
        with self.assertRaises(StateBasedExecutionError):
            commit_principal_pass(engine, replace(plan, prevented=("C",)))
        self.assertFalse(engine.state.eliminated_players)
        engine._stabilize()
        self.assertEqual(list("AB"), engine.state.eliminated_players)
        engine._stabilize()
        self.assertEqual(list("AB"), engine.state.eliminated_players)
