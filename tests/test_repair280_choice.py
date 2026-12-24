from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from quorune.compiler.entry_designation_templates import _colliding_designations
from quorune.rules.resolved_land_name import (
    DESIGNATION_FIELD, FIELD, current_linked_land_names, land_name_designation_fact,
)
from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin


class ChoiceTests(TestCase):
    def test_shared_slots(self):
        pair = ("faction", "mardu_jeskai_faction")
        self.assertEqual(set(pair), _colliding_designations(pair))
        self.assertEqual({"color"}, _colliding_designations(("color", "color")))
        self.assertFalse(_colliding_designations(("temur_sultai_faction", "jeskai_temur_faction")))

    def test_repair280_choice_ChoiceTests_names(self):
        source = NS(logical_object_id="a", annotations={})
        program = NS(oracle_id="id", provenance={"face_id": "front"})
        for name in ("Island", "Forest", "Island"):
            source.annotations[DESIGNATION_FIELD] = land_name_designation_fact(source, program, name)
        self.assertEqual(("Forest", "Island"), current_linked_land_names(source, program))
        with self.assertRaises(ValueError):
            land_name_designation_fact(source, program, " Forest")
        source.logical_object_id = "b"
        self.assertEqual((), current_linked_land_names(source, program))
        program.provenance = {}
        source.annotations[DESIGNATION_FIELD] = land_name_designation_fact(source, program, "Island")
        self.assertEqual((), current_linked_land_names(source, program))

    def test_alternates(self):
        host = NS(card_db=Mock())
        resolve = SemanticChoiceCoordinationMixin._semantic_choice_canonical_names
        for layout, trait, line in (
            ("flip", "legendary", "Legendary Creature"),
            ("adventure", "sorcery", "Sorcery"),
            ("omen", "instant", "Instant"),
            ("prepare", "sorcery", "Sorcery"),
        ):
            with self.subTest(layout=layout):
                host.card_db.lookup.return_value = NS(layout=layout, faces=(
                    dict(name="First", type_line="Creature"),
                    dict(name="Second", type_line=line),
                ))
                effect = dict(op="choose_card_name", required_types=[trait])
                self.assertEqual({"second": "Second"}, resolve(host, dict(card_name="Second"), effect=effect))
                self.assertEqual({}, resolve(host, dict(card_name="First", required_types=[]), effect=effect))
        host.card_db.lookup.return_value = NS(layout="normal", faces=(), name="Island", type_line="Basic Land")
        self.assertEqual({}, resolve(host, dict(card_name="Island"), effect={"op": "choose_card_name", FIELD: True}))
