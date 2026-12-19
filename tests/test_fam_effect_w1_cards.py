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

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class FamilyEffectWave1CardTests(unittest.TestCase):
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
