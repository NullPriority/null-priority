import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.compiler.keyword_event_effect_nodes import (
    fixed_keyword_event_effect_node, FixedKeywordEventEffectSpec,
)
from quorune.compiler.repeated_keyword_event_nodes import repeated_numeric_keyword_nodes
from quorune.compiler.ir_model import SourceSpan
from quorune.stack_resolution import FirebendingResolved


class TriggerTests(unittest.TestCase):
    def values(self, text, mechanics=()):
        return dict(node_id="attack", line=text, material_line=text, mechanics=mechanics,
                    span=SourceSpan(start=4, end=4+len(text), line=1),
                    capability_registry=None, capability_profile="traditional", residuals=[])

    def test_fire(self):
        host = Mock()
        spec = FixedKeywordEventEffectSpec("firebending", 3)
        program = SimpleNamespace(event=spec.event, effects=spec.effects,
            capability_dependencies=(spec.capability_id,), event_condition=spec.event_condition)
        host.semantics.get.return_value = program
        item = SimpleNamespace(kind="triggered_ability", controller="C", stack_id="S3", semantic_key="ability")
        FirebendingResolved.observe(host, item)
        host._dispatch_semantic_event.assert_called_once_with("player.firebends",
            {"player": "C", "stack_id": "S3"}, sources=host._semantic_event_sources.return_value)
        program.capability_dependencies = ()
        FirebendingResolved.observe(host, item)
        program.capability_dependencies = (spec.capability_id,)
        item.kind = "spell"
        FirebendingResolved.observe(host, item)
        self.assertEqual(host._dispatch_semantic_event.call_count, 1)

    def test_observers(self):
        for clause, event in (("you firebend", "player.firebends"),
                              ("a creature mentors another creature", "creature.mentors")):
            text = f"Whenever {clause}, draw a card."
            node = fixed_keyword_event_effect_node(**self.values(text))
            self.assertEqual(node.event, event)
            self.assertFalse(node.exact)
            self.assertTrue(node.effects[0]["private"])
            self.assertIsNone(fixed_keyword_event_effect_node(**self.values(text + " Gain 2 life.")))

    def test_repair277_triggers_TriggerTests_instances(self):
        for key in ("provoke", "frenzy", "poisonous", "annihilator"):
            text = "Provoke, provoke" if key == "provoke" else f"{key} 1, {key} 2"
            values = self.values(text, (key, key))
            nodes = repeated_numeric_keyword_nodes(**values)
            self.assertEqual(len(nodes), 2)
            self.assertNotEqual(nodes[0].node_id, nodes[1].node_id)
            self.assertLess(nodes[0].span.end, nodes[1].span.start)
            self.assertNotEqual(nodes[0].residual_ids, nodes[1].residual_ids)
            for i, node in enumerate(nodes, 1):
                self.assertFalse(node.exact)
                if key == "provoke":
                    self.assertEqual(node.target_schema["controller_seat"], "$context.defending_player")
                elif key == "poisonous":
                    self.assertEqual(node.effects[0]["amount"], i)
                    self.assertIn("damage.amount.positive", node.capability_dependencies)
                elif key == "frenzy":
                    self.assertEqual(node.effects[0]["power"], i)
                    self.assertIn("trigger.event.unblocked_attacker", node.capability_dependencies)
                else:
                    self.assertEqual(node.event_condition["value"], "$source.ref")
            values["mechanics"] = (key,)
            self.assertIsNone(repeated_numeric_keyword_nodes(**values))
