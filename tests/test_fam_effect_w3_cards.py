"""Focused tests for fam_effect.csv Wave 3 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from compiler_contract_fixture import assert_compiled_programs_strict
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class FamilyEffectWave3CardTests(unittest.TestCase):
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

    def test_fameff_w3_sarkhan_dragonsoul_and_khan_despot_by_design(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Sarkhan, Dragonsoul", 3)
        damage_prog = programs[0]
        self.assertEqual(damage_prog.provenance.get("template_id"), "damage-fixed-simultaneous-set-v1")
        self.assertEqual(damage_prog.effects[0]["op"], "damage_fixed_set")
        # Compare exact canonical payload against the existing "they control" alias.
        they_control = replace(
            record,
            oracle_text=record.oracle_text.replace(
                "each creature your opponents control",
                "each creature they control",
            ),
        )
        they_programs = generated_programs(
            self.db, they_control, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(damage_prog.effects, they_programs[0].effects)

        # Bonus exact real-card sibling in candidate287.
        self._compile_and_bind_strict("Khan, Despot by Design", 2)

        # Fail-closed: unsupported wording remains rejected.
        mut = replace(
            record,
            oracle_text=record.oracle_text.replace(
                "each creature your opponents control",
                "each artifact your opponents control",
            ),
        )
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
