"""Focused tests for Batch 8 Wave 6 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.creature_subtype_set_templates import creature_subtype_set_template
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.creature_subtype_set_results import (
    CREATURE_SUBTYPE_SET_RESULT_CAPABILITY,
    CreatureSubtypeSetResult,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave6CardTests(unittest.TestCase):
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

    def test_b8w6_ego_erasure_target_player_subtype_removal_and_modifier(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Ego Erasure", 2)
        spell = programs[1]
        self.assertEqual(spell.provenance.get("template_id"), "temporary-creature-subtype-set-result-v1")
        self.assertEqual(
            spell.effects[0]["subtype_set_result"],
            {
                "scope": "target_players_creatures",
                "subtype_set": "none",
                "modifier": [-2, 0],
                "base": None,
                "flying": False,
            },
        )
        self.assertEqual(spell.effects[0]["subjects"], "$target.0")
        self.assertEqual(
            spell.target_schema,
            {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"},
        )
        self.assertIn(CREATURE_SUBTYPE_SET_RESULT_CAPABILITY, spell.capability_dependencies)

        # Fail-closed: subtype removal remains disallowed for up_to_two_creatures and zero modifier.
        with self.assertRaises(ValueError):
            CreatureSubtypeSetResult("up_to_two_creatures", "none", modifier=(-2, 0))
        with self.assertRaises(ValueError):
            CreatureSubtypeSetResult("target_players_creatures", "none", modifier=(0, 0))
        self.assertIsNone(
            creature_subtype_set_template(
                "Up to two target creatures each get -2/-0 and lose all creature types until end of turn."
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("lose all creature types", "lose all abilities"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
