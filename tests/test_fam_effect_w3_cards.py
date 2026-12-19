"""Focused tests for fam_effect.csv Wave 3 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class FamilyEffectWave3CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def _compile_and_bind_strict(self, name: str, expected_programs: int):
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", f"{name}: {[r.text for f in ir.faces for r in f.residuals]}")
        for face in ir.faces:
            self.assertEqual(face.residuals, ())
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), expected_programs)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], f"{name}: {bound}")
            self.assertEqual(bound["blockers"], [])
        return record, ir, programs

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
