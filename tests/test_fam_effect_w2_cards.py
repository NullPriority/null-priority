"""Focused tests for fam_effect.csv Wave 2 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_resolution_characteristics import (
    fixed_resolution_characteristics_effect_template,
)
from quorune.compiler.fixed_source_effect_sequences import (
    fixed_source_effect_sequence_template,
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class FamilyEffectWave2CardTests(unittest.TestCase):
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

    def test_fameff_w2_faceless_haven_keyword_and_all_creature_types(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Faceless Haven", 2)
        anim = programs[1]
        self.assertEqual(anim.provenance.get("template_id"), "fixed-resolution-characteristics-v2")
        chars = anim.effects[0]["characteristics"]
        self.assertEqual(chars["base_power"], 4)
        self.assertEqual(chars["base_toughness"], 3)
        self.assertEqual(chars["keywords"], ["Vigilance"])
        self.assertTrue(chars["retain_types"])
        self.assertTrue(chars["retain_creature_subtypes"])
        self.assertIn("Goblin", chars["creature_subtypes"])
        self.assertIn("Angel", chars["creature_subtypes"])
        # Fail-closed: unknown keyword before "and all creature types" is rejected.
        self.assertIsNone(
            fixed_resolution_characteristics_effect_template(
                "This land becomes a 4/3 creature with storm and all creature types until end of turn. It's still a land.",
                source_name="Faceless Haven",
                source_is_permanent=True,
                source_card_types=("land",),
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("vigilance and all creature types", "flying and snow"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_fameff_w2_hercules_source_counter_three_keywords(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Hercules, Prince of Power", 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), "fixed-source-counter-characteristics-sequence-v1")
        self.assertEqual(
            prog.effects,
            [
                {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 1, "source": "$source"},
                {"op": "grant_keyword_until_end_of_turn", "card": "$source.zone_object", "keyword": "Vigilance"},
                {"op": "grant_keyword_until_end_of_turn", "card": "$source.zone_object", "keyword": "Indestructible"},
                {"op": "grant_keyword_until_end_of_turn", "card": "$source.zone_object", "keyword": "Haste"},
            ],
        )
        # Fail-closed: four keywords exceed the extended 3-keyword bound, and X P/T is not widened.
        self.assertIsNone(
            fixed_source_effect_sequence_template(
                "Put a +1/+1 counter on Hercules. He gains vigilance, indestructible, haste, and flying until end of turn.",
                card_name="Hercules, Prince of Power",
                source_is_permanent=True,
            )
        )
        self.assertIsNone(
            fixed_source_effect_sequence_template(
                "Put a +1/+1 counter on Hercules. He gets +X/+X until end of turn.",
                card_name="Hercules, Prince of Power",
                source_is_permanent=True,
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("haste until end of turn", "storm until end of turn"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_fameff_w2_villainous_hideout_bonus_exact_and_strict(self) -> None:
        self._compile_and_bind_strict("Villainous Hideout", 3)


if __name__ == "__main__":
    unittest.main()
