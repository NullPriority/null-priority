"""Focused tests for fam_effect.csv Wave 4 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_library_selection_templates import (
    _selector_alternatives,
    fixed_library_selection_effect_template,
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class FamilyEffectWave4CardTests(unittest.TestCase):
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

    def test_fameff_w4_tazri_beacon_of_unity_oxford_and_or_selector(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Tazri, Beacon of Unity", 2)
        sel = programs[1].effects[0]
        self.assertEqual(sel["op"], "fixed_library_selection")
        self.assertEqual(sel["look_count"], 6)
        self.assertEqual(sel["maximum"], 2)
        self.assertEqual(sel["remainder_destination"], "library_bottom")
        self.assertEqual(sel["remainder_order"], "random")
        subtypes = [group["subtypes_any"][0] for group in sel["predicate_groups"][0]]
        self.assertEqual(subtypes, ["cleric", "rogue", "warrior", "wizard", "ally"])

        # Fail-closed: unknown subtype after Oxford ", and/or " is rejected.
        self.assertIsNone(
            _selector_alternatives("Cleric, Rogue, and/or Nonexistent", allow_and=True)
        )
        self.assertIsNone(
            fixed_library_selection_effect_template(
                "Look at the top six cards of your library. You may reveal up to two "
                "Cleric, Rogue, and/or Nonexistent cards from among them and put them into your hand. "
                "Put the rest on the bottom of your library in a random order."
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("Ally", "Nonexistent"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
