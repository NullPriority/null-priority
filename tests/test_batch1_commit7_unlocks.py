"""Commit #7 Rust unlocks: Entrancing Melody and Deepfire Elemental."""

import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.announced_mana_value_target import (
    announced_mana_value_target_template,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.announced_mana_value_target import (
    bind_announced_mana_value_limit,
    declare_activation_artifact_or_creature_mana_value_equality,
    has_activation_mana_value_equality,
    has_cast_x_equality,
)
from quorune.rules.capabilities import load_default_capability_registry
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit7RustUnlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls.pinned_db = resolve_pinned_card_db()

    def _compile_pinned(self, name):
        with CardDatabase(self.pinned_db) as db:
            row = db.connection.execute(
                "SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", (name,)
            ).fetchone()
            self.assertIsNotNone(row, name)
            return compile_pinned_card(
                self.registry, db.by_oracle_id(row[0]),
                compile_card_fn=compile_oracle_card,
            )

    def test_entrancing_melody_exact_and_binds_cast_x_equality(self):
        ir = self._compile_pinned("Entrancing Melody")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        template_id, effects, schema, _ = announced_mana_value_target_template(
            "Gain control of target creature with mana value X.", has_cast_x=True,
        )
        self.assertTrue(template_id.startswith("announced-mana-value-target-v1+"))
        self.assertEqual("gain_control", effects[0]["op"])
        self.assertTrue(has_cast_x_equality(schema))
        bound = bind_announced_mana_value_limit(schema, 3, activation=False)
        self.assertEqual(3, bound["mana_value"])
        self.assertEqual(["creature"], list(bound["types_any"]))
        self.assertIsNone(
            announced_mana_value_target_template(
                "Gain control of target creature with mana value X.", has_cast_x=False,
            )
        )

    def test_deepfire_elemental_exact_and_binds_activation_x_equality(self):
        ir = self._compile_pinned("Deepfire Elemental")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.kind == "activated_ability")
        self.assertTrue(node.exact, node)
        schema = node.target_schema
        self.assertTrue(has_activation_mana_value_equality(schema))
        bound = bind_announced_mana_value_limit(schema, 2, activation=True)
        self.assertEqual(2, bound["mana_value"])
        self.assertEqual(["artifact", "creature"], list(bound["types_any"]))

        # Negative check: noncreature-artifact schema must NOT accept artifact-or-creature declarer.
        with self.assertRaises(ValueError):
            declare_activation_artifact_or_creature_mana_value_equality(
                {
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "count": 1,
                    "types_any": ["artifact"],
                    "types_none": ["creature"],
                    "mana_value": 0,
                }
            )


if __name__ == "__main__":
    unittest.main()
