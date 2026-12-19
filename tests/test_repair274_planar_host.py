import unittest
from unittest.mock import patch

from quorune.engine import CommanderEngine
from quorune.semantics import SemanticRegistry
from tests import test_planar_roll as rolls


class Catalog:
    def __deepcopy__(self, memo):
        raise AssertionError("database cannot be copied")


class PlanarHostTests(unittest.TestCase):
    def setUp(self):
        fixture = rolls.PlanarRollTests()
        fixture.setUp()
        self.table = fixture.table
        self.actor = fixture.a
        state = fixture.host.state
        state.planar_table = self.table
        self.engine = CommanderEngine(Catalog(), state, SemanticRegistry(include_builtin_packs=False))

    def test_detached_engine(self):
        original = self.engine
        with patch(rolls.SAMPLE, return_value=2):
            table, rolled = self.table.forced(original, self.actor)
        self.assertIs(rolled.card_db, original.card_db)
        self.assertIs(rolled.turn_priority.host, rolled)
        self.assertIsNot(rolled.semantics, original.semantics)
        self.assertIsNot(rolled._semantic_trust_cache, original._semantic_trust_cache)
        self.assertFalse(original.state.stack)
        self.assertIs(original.state.planar_table, self.table)
        trigger = rolled.state.stack[-1]
        walked, resolved = table.resolve_walk(rolled, trigger.stack_id)
        self.assertTrue(walked.events[-1].resolved)
        self.assertFalse(resolved.state.stack)
        _, departed = table.depart(rolled, (self.actor,))
        self.assertFalse(departed.state.stack)
        self.assertIs(rolled.state.stack[-1], trigger)
        self.assertFalse(table.events[-1].resolved)

    def test_failed_special(self):
        original = self.engine
        actor = self.actor
        passes = list(original.state.priority_passes)

        def fail(staged):
            self.assertIs(staged.card_db, original.card_db)
            self.assertTrue(staged.state.stack)
            staged.state.players[actor].life = 1
            staged.state.priority_passes.clear()
            raise RuntimeError("rollback")

        with patch(rolls.SAMPLE, return_value=2), patch.object(CommanderEngine, "_stabilize", fail):
            with self.assertRaisesRegex(RuntimeError, "rollback"):
                self.table.special(original, actor)
        self.assertEqual(original.state.players[actor].life, 20)
        self.assertEqual(original.state.priority_passes, passes)
        self.assertFalse(original.state.stack)
        self.assertIs(original.state.planar_table, self.table)
