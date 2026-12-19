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

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class FamilyEffectWave5CardTests(unittest.TestCase):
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
