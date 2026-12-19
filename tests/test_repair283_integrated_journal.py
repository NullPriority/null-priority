import unittest
from dataclasses import replace

import test_repair283_transforms as fixtures
from quorune.card_program_faces import printed_face_id, prospective_face_view, selected_face_id
from quorune.entry_copy import COPIABLE_FACE_FIELD
from quorune.rules.casting.face_queries import current_printed_cast_mana_cost, prospective_cast_card
from quorune.rules.composition_faces import _component_characteristic_view
from quorune.rules.graveyard_entry_copy import _copy_values


class JournalTests(unittest.TestCase):
    session = fixtures.FaceTests.session
    add = fixtures.FaceTests.add
    setUpClass = classmethod(fixtures.FaceTests.setUpClass.__func__)

    def test_repair283_integrated_journal_JournalTests_copy(self):
        engine = self.session(28381).engine
        for seat, name in zip("BC", fixtures.FaceTests.layouts):
            card = self.add(engine, name, seat=seat, zone="graveyard", ref="copy_" + seat)
            record = engine.card_record(card)
            front, back = (f["name"] for f in record.faces)
            card.active_face = back
            card.annotations["prospective_cast_face"] = 1
            for zone in ("graveyard", "exile", "library", "command", "outside_game"):
                view = replace(card, zone=zone)
                self.assertEqual(printed_face_id(record, view), front)
                self.assertEqual(selected_face_id(record, view), front)
                self.assertEqual(selected_face_id(record, view, prospective_name=back), back)
            values = _copy_values(engine, card)
            self.assertEqual((values["name"], values[COPIABLE_FACE_FIELD]), (front, front))
            self.assertEqual(selected_face_id(record, replace(card, zone="stack")), back)
            self.assertEqual(card.active_face, back)

    def test_repair283_integrated_journal_JournalTests_retained(self):
        engine = self.session(28382).engine
        card = self.add(engine, fixtures.FaceTests.layouts[0], seat="B", zone="hand", ref="retained")
        record = engine.card_record(card)
        card = replace(card, zone="stack", active_face=record.faces[1]["name"])
        view = _component_characteristic_view(card, is_token=False)
        self.assertEqual((view.zone, selected_face_id(record, view)), ("battlefield", card.active_face))
        self.assertEqual(card.zone, "stack")

    def test_ordinary(self):
        engine = self.session(28383).engine
        card = self.add(engine, fixtures.FaceTests.layouts[1], seat="C", zone="hand", ref="ordinary")
        record = engine.card_record(card)
        front, back = record.faces
        card.active_face = back["name"]
        self.assertEqual(current_printed_cast_mana_cost(engine, card, record), front.get("mana_cost") or "")
        self.assertEqual(prospective_cast_card(engine, card).active_face, front["name"])
        for view in (prospective_cast_card(engine, card, back["name"]),
                     prospective_face_view(record, card, back["name"])):
            self.assertEqual(selected_face_id(record, view), back["name"])
            self.assertEqual(current_printed_cast_mana_cost(engine, view, record), back.get("mana_cost") or "")
        self.assertNotIn("prospective_cast_face", card.annotations)
