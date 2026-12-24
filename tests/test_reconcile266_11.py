import unittest

from quorune.compiler.generated_program_identity import generated_ability_id
from quorune.compiler.multi_keyword_nodes import multi_keyword_nodes


class EnlistIdentityTests(unittest.TestCase):
    def test_occurrence_shape_and_role(self):
        for kind, role, ending in (
            ("keyword_ability", "static", ""),
            ("triggered_ability", "trigger", ":enlist-trigger"),
        ):
            def identity(tail):
                return generated_ability_id(
                    kind=kind, face_id="back", line=7, static_declaration=role == "static",
                    node_id="back:n7:enlist-instance:" + tail,
                )

            expected = f"{role}:back:n7:enlist-instance:12"
            self.assertEqual(expected, identity("12" + ending))
            for bad in ("", "0", "01", "+1", "-1", " 2", "\u0662", "1:enlist-instance:2"):
                with self.subTest(role=role, bad=bad):
                    self.assertIsNone(identity(bad + ending))
            self.assertIsNone(identity("12" if ending else "12:enlist-trigger"))
            self.assertEqual(expected, identity("12" + ending))

    def test_clause_count_must_match_mechanics_before_emission(self):
        for material in ("Enlist", "Enlist, enlist, enlist", "Enlist, enlist.."):
            with self.subTest(material=material):
                self.assertIsNone(multi_keyword_nodes(
                    record=None, node_id="back:n7", line=material, span=None,
                    capability_registry=None, capability_profile=None, residuals=[], trusted_mechanics=(),
                    mechanics=("enlist", "enlist"), material_line=material,
                ))
