from types import SimpleNamespace
from unittest import TestCase

from quorune.compiler.keyword_event_effect_nodes import FixedKeywordEventEffectSpec
from quorune.rules.provoke_shapes import provoke_program_runtime_dependencies


class ProvokeShapeTests(TestCase):
    def setUp(self):
        spec = FixedKeywordEventEffectSpec(keyword="provoke")
        self.program = SimpleNamespace(
            coverage=["provoke"], active_zone="battlefield", event=spec.event,
            event_condition=spec.event_condition, target_schema=spec.target_schema,
            effects=list(spec.effects),
        )

    def test_compiler_shape_and_unrelated_program(self):
        self.assertEqual(provoke_program_runtime_dependencies(self.program), (
            "trigger.keyword.provoke.fixed", "combat.block.requirement_this_combat",
            "effect.choice.optional_fixed", "permanent.untap.effect",
            "target.revalidate_resolution",
        ))
        self.assertEqual(provoke_program_runtime_dependencies(SimpleNamespace(coverage=[])), ())

    def test_numeric_aliases_fail_independently(self):
        result = self.program.effects[0]["effects"][0]
        for record, key, aliases in (
            (self.program.target_schema, "count", (True, 1.0)),
            (result, "untap_blocker", (1, 1.0)),
        ):
            original = record[key]
            for alias in aliases:
                with self.subTest(field=key, alias=alias):
                    record[key] = alias
                    with self.assertRaisesRegex(ValueError, "Provoke"):
                        provoke_program_runtime_dependencies(self.program)
                    self.assertIs(record[key], alias)
                    record[key] = original
