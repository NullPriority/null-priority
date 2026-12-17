from dataclasses import replace
import unittest

from _quorune_rules_native import native_surveil_return_body
from quorune.errors import GameRuleError
from quorune.rules.surveil_reflexive import compiled, consequence, dependencies, optional_effect


class SurveilEntryReturnTests(unittest.TestCase):
    def test_native_ingress_and_target_timing(self):
        text = "Surveil 4. When you do, you may return target nonland permanent an opponent controls to its owner's hand."
        self.assertTrue(native_surveil_return_body(text))
        for word in ("When", "nonland", "may", "opponent"):
            self.assertFalse(native_surveil_return_body(text.replace(word, "other")))
        _, effects, schema, mechanics = compiled()
        self.assertIsNone(schema)
        self.assertTrue(dependencies(effects, schema, mechanics))
        child = consequence()
        self.assertEqual(child.target_schema["controller_relation"], "opponent")
        self.assertEqual(tuple(child.target_schema["types_none"]), ("land",))
        self.assertEqual(optional_effect(child)["effects"], [{"op": "bounce", "card": "$target.0"}])
        self.assertFalse(dependencies(effects, child.target_schema, mechanics))
        with self.assertRaises(GameRuleError):
            optional_effect(replace(child, target_schema={**child.target_schema, "controller_relation": "you"}))
