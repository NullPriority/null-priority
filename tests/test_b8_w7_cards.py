"""Focused tests for Batch 8 Wave 7 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.conditional_recipient_model import (
    ATTACHED_CREATURE_CONDITION_SUBJECT,
    attached_creature_another_creature_condition,
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.conditional_continuous import FixedPublicStateCharacteristicsHandler
from quorune.semantic_runtime.context import SemanticNodeError

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave7CardTests(unittest.TestCase):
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

    def test_b8w7_favorable_destiny_attached_controller_shroud(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Favorable Destiny", 3)
        shroud = programs[2]
        self.assertEqual(shroud.provenance.get("template_id"), "continuous-fixed-public-state-characteristics-v1")
        descriptor = shroud.handlers[0]
        self.assertEqual(descriptor["condition_subject"], ATTACHED_CREATURE_CONDITION_SUBJECT)
        self.assertEqual(descriptor["source_condition"], attached_creature_another_creature_condition().to_dict())
        self.assertEqual(descriptor["modifier"]["add_abilities"], ["Shroud"])
        self.assertIn("continuous.characteristics.fixed_public_state", shroud.capability_dependencies)

        # Fail-closed: mismatched condition/ability pairs must be rejected.
        validator = FixedPublicStateCharacteristicsHandler()
        for bad in (
            {"modifier": {**descriptor["modifier"], "add_abilities": ["Intimidate"]}},
            {"modifier": {**descriptor["modifier"], "add_abilities": ["Flying"]}},
            {"source_condition": {**descriptor["source_condition"], "amount": 2}},
            {"condition_subject": "source"},
        ):
            with self.subTest(bad=bad), self.assertRaises(SemanticNodeError):
                validator.validate({**descriptor, **bad})

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("has shroud", "has hexproof"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
