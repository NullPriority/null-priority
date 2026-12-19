"""Focused compiler, guard, and capability tests for Batch 3 Wave 9 (Echo Mage)."""

from __future__ import annotations

import unittest

from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_stack_spell_copy import fixed_stack_spell_copy_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.stack_spell_copy_shapes import fixed_stack_spell_copy_node_capabilities
from quorune.semantics import SemanticRegistry

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave9Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()

    def test_echo_mage_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Echo Mage", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(5, len(ir.faces[0].nodes))

        copy_once = ir.faces[0].nodes[2]
        copy_twice = ir.faces[0].nodes[4]
        self.assertEqual("fixed-instant-sorcery-copy-v1", copy_once.template_id)
        self.assertEqual("fixed-instant-sorcery-copy-twice-v1", copy_twice.template_id)
        self.assertEqual(copy_once.effects * 2, copy_twice.effects)
        self.assertEqual(copy_once.target_schema, copy_twice.target_schema)
        self.assertEqual(copy_once.capability_dependencies, copy_twice.capability_dependencies)
        self.assertIn("stack.copy.fixed_instant_or_sorcery", copy_twice.capability_dependencies)
        self.assertIn("continuous.characteristics.leveler_bands", copy_twice.capability_dependencies)
        self.assertIn("target.revalidate_resolution", copy_twice.capability_dependencies)

        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_echo_mage_copy_twice_guards_fail_closed(self):
        # Singular/plural mismatch rejected.
        self.assertIsNone(fixed_stack_spell_copy_template(
            "Copy target instant or sorcery spell twice. You may choose new targets for the copy."
        ))
        self.assertIsNone(fixed_stack_spell_copy_template(
            "Copy target instant or sorcery spell. You may choose new targets for the copies."
        ))
        # Valid controlled-twice form compiles with controller_relation="you".
        controlled = fixed_stack_spell_copy_template(
            "Copy target instant or sorcery spell you control twice. You may choose new targets for the copies."
        )
        self.assertIsNotNone(controlled)
        self.assertEqual("fixed-instant-sorcery-copy-controlled-twice-v1", controlled[0])
        self.assertEqual("you", controlled[2]["controller_relation"])

        # Shape closure accepts exact pair and rejects mismatched counts/refs/schemas.
        eff = {"op": "copy_stack_item", "stack": "$target.0"}
        schema = {
            "zones": ["stack"], "categories": ["spell"], "source_exclusion": True,
            "count": 1, "types_any": ["instant", "sorcery"],
        }
        mechs = ("fixed-stack-spell-copy", "cr-115-targets")
        self.assertEqual(
            ("stack.copy.fixed_instant_or_sorcery", "target.revalidate_resolution"),
            fixed_stack_spell_copy_node_capabilities(effects=(eff, eff), target_schema=schema, mechanic_ids=mechs),
        )
        self.assertEqual(
            (),
            fixed_stack_spell_copy_node_capabilities(effects=(eff, eff, eff), target_schema=schema, mechanic_ids=mechs),
        )
        self.assertEqual(
            (),
            fixed_stack_spell_copy_node_capabilities(
                effects=(eff, {"op": "copy_stack_item", "stack": "$target.1"}),
                target_schema=schema, mechanic_ids=mechs,
            ),
        )
        self.assertEqual(
            (),
            fixed_stack_spell_copy_node_capabilities(
                effects=(eff, eff), target_schema={**schema, "count": 2}, mechanic_ids=mechs,
            ),
        )


if __name__ == "__main__":
    unittest.main()
