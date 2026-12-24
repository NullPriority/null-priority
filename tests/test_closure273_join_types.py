from dataclasses import replace
from unittest import TestCase

from test_nonmodal_face_mana_value import face_card, face_record
from quorune.carddb_characteristics import (
    base_card_characteristics as base, copiable_card_characteristics as capture,
    cast_spell_rules_names, same_rules_name, different_rules_names,
)
from quorune.continuous_effects import CharacteristicState, ContinuousOperation, _apply_operation
from quorune.entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD
from quorune.omen import copiable_omen


class JoinTypes(TestCase):
    def test_closure273_join_types_JoinTypes_plane(self):
        state = CharacteristicState("Plane", card_types={"plane"}, subtypes={"earth"})
        with self.assertRaises(ValueError):
            _apply_operation(state, ContinuousOperation("set_types", ["dominaria", "eldraine"], field="subtypes"), {})
        self.assertEqual({"earth"}, state.subtypes)
        _apply_operation(state, ContinuousOperation("set_types", ["dominaria"], field="subtypes"), {})
        self.assertEqual({"dominaria"}, state.subtypes)

    def test_emblem(self):
        from quorune.ring_model import RingEmblemState, RingStateError
        from quorune.ring_state import RING_STATE_ANNOTATION, _owned_emblem_identity

        card = face_card(object_kind="emblem", zone="command", owner="A", printed_name="The Ring",
                         annotations={"object_characteristics": {"colors": ["G"], "mana_cost": "{G}"}})
        data = base(card, face_record())
        self.assertEqual(("", "", "", [], 0), tuple(data[k] for k in ("name", "type_line", "mana_cost", "colors", "mana_value")))
        ring = RingEmblemState("A", _owned_emblem_identity(card, "A"), 1)
        card.annotations[RING_STATE_ANNOTATION] = ring.to_dict()
        self.assertEqual("The Ring", base(card, None)["name"])
        with self.assertRaises(RingStateError):
            base(replace(card, object_id="other"), None)

    def test_names(self):
        record = face_record(layout="split", raw={"printed_name": "Autre"})
        names = cast_spell_rules_names(record.name, record)
        self.assertEqual(("Front", "Back"), names)
        self.assertTrue(same_rules_name(names, ("Back",), ("Back", "Third")))
        self.assertFalse(same_rules_name(names, ("Front",), ("Back",)))
        self.assertFalse(same_rules_name(names, (record.name,)))
        self.assertTrue(different_rules_names(names, ("Third",)))
        self.assertFalse(different_rules_names(names, ("Third",), ("Back",)))
        self.assertFalse(different_rules_names(names, ()))

    def test_closure273_join_types_JoinTypes_split(self):
        left, right = face_record().faces
        record = face_record(layout="split", keywords=("Flying",), produced_mana=("G",),
                             type_line="Instant // Sorcery", oracle_text="One // Two",
                             faces=(dict(left, keywords=["Flying"], produced_mana=["G"],
                                         type_line="Instant", oracle_text="One"),
                                    dict(right, type_line="Sorcery", oracle_text="Two")))
        for zone in ("hand", "stack"):
            card = face_card(zone=zone, active_face=None if zone == "stack" else "Back")
            data = base(card, record)
            self.assertEqual(("Instant // Sorcery", "One // Two", ["Flying"], ["G"]),
                             tuple(data[k] for k in ("type_line", "oracle_text", "keywords", "produced_mana")))
            values = capture(card, record, data)
            self.assertNotIn(COPIABLE_FACE_FIELD, values)
            self.assertEqual(record.oracle_id, values[COPIABLE_ORACLE_FIELD])
        for name, keywords, mana in (("Front", ["Flying"], ["G"]), ("Back", [], [])):
            spell = face_card(zone="stack", active_face=name)
            data = base(spell, record)
            self.assertEqual((keywords, mana), (data["keywords"], data["produced_mana"]))
            self.assertEqual(name, capture(spell, record, data)[COPIABLE_FACE_FIELD])

    def test_closure273_join_types_JoinTypes_front(self):
        record = face_record(keywords=("Flying",), produced_mana=("R",))
        for zone in ("library", "hand", "outside_game", "exile", "command", "graveyard"):
            data = base(face_card(zone=zone), record, public_zone_front_faces=True)
            self.assertEqual(("Front", [], []), (data["name"], data["keywords"], data["produced_mana"]))

    def test_recopy(self):
        left, right = face_record().faces
        for subtype in ("Adventure", "Omen"):
            record = face_record(layout="adventure", faces=(left, dict(right, type_line="Instant — " + subtype)))
            card = face_card(active_face="Front")
            original = capture(card, record, base(card, record))
            self.assertEqual(record.oracle_id, original[COPIABLE_ORACLE_FIELD])
            self.assertEqual("Front", original[COPIABLE_FACE_FIELD])
            copied = replace(card, annotations={"copy_overrides": original})
            if subtype == "Omen":
                self.assertEqual("Back", copiable_omen(copied, lambda _: record).text_box_inset["name"])
            overwritten = replace(card, annotations={"copy_overrides": {"name": "Bears"}})
            values = capture(overwritten, record, base(overwritten, record))
            self.assertNotIn(COPIABLE_ORACLE_FIELD, values)
            self.assertNotIn(COPIABLE_FACE_FIELD, values)
            restored = replace(card, annotations={"copy_overrides": values})
            self.assertIsNone(copiable_omen(restored, lambda _: self.fail("physical printing leaked")))
