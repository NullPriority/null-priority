from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.permanent_designations import InfinityGrant
from quorune.rules.state_triggers import state_trigger_available
from quorune.semantic_runtime.values import SemanticNodeError, resolve_semantic_value
from tests import test_public_state_triggers as fixtures


class GrantTests(fixtures.actions.InheritedNativeFixture, unittest.TestCase):
    original = "The Soul Stone"

    @classmethod
    def setUpClass(cls):
        fixtures.NineLivesNativeTests.setUpClass.__func__(cls)

    def test_selected_step_child(self):
        for index, name in enumerate((self.original, "The Mind Stone")):
            game = self.session(287186 + index)
            source = self.add(game.engine, name)
            programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
            child, = (p for p in programs if InfinityGrant.is_candidate(p))

            def available(program):
                return state_trigger_available(game.engine, source, program)

            self.assertFalse(available(child))
            source.harnessed = True
            self.assertTrue(available(child))
            with self.assertRaises(GameRuleError):
                available(replace(child, capability_dependencies=[], capability_closure=None))
            source.face_down = True
            self.assertFalse(available(child))
            source.face_down = False
            source.phased_out = True
            self.assertFalse(available(child))


class AmountTests(unittest.TestCase):
    def test_dependent_x(self):
        for first in (0, 3):
            card = CardInstance("p1", "r1", "o1", "Source", "B", "B", "battlefield")
            card.monstrous_value = first
            card.counters["charge"] = 6
            live = CardInstance.from_dict(card.to_dict())
            host = SimpleNamespace(state=SimpleNamespace(cards={live.object_id: live}))
            item = StackItem("s1", "r2", "triggered", "A", "Dependent",
                             source_object_id=live.object_id, x_value=5,
                             context={"source_logical_object_id": live.logical_object_id})
            ref = "$source.monstrosity_x"
            self.assertEqual([first, 5], resolve_semantic_value(host, [ref, "$x"], item))
            item.context["source_logical_object_id"] = "earlier"
            with self.assertRaises(SemanticNodeError):
                resolve_semantic_value(host, ref, item)
