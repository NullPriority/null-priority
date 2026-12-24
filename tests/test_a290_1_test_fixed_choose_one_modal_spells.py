from __future__ import annotations

import test_fixed_choose_one_modal_spells as fixture
import unittest
from test_fixed_choose_one_modal_spells import REAL_MODAL_CARDS
from quorune.compiler.modal_templates import FIXED_CHOOSE_ONE_MODAL_CAPABILITY


class FixedChooseOneModalCompilerTests(unittest.TestCase):
    _fixture = fixture.FixedChooseOneModalCompilerTests
    setUpClass = classmethod(_fixture.setUpClass.__func__)
    compile = _fixture.compile

    def test_opponent_mode_selection_never_becomes_an_ordinary_caster_choice(self):
        # CR 601.7 requires casting-time authority. A compiler which simply
        # discards the subject of the instruction would silently delegate to
        # the wrong seat. These are quarantine controls, not a continuation.
        ordinary = REAL_MODAL_CARDS["Abrade"]
        baseline = self.compile("Abrade", ordinary)
        self.assertEqual("exact", baseline.status)
        node, = baseline.faces[0].nodes
        self.assertIn(FIXED_CHOOSE_ONE_MODAL_CAPABILITY, node.capability_dependencies)
        for instruction in (
            "An opponent chooses one",
            "An opponent of your choice chooses one",
            "You and an opponent each choose one",
        ):
            with self.subTest(instruction=instruction):
                text = ordinary.replace("Choose one", instruction, 1)
                delegated = self.compile("Abrade", text)
                self.assertNotEqual("exact", delegated.status)
                self.assertTrue(delegated.material_residuals)
                self.assertFalse(any(
                    FIXED_CHOOSE_ONE_MODAL_CAPABILITY in candidate.capability_dependencies
                    for candidate in delegated.faces[0].nodes
                ))
                self.assertEqual("exact", self.compile("Abrade", ordinary).status)
