from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.compiled_morph import current_face_down_spell_is_trusted
from quorune.face_down_characteristics_model import reveals_face_down_departure
from quorune.face_down_copy import current_face_down_copy_values, revealed_face_down_characteristics
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.morph import (
    EFFECT_FACE_DOWN_ANNOTATION, MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION,
    FixedManaFaceDownMethodSpec, MorphError, face_down_characteristics, morph_face_down_annotation,
)
from quorune.rules.composition_faces import validate_component_status


class FaceBoundaryTests(TestCase):
    def setUp(self):
        self.card = CardInstance("a", "r", "o", "Secret", "A", "B", "battlefield",
            face_down=True, annotations={
                MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics("morph"),
                EFFECT_FACE_DOWN_ANNOTATION: {"schema_version": 1},
                "copy_overrides": {"name": "Donor"},
            })
        self.state = NS(cards={"a": self.card}, face_down_characteristics_version=1,
                        face_down_departure_reveal_version=1)
        self.host = NS(state=self.state)

    def test_private_copy(self):
        values = current_face_down_copy_values(self.host, self.card)
        self.assertEqual(("", "Creature", "2", "2", []), tuple(values[key] for key in
                         ("name", "type_line", "power", "toughness", "keywords")))
        values["colors"].append("W")
        self.assertEqual([], current_face_down_copy_values(self.host, self.card)["colors"])
        self.card.annotations[MORPH_FACE_DOWN_ANNOTATION]["name"] = "Secret"
        with self.assertRaises(GameRuleError):
            current_face_down_copy_values(self.host, self.card)

    def test_component_departure(self):
        part = NS(card_state={"face_down": True}, detached_card=lambda: self.card)
        storage = NS(parts=(part,), validate_carrier=lambda root: None)
        validate_component_status(self.card, storage)
        self.assertTrue(reveals_face_down_departure(self.state, self.card, "hand"))
        self.card.annotations[EFFECT_FACE_DOWN_ANNOTATION]["schema_version"] = True
        with self.assertRaises(MorphError):
            validate_component_status(self.card, storage)
        with self.assertRaises(MorphError):
            reveals_face_down_departure(self.state, self.card, "library")
        self.card.zone = "stack"
        self.assertFalse(reveals_face_down_departure(self.state, self.card, "battlefield"))
        with self.assertRaises(MorphError):
            reveals_face_down_departure(self.state, self.card, "graveyard")
        self.assertTrue(self.card.face_down)

    def test_stack_source(self):
        spec = FixedManaFaceDownMethodSpec.from_cost("{2}")
        self.card.zone = "stack"
        self.card.annotations = {MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(spec.method),
                                 MORPH_METHOD_ANNOTATION: morph_face_down_annotation(spec)}
        item = NS(kind="spell", card_object_id="a", default_destination="battlefield",
                  semantic_key="builtin:morph-face-down")
        with patch("quorune.compiled_morph.compiled_fixed_mana_face_down_method_spec", return_value=spec):
            self.assertTrue(current_face_down_spell_is_trusted(self.host, item, self.card))
            self.state.cards.clear()
            self.assertFalse(current_face_down_spell_is_trusted(self.host, item, self.card))

    def test_reveal_record(self):
        record = NS(oracle_id="other", layout="normal", type_line="Land", faces=())
        self.host.card_db = NS(by_oracle_id=lambda key: record)
        with self.assertRaises(GameRuleError):
            revealed_face_down_characteristics(self.host, self.card)
        record.oracle_id = "o"
        with patch("quorune.carddb_characteristics.base_card_characteristics",
                   return_value={"type_line": "Land"}):
            self.assertEqual("Land", revealed_face_down_characteristics(self.host, self.card)["type_line"])
        self.assertTrue(self.card.face_down)
