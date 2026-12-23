"""Focused tests for Batch 13 Wave 4 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.resolution_condition_shapes import resolution_condition_node_capabilities
from compiler_contract_fixture import assert_compiled_programs_strict
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class Batch13Wave4CardTests(unittest.TestCase):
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

    def test_b13w4_ronas_vortex_kicked_bounce_to_library_bottom(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Rona's Vortex", 2)
        spell = programs[1]
        self.assertEqual(spell.provenance.get("template_id"), "fixed-kicked-self-replacement-v1")
        wrapper = spell.effects[0]
        self.assertEqual(wrapper["otherwise_effects"][0]["op"], "bounce")
        self.assertEqual(wrapper["effects"][0]["op"], "move")
        self.assertEqual(wrapper["effects"][0]["destination"], "library")
        self.assertEqual(wrapper["effects"][0]["position"], "bottom")
        self.assertEqual(wrapper["otherwise_effects"][0]["card"], "$target.0")
        self.assertEqual(wrapper["effects"][0]["card"], "$target.0")
        self.assertTrue(
            resolution_condition_node_capabilities(
                effects=spell.effects,
                target_schema=spell.target_schema,
                mechanic_ids=spell.coverage,
                cost_schema=spell.cost_schema,
            )
        )

        # Fail-closed: unsupported destination/position or mismatched target binding rejected.
        bad_move = {**wrapper, "effects": [{**wrapper["effects"][0], "position": "shuffle"}]}
        self.assertEqual(
            resolution_condition_node_capabilities(
                effects=(bad_move,),
                target_schema=spell.target_schema,
                mechanic_ids=spell.coverage,
                cost_schema=spell.cost_schema,
            ),
            (),
        )
        # Negative compiler mutation.
        mut = replace(
            record,
            oracle_text=record.oracle_text.replace(
                "put that permanent on the bottom of its owner's library instead",
                "exile that permanent instead",
            ),
        )
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
