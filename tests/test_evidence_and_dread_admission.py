"""Residual checks only. These cases do not establish behavioral coverage."""

import unittest
from dataclasses import replace

from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_manifest import manifest_record


class EvidenceAndDreadAdmissionTests(unittest.TestCase):
    def assert_residual(self, card):
        ir = compile_oracle_card(card, capability_registry=load_default_capability_registry(),
                                 capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status, card.oracle_text)
        self.assertTrue(ir.material_residuals, card.oracle_text)

    def test_collect_evidence_cannot_borrow_forage_or_unconditional_draw_authority(self):
        for text in (
            "Collect evidence 6.",
            "You may collect evidence 6. If you do, draw a card.",
            "As an additional cost to cast this spell, you may collect evidence 6.\n"
            "Draw a card. If evidence was collected, draw a card.",
        ):
            with self.subTest(text=text):
                self.assert_residual(manifest_record(text))

    def test_manifest_dread_completion_is_distinct_from_a_face_down_entry(self):
        card = replace(manifest_record("Whenever you manifest dread, draw a card."), type_line="Enchantment")
        self.assert_residual(card)
