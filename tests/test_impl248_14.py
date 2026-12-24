"""CR 710. Receiver status is separate from the names in a copied frame."""

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from quorune.card_program_faces import selected_face_id
from quorune.entry_copy import COPIABLE_FACE_FIELD
from quorune.model import CardInstance
from quorune.rules.copied_flip_faces import (
    COPIED_FLIP_FACES,
    FLIPPED_STATUS,
    CopiedFlipFaces,
    capture_copied_flip_faces,
    current_flip_copy_values,
    current_flipped_status,
)


class CopiedOrientationTests(unittest.TestCase):
    def setUp(self):
        common = {"colors": ["W"], "mana_cost": "{1}{W}{W}", "mana_value": 3}
        self.faces = CopiedFlipFaces(
            dict(common, name="Top", power="2", toughness="2", **{COPIABLE_FACE_FIELD: "Top"}),
            dict(common, name="Bottom", power="3", toughness="4", **{COPIABLE_FACE_FIELD: "Bottom"}),
        )
        self.receiver = CardInstance(
            object_id="id", ref="receiver", oracle_id="oid", printed_name="Receiver",
            owner="B", controller="C", zone="battlefield", active_face="Receiver",
            annotations={"copy_overrides": self.faces.current_values(flipped=True)},
        )

    def test_receiver_status_overrides_legacy_copy_in_display_and_program_selection(self):
        receiver = CardInstance.from_dict(json.loads(json.dumps(self.receiver.to_dict())))
        snapshot = receiver.annotations["copy_overrides"]
        original = self.faces.current_values(flipped=True)
        for status, expected in ((None, "Bottom"), (False, "Top"), (True, "Bottom")):
            for tapped in (True, False):
                with self.subTest(status=status, tapped=tapped):
                    annotations = dict(receiver.annotations)
                    if status is not None:
                        annotations[FLIPPED_STATUS] = status
                    card = replace(receiver, annotations=annotations, tapped=tapped)
                    self.assertEqual(expected, selected_face_id(None, card))
                    self.assertEqual(expected, current_flip_copy_values(card, snapshot)["name"])
                    self.assertIs(expected == "Bottom", current_flipped_status(None, card))
        detached = current_flip_copy_values(receiver, snapshot)
        detached[COPIED_FLIP_FACES]["normal"]["name"] = "Edited"
        self.assertEqual(original, snapshot)

    def test_off_battlefield_views_never_use_alternative_copy_or_abilities(self):
        for zone in ("library", "hand", "stack", "exile", "graveyard", "command"):
            for override in ({}, {FLIPPED_STATUS: True}):
                with self.subTest(zone=zone, override=override):
                    card = replace(self.receiver, zone=zone, annotations={**self.receiver.annotations, **override})
                    values = current_flip_copy_values(card, card.annotations["copy_overrides"])
                    self.assertEqual(("Top", "2", "2"), (values["name"], values["power"], values["toughness"]))
                    self.assertEqual("Top", selected_face_id(None, card))
                    self.assertFalse(current_flipped_status(None, card))

    def test_missing_face_ids_do_not_turn_a_normal_copy_into_an_alternative(self):
        faces = CopiedFlipFaces({"name": "Normal"}, {"name": "Alternative"})
        snapshot = faces.current_values(flipped=False)
        card = replace(self.receiver, annotations={"copy_overrides": snapshot})
        self.assertFalse(current_flipped_status(None, card))
        self.assertEqual("Normal", current_flip_copy_values(card, snapshot)["name"])
        card.annotations[FLIPPED_STATUS] = True
        self.assertEqual("Alternative", current_flip_copy_values(card, snapshot)["name"])

    def test_reject_untyped_status_and_disagreeing_shared_fields(self):
        for bad in (None, 0, 1, "true"):
            card = replace(self.receiver, annotations={**self.receiver.annotations, FLIPPED_STATUS: bad})
            with self.subTest(status=bad), self.assertRaises(ValueError):
                selected_face_id(None, card)
            with self.assertRaises(ValueError):
                current_flipped_status(None, card)
        for field, value in (("mana_cost", ""), ("mana_value", 0), ("colors", []), ("color_indicator", ["R"])):
            wire = self.faces.to_dict()
            wire["alternative"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                CopiedFlipFaces.from_dict(wire)

    def test_only_a_printed_flip_frame_can_infer_status_from_an_active_label(self):
        record = SimpleNamespace(layout="flip", faces=({"name": "Top"}, {"name": "Bottom"}))
        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=lambda _: record))
        card = replace(self.receiver, annotations={}, active_face="Bottom", tapped=True)
        self.assertTrue(current_flipped_status(host, card))
        self.assertFalse(current_flipped_status(host, replace(card, zone="graveyard")))
        self.assertFalse(current_flipped_status(host, replace(card, annotations={FLIPPED_STATUS: False})))
        self.assertFalse(current_flipped_status(host, replace(card, active_face="Top")))
        for layout in ("transform", "modal_dfc", "double_faced_token"):
            record.layout = layout
            self.assertFalse(current_flipped_status(host, card))

    def test_capture_reads_two_explicit_orientations_without_mutating_model(self):
        model = replace(self.receiver, zone="graveyard", active_face=None, annotations={})
        record = SimpleNamespace(layout="flip", faces=({"name": "Top"}, {"name": "Bottom"}))
        observations = []

        def read(view):
            observations.append((view.zone, view.active_face, current_flipped_status(host, view)))
            values = self.faces.current_values(flipped=view.annotations[FLIPPED_STATUS])
            values.pop(COPIED_FLIP_FACES)
            return values

        host = SimpleNamespace(card_record=lambda _: record, _copyable_characteristics=read,
                               card_db=SimpleNamespace(by_oracle_id=lambda _: record))
        before = model.to_dict()
        captured = capture_copied_flip_faces(host, model)
        self.assertEqual([("battlefield", "Top", False), ("battlefield", "Bottom", True)], observations)
        self.assertEqual(("2", "3"), (captured.normal["power"], captured.alternative["power"]))
        self.assertEqual(before, model.to_dict())
        for layout in ("transform", "modal_dfc", "double_faced_token"):
            record.layout = layout
            self.assertIsNone(capture_copied_flip_faces(host, model))
        self.assertEqual(2, len(observations))
