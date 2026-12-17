import unittest

from quorune.engine import CommanderEngine
from quorune.mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, MandatoryLinkedLoopWatch
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticNodeError
from quorune.semantic_runtime.executor import execute_intent_plan
from quorune.semantic_runtime.player_outcomes import SimultaneousResultHandler
from quorune.trigger_targeting import _observe_mandatory_position


class ResultIntegrationTests(unittest.TestCase):
    seats = tuple("ABCDEF")

    def engine(self, limited=False):
        spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, self.seats, radius=1) if limited else None
        state = GameState("results", GameConfig(multiplayer=spec),
                          {s: PlayerState(s, s) for s in self.seats}, {}, {},
                          {s: [] for s in self.seats}, list(self.seats), None, None)
        engine = CommanderEngine(None, state)
        engine._begin_turn(TurnEntry("T1", "E"))
        return engine

    def apply_result(self, engine, **fields):
        active = tuple(engine.active_seats)
        context = ReadOnlyHandlerContext("A", "result effect",
                                         ReadOnlyRulesQuery(self.seats, active, active))
        plan = SimultaneousResultHandler().lower(dict(op="simultaneous_result", **fields), context)
        execute_intent_plan(engine, plan)

    def test_terminal(self):
        engine = self.engine()
        self.apply_result(engine, result="draw")
        self.assertEqual(list(self.seats), engine.state.eliminated_players)
        self.assertTrue(engine.state.draw)
        self.assertFalse(engine.active_seats)

    def test_conflict(self):
        engine = self.engine()
        self.apply_result(engine, result="win", losses=["A"])
        self.assertEqual(["A"], engine.state.eliminated_players)
        self.assertFalse(engine.state.game_over)
        self.assertIsNone(engine.state.winner)

    def test_repair274_integrated_result_ResultIntegrationTests_scope(self):
        engine = self.engine(True)
        with self.assertRaises(SemanticNodeError):
            self.apply_result(engine, result="draw", losses=["C"])
        self.assertFalse(engine.state.eliminated_players)
        self.apply_result(engine, result="draw")
        self.assertEqual(["A", "B", "F"], engine.state.eliminated_players)
        self.assertFalse(engine.state.game_over)

    def test_loop(self):
        engine = self.engine(True)
        engine.state.mandatory_linked_loop = MandatoryLinkedLoopWatch(schema_version=2)

        def observe(cursor):
            return _observe_mandatory_position(
                engine, "a" * 64, cursor, family=LINKED_EXILE_LOOP_FAMILY,
                reason="mandatory recurrence", controllers=lambda: ("B", "A", "B"),
            )

        self.assertFalse(observe("S1"))
        self.assertFalse(engine.state.eliminated_players)
        self.assertTrue(observe("S2"))
        self.assertEqual(["A", "B", "C", "F"], engine.state.eliminated_players)
        self.assertFalse(engine.state.game_over)
        self.assertIsNone(engine.state.mandatory_linked_loop.cursor)
