"""Focused tests for fam_effect.csv Wave 1 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from compiler_contract_fixture import assert_compiled_programs_strict
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class FamilyEffectWave1CardTests(unittest.TestCase):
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

    def test_fameff_w1_wall_of_corpses_blocked_by_source_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Wall of Corpses", 2)
        destroy = programs[1]
        self.assertEqual(destroy.provenance.get("template_id"), "destroy-target-creature-blocked-by-source-v2")
        self.assertEqual(
            destroy.target_schema,
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "count": 1,
                "types_any": ["creature"],
                "combat_state": "blocked_by_source",
            },
        )
        self.assertEqual(
            direct_permanent_target_spec("target creature this creature is blocking").combat_state,
            "blocked_by_source",
        )
        self.assertEqual(
            direct_permanent_target_spec("target creature blocked by this creature").combat_state,
            "blocked_by_source",
        )
        self.assertEqual(
            direct_permanent_target_spec("target creature blocked by it").combat_state,
            "blocked_by_source",
        )
        self.assertEqual(
            direct_permanent_target_spec("target creature that's blocking this creature").combat_state,
            "blocking_source",
        )
        # Fail-closed: unknown combat-state wording returns None.
        self.assertIsNone(direct_permanent_target_spec("target creature blocking another creature"))
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("this creature is blocking", "blocking another creature"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
