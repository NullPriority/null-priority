import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

import test_permanent_composition as fixtures
import test_incubate_rules as incubate
from test_impl255_03 import printing
from quorune.carddb import _stored_card_raw
from quorune.card_inspection_projection import CardInspectionProjection
from quorune.composition_storage import PermanentCompositionStorage
from quorune.defined_token_faces import DEFINED_TOKEN_FACES_FIELD, DefinedTransformingToken
from quorune.permanent_composition import MergePosition
from quorune.permanent_transform import (
    physical_entry_plan, set_transform_prohibition, transform_permanent, PermanentTransformError,
)
from quorune.physical_face_layout import reference_faces


class FaceTests(unittest.TestCase):
    def test_repair285_faces_FaceTests_catalog(self):
        raw = {"set": "neo", "layout": "transform", "unrelated": "hidden"}
        compact = _stored_card_raw(raw, False)
        self.assertEqual(compact, {"set": "neo"})
        card = replace(printing(), raw=compact)
        self.assertEqual([v["face_mark"]["symbol"] for v in reference_faces(card)],
                         ["closed_fan", "open_fan"])
        self.assertEqual({}, _stored_card_raw(dict(raw, layout="normal"), False))

    def test_view(self):
        root, base, incoming = fixtures.CompositionStorageTests().snapshots()
        root.permanent_composition = PermanentCompositionStorage.single(base).merge(
            incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        record = replace(printing(), oracle_id=root.oracle_id)
        host = NS(card_db=NS(by_oracle_id=lambda oid: record), _card_visible=lambda c, who: who == "A")
        for viewer in "ABCD":
            obj = {}
            CardInspectionProjection._add_printed_sides(host, obj, root, viewer)
            if viewer == "A":
                self.assertEqual([[v["name"] for v in row["printed_sides"]]
                                  for row in obj["component_printed_sides"]], [["First", "Second"]] * 2)
            else:
                self.assertEqual(obj, {})
        root.face_down = True
        obj = {}
        CardInspectionProjection._add_printed_sides(host, obj, root, "A")
        self.assertEqual(obj, {})

    def test_modal(self):
        record = printing(layout="modal_dfc")
        record = replace(record, faces=(record.faces[0], dict(record.faces[1], type_line="Land")))
        host = NS(card_record=lambda _: record, state=NS(day_night="day"))
        card = fixtures.CompositionSnapshotTests().card(
            object_kind="card_copy", face_down=False, zone="exile", active_face=None)
        self.assertEqual(physical_entry_plan(host, card, "Second").face, "Second")
        self.assertIsNone(physical_entry_plan(host, card, "unknown").destination)
        card.zone = "stack"
        self.assertIsNone(physical_entry_plan(host, card, None).destination)
        card.active_face = "First"
        self.assertEqual(physical_entry_plan(host, card, None).face, "First")

    def test_repair285_faces_FaceTests_stack(self):
        make = incubate.DefinedTokenFaceTests().copied_face
        for line, expected in (("Instant", "graveyard"), ("Sorcery", "graveyard"), ("Land", "battlefield")):
            definition = DefinedTransformingToken(make(), make("reverse", type_line=line), 2)
            card = fixtures.CompositionSnapshotTests().card(
                object_kind="card_copy", zone="stack", face_down=False, active_face=definition.front.name,
                annotations={"copy_overrides": {DEFINED_TOKEN_FACES_FIELD: definition.to_dict()}})
            self.assertEqual(physical_entry_plan(None, card, "reverse").destination, expected)
            card.active_face = "reverse"
            self.assertEqual(physical_entry_plan(None, card, None).destination, expected)
            card.active_face = None
            self.assertIsNone(physical_entry_plan(None, card, None).destination)

    def test_repair285_faces_FaceTests_stale(self):
        card = fixtures.CompositionSnapshotTests().card(face_down=False)
        stale = replace(card, annotations={})
        host = NS(state=NS(cards={card.object_id: card}))
        set_transform_prohibition(card, effect_id="one", active=True)
        self.assertIsNone(transform_permanent(host, stale, expected_transform_count=0,
                                             day_night_instruction=False))
        card.phased_out = True
        with self.assertRaises(PermanentTransformError):
            set_transform_prohibition(card, effect_id="two", active=True)
        set_transform_prohibition(card, effect_id="one", active=False)
        self.assertEqual(card.annotations, {"nested": {"values": [1, 2]}})
