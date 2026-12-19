from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.compiled_morph import current_face_down_spell_is_trusted
from quorune.manifest import physical_manifest_turn_up_spec
from quorune.morph import (
    FixedManaFaceDownMethodSpec, MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION,
    MorphError, face_down_characteristics, morph_face_down_annotation,
)


class MorphBoundaryTests(TestCase):
    def test_repair285_morph_MorphBoundaryTests_fixed(self):
        for method in ("morph", "disguise"):
            build = FixedManaFaceDownMethodSpec.from_cost
            self.assertEqual(method, build("{2}{R/W}", method=method).method)
            for cost in ("X{R}", "{X}{R}", "{R}X", "", "{2}, discard"):
                with self.assertRaises(MorphError):
                    build(cost, method=method)

    def test_repair285_morph_MorphBoundaryTests_spell(self):
        for method in ("morph", "disguise"):
            spec = FixedManaFaceDownMethodSpec.from_cost("{2}", method=method)
            card = NS(object_id="a", zone="stack", face_down=True, active_face=None,
                      annotations={MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(method),
                                   MORPH_METHOD_ANNOTATION: morph_face_down_annotation(spec)})
            host = NS(state=NS(cards={"a": card}))
            item = NS(kind="spell", card_object_id="a", default_destination="battlefield",
                      semantic_key=f"builtin:{method}-face-down", chosen_face=None)
            with patch("quorune.compiled_morph.compiled_fixed_mana_face_down_method_spec",
                       return_value=spec) as lookup:
                self.assertTrue(current_face_down_spell_is_trusted(host, item, card))
                item.chosen_face = "Secret"
                self.assertFalse(current_face_down_spell_is_trusted(host, item, card))
                item.chosen_face = None
                card.active_face = "Secret"
                self.assertFalse(current_face_down_spell_is_trusted(host, item, card))
                lookup.assert_called_once()

    def test_repair285_morph_MorphBoundaryTests_front(self):
        for layout in ("transform", "modal_dfc"):
            record = NS(oracle_id="o", layout=layout, faces=(
                {"name": "Front", "type_line": "Creature", "mana_cost": "{G}"},
                {"name": "Back", "type_line": "Land", "mana_cost": ""}))
            host = NS(card_db=NS(by_oracle_id=lambda key: record),
                      _type_parts=lambda line: (line.lower().split(), ()))
            card = NS(is_token=False, object_kind="card", oracle_id="o")
            with patch("quorune.manifest._manifest_source_is_complete", return_value=True):
                self.assertEqual("{G}", physical_manifest_turn_up_spec(host, card).printed_cost)
                for name in ("FRONT", "Front "):
                    record.faces[1]["name"] = name
                    self.assertIsNone(physical_manifest_turn_up_spec(host, card))
