import unittest
from dataclasses import replace

import test_closure273_join_transform as fixtures
from types import SimpleNamespace

from quorune.card_program_faces import program_matches_face, prospective_face_view
from quorune.carddb_characteristics import copiable_card_characteristics
from quorune.entry_copy import COPIABLE_FACE_FIELD
from quorune.carddb import CardRecord
from quorune.carddb_characteristics import base_card_characteristics
from quorune.composition_characteristics import composition_copiable_values
from quorune.composition_storage import PermanentCompositionStorage
from quorune.permanent_transform import commit_source_flip


class IntegratedFlipTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.FlipTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.fixture = fixture
        self.card = fixture.root.permanent_composition.parts[1].detached_card()
        normal, alternate = fixture.host.card_db.by_oracle_id(self.card.oracle_id).faces
        self.record = CardRecord(
            oracle_id=self.card.oracle_id, name="Student // Teacher", mana_cost="{U}",
            mana_value=1, type_line="Creature", oracle_text="", power="1", toughness="1",
            loyalty=None, defense=None, colors=("U",), color_identity=("U",),
            keywords=("Flying", "Haste"), produced_mana=("U",), layout="flip",
            released_at="", legalities={}, raw={},
            faces=({**normal, "mana_cost": "{U}", "oracle_text": "Flying",
                    "produced_mana": ["U"]}, {**alternate, "oracle_text": "Haste"}))
        fixture.host._copyable_characteristics = self.read

    def read(self, card):
        return base_card_characteristics(card, self.record)

    def test_buried(self):
        f = self.fixture
        self.assertEqual(["Flying"], self.read(self.card)["keywords"])
        self.assertEqual(f.root.ref, commit_source_flip(f.host, f.intent))
        restored = PermanentCompositionStorage.from_dict(f.root.permanent_composition.to_dict())
        self.assertEqual(["Haste"], composition_copiable_values(restored)["keywords"])
        values = restored.parts[1].copiable_values
        self.assertEqual([], list(values["produced_mana"]))
        self.assertEqual("{U}", values["mana_cost"])
        self.assertIsNone(commit_source_flip(f.host, f.intent))

    def test_repair283_integrated_flip_IntegratedFlipTests_departed(self):
        card = replace(self.card, zone="battlefield", active_face="Teacher",
                       annotations={"flipped": True})
        self.assertEqual(["Haste"], self.read(card)["keywords"])
        for zone in ("graveyard", "exile", "hand"):
            values = self.read(replace(card, zone=zone))
            self.assertEqual(("Student", ["Flying"], ["U"]),
                             (values["name"], values["keywords"], values["produced_mana"]))

    def capture(self, card):
        return copiable_card_characteristics(card, self.record, self.read(card))

    def assert_binding(self, card, expected):
        values = self.capture(card)
        self.assertEqual((expected, expected), (values["name"], values[COPIABLE_FACE_FIELD]))
        for name in ("Student", "Teacher"):
            program = SimpleNamespace(provenance={"face_id": name})
            self.assertEqual(name == expected, program_matches_face(self.record, program, card))

    def test_departed_program_and_copy(self):
        for zone in ("graveyard", "exile", "hand", "library", "command", "stack"):
            with self.subTest(zone=zone):
                card = replace(self.card, zone=zone, active_face="Teacher", annotations={"flipped": True})
                self.assert_binding(card, "Student")
        self.assert_binding(prospective_face_view(self.record, card, "Teacher"), "Teacher")
        self.assert_binding(card, "Student")

    def test_retained_program_and_copy(self):
        card = replace(self.card, zone="battlefield", active_face="Teacher", annotations={})
        self.assert_binding(card, "Teacher")
        self.assert_binding(replace(card, annotations={"flipped": False}), "Student")
        self.assert_binding(replace(card, active_face="Student", annotations={"flipped": True}), "Teacher")

    def test_merged_copy_binding(self):
        f = self.fixture
        f.host._copyable_characteristics = self.capture
        self.assertEqual(f.root.ref, commit_source_flip(f.host, f.intent))
        restored = PermanentCompositionStorage.from_dict(f.root.permanent_composition.to_dict())
        part = restored.parts[1]
        self.assertEqual("Teacher", part.copiable_values[COPIABLE_FACE_FIELD])
        detached = part.detached_card()
        self.assertEqual("stack", detached.zone)
        self.assert_binding(detached, "Student")
