"""Copy and face projection across conflicting prior selections."""
from dataclasses import replace
from unittest import TestCase

from test_nonmodal_face_mana_value import face_card, face_record
from quorune.carddb_characteristics import (
    base_card_characteristics, copiable_card_characteristics, different_rules_names,
    public_object_rules_names, same_rules_name,
)
from quorune.prototype_model import PrototypeSpec, PROTOTYPE_ANNOTATION
from quorune.rules.prototype import (
    CopiablePrototype, PROTOTYPE_COPY_FIELD, is_prototyped, prototype_characteristic_values,
)


class ProjectionTests(TestCase):
    def test_unlocked_names_use_the_single_name_alias_table(self):
        from quorune.dynamic_characteristics import _name_quantity_values
        from quorune.shared_type_doors import SharedTypeDoors

        alias = "Rick, Steadfast Leader"
        title = "Greymond, Avacyn's Stalwart"
        parts = (alias, "Other")
        card = face_card(shared_type_doors=SharedTypeDoors(parts, parts))
        effective = {"name": " // ".join(parts)}
        projected = _name_quantity_values(None, card, effective, None, "battlefield")
        names = projected["current_rules_names"]
        self.assertEqual((title, "Other"), names)
        self.assertTrue(same_rules_name(names, (alias,), (title,)))
        self.assertFalse(different_rules_names(names, ("Other",)))
        self.assertTrue(different_rules_names(names, ("Third",)))
        self.assertEqual((), public_object_rules_names(replace(card, phased_out=True), effective))
        self.assertEqual((), public_object_rules_names(card, {"name": " "}))
        self.assertEqual(parts, card.shared_type_doors.unlocked)
        self.assertEqual({"name": " // ".join(parts)}, effective)

    def test_recopy_uses_selected_definition_before_copy_exceptions(self):
        original = PrototypeSpec("{4}{U}", 5, 6)
        incoming = PrototypeSpec("{2}{R}", 3, 2)
        for zone in ("stack", "battlefield"):
            for selected in (True, False):
                with self.subTest(zone=zone, selected=selected):
                    payload = CopiablePrototype(incoming, selected).to_dict()
                    overrides = {PROTOTYPE_COPY_FIELD: payload, "power": "1"}
                    copier = face_card(zone=zone, annotations={
                        PROTOTYPE_ANNOTATION: original.to_dict(), "copy_overrides": overrides,
                    })
                    values = prototype_characteristic_values(copier)
                    self.assertEqual(selected, is_prototyped(copier))
                    self.assertEqual(
                        {"power": "3", "toughness": "2", "mana_cost": "{2}{R}",
                         "mana_value": 3, "colors": ["R"]} if selected else {}, values,
                    )
                    result = copiable_card_characteristics(copier, None, values, host=object())
                    self.assertEqual("1", result["power"])
                    token = face_card(zone=zone, annotations={"copy_overrides": result})
                    payload["definition"]["power"] = 99
                    self.assertEqual(selected, is_prototyped(token))
                    self.assertEqual(values, prototype_characteristic_values(token))
                    self.assertEqual(3, result[PROTOTYPE_COPY_FIELD]["definition"]["power"])
                    for hidden in (replace(token, face_down=True), replace(token, zone="hand")):
                        self.assertFalse(is_prototyped(hidden))
                        self.assertEqual({}, prototype_characteristic_values(hidden))

    def test_stat_only_copy_cannot_inherit_selection(self):
        spec = PrototypeSpec("{2}{R}", 3, 2)
        overrides = spec.characteristic_values()
        card = face_card(annotations={PROTOTYPE_ANNOTATION: spec.to_dict(), "copy_overrides": overrides})
        self.assertFalse(is_prototyped(card))
        self.assertEqual({}, prototype_characteristic_values(card))
        overrides[PROTOTYPE_COPY_FIELD] = None
        with self.assertRaises(ValueError):
            is_prototyped(card)

    def test_split_stale_face_does_not_narrow_any_characteristic(self):
        left, right = face_record().faces
        record = face_record(
            layout="split", mana_cost="{1}{R} // {R}", mana_value=3, colors=("R",),
            type_line="Instant // Sorcery", oracle_text="Draw a card. // Gain 1 life.",
            power=None, toughness=None, faces=(
                dict(left, type_line="Instant", oracle_text="Draw a card.", mana_cost="{1}{R}"),
                dict(right, type_line="Sorcery", oracle_text="Gain 1 life.", mana_cost="{R}", colors=["R"]),
            ),
        )
        for zone in ("hand", "library", "exile", "command", "graveyard"):
            stale = face_card(zone=zone)
            values = base_card_characteristics(stale, record)
            self.assertEqual(base_card_characteristics(replace(stale, active_face=None), record), values)
            self.assertEqual("{1}{R} // {R}", values["mana_cost"])
            self.assertEqual(3, values["mana_value"])
            self.assertEqual("Instant // Sorcery", values["type_line"])
            self.assertEqual("Draw a card. // Gain 1 life.", values["oracle_text"])
            names = public_object_rules_names(stale, values, record)
            if zone == "graveyard":
                self.assertTrue(same_rules_name(names, ("Back",)))
                self.assertFalse(same_rules_name(names, ("Front // Back",)))
                self.assertFalse(different_rules_names(names, ("Front",)))
            else:
                self.assertEqual((), names)
        for view in (face_card(zone="stack"), face_card(zone="hand", annotations={"prospective_cast_face": True})):
            values = base_card_characteristics(view, record)
            self.assertEqual(("Back", "{R}", 1, "Sorcery", "Gain 1 life."),
                             tuple(values[k] for k in ("name", "mana_cost", "mana_value", "type_line", "oracle_text")))

    def test_private_stale_face_and_prospective_choice_are_distinct(self):
        for layout in ("modal_dfc", "transform"):
            record = face_record(layout=layout)
            for zone in ("hand", "library", "outside_game"):
                card = face_card(zone=zone)
                values = base_card_characteristics(card, record)
                self.assertEqual(("Front", "2", "{4}{G}"),
                                 tuple(values[k] for k in ("name", "power", "mana_cost")))
                self.assertEqual((), public_object_rules_names(card, values, record))
                proposal = replace(card, annotations={"prospective_cast_face": True})
                self.assertEqual("Back", base_card_characteristics(proposal, record)["name"])
                self.assertEqual("Back", base_card_characteristics(card, record, cast_face_version=None)["name"])
                self.assertEqual("Back", card.active_face)
