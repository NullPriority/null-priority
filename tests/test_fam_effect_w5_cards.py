"""Focused tests for fam_effect.csv Wave 5 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.temporary_self_copy_templates import temporary_creature_copy_set_template
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_self_copy import temporary_creature_copy_set_runtime_dependencies
from compiler_contract_fixture import assert_compiled_programs_strict
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class FamilyEffectWave5CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def _compile_and_bind_strict(self, name: str, expected_programs: int):
        record = self.db.lookup(name, fuzzy=False)
        return assert_compiled_programs_strict(
            self, record, name, expected_programs,
            lambda: compile_oracle_card, lambda: generated_programs,
            lambda: bind_semantic_program_runtime,
        )

    def test_fameff_w5_loki_lord_of_misrule_activated_copy_set(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Loki, Lord of Misrule", 1)
        prog = programs[0]
        self.assertEqual(
            prog.provenance.get("template_id"),
            "temporary-creature-copy-set-other_controlled_creatures_nonlegendary-v1",
        )
        self.assertEqual(prog.event, "activate")
        self.assertEqual(prog.active_zone, "battlefield")
        self.assertEqual(prog.effects[0]["scope"], "other_controlled_creatures_nonlegendary")
        # Compare exact canonical payload against the existing phrasing.
        existing = temporary_creature_copy_set_template(
            "Choose target creature you control. Each other creature you control becomes a copy of it "
            "until end of turn, except those creatures aren't legendary."
        )
        self.assertEqual(tuple(prog.effects), existing[1])
        self.assertEqual(prog.target_schema, existing[2])

        # Fail-closed: wrong active zone or missing activation catalog is rejected.
        with self.assertRaises(ValueError):
            temporary_creature_copy_set_runtime_dependencies(replace(prog, active_zone="graveyard"))
        with self.assertRaises(ValueError):
            temporary_creature_copy_set_runtime_dependencies(replace(prog, handlers=()))
        with self.assertRaises(ValueError):
            temporary_creature_copy_set_runtime_dependencies(replace(prog, target_schema=None))

        # Fail-closed: unknown exception wording fails compiler.
        self.assertIsNone(
            temporary_creature_copy_set_template(
                "Choose target creature you control. Each creature you control other than the chosen creature "
                "becomes a copy of that creature until end of turn, except it has flying."
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("isn't legendary", "has flying"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
