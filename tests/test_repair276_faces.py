from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.composition_face_changes import commit_face_up_status
from quorune.model import CardInstance
from quorune.morph import (
    FixedManaFaceDownMethodSpec, MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION,
    MorphError, face_down_characteristics, morph_face_down_annotation, validated_face_down_mask,
)
from quorune.rules.fuse import compiled_fuse_spec, split_face_names


class FaceOwnerTests(TestCase):
    def setUp(self):
        spec = FixedManaFaceDownMethodSpec.from_cost("{2}")
        self.card = CardInstance("a", "r", "o", "Hidden", "A", "A", "battlefield",
            face_down=True, annotations={
                MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(spec.method),
                MORPH_METHOD_ANNOTATION: morph_face_down_annotation(spec),
                "copy_overrides": {"name": "Retained"},
            })
        self.owner = SimpleNamespace(host=None, state=SimpleNamespace(
            cards={"a": self.card}, continuous_effects=[], timestamp_sequence=3))
        self.record = SimpleNamespace(layout="split", raw={}, faces=({"name": "Left"}, {"name": "Right"}))

    def test_detached_face_up(self):
        def suspend(host, card, *, preview, selections):
            self.assertFalse(preview.face_down)
            self.assertNotIn(MORPH_FACE_DOWN_ANNOTATION, preview.annotations)
            self.assertNotIn(MORPH_METHOD_ANNOTATION, preview.annotations)
            self.assertEqual(["A", "B"], preview.known_to)
            preview.annotations["copy_overrides"]["name"] = "Changed"
            raise RuntimeError("pending")
        before = self.card.to_dict()
        with patch("quorune.semantic_runtime.entry_copy.resolve_face_up_copy", suspend):
            with self.assertRaisesRegex(RuntimeError, "pending"):
                commit_face_up_status(self.owner, self.card, viewers=("A", "B"))
        self.assertTrue(self.card.face_down)
        self.assertEqual(before, self.card.to_dict())
        self.assertEqual("Retained", self.card.annotations["copy_overrides"]["name"])
        with patch("quorune.semantic_runtime.entry_copy.resolve_face_up_copy", return_value=None):
            commit_face_up_status(self.owner, self.card, viewers=("A", "B"))
        self.assertFalse(self.card.face_down)
        self.assertNotIn(MORPH_FACE_DOWN_ANNOTATION, self.card.annotations)

    def test_mask_digest(self):
        self.assertEqual(2, validated_face_down_mask(self.card)["power"])
        for bad in ("stale", "a"*63, "G"*64, "a"*64 + " "):
            self.card.annotations[MORPH_METHOD_ANNOTATION]["spec_fingerprint"] = bad
            with self.assertRaises(MorphError):
                validated_face_down_mask(self.card)

    def test_split_pair(self):
        self.assertEqual(("Left", "Right"), split_face_names(self.record))
        for faces in ((), ({"name": "Left"},), self.record.faces * 2,
                      ({"name": "Left"}, {"name": "LEFT"}), (None, {}),
                      ({"name": "Left"}, {"name": "Right", "card_back_id": "wrong"})):
            bad = SimpleNamespace(layout="split", raw={}, faces=faces)
            self.assertIsNone(split_face_names(bad))
            self.assertIsNone(compiled_fuse_spec(None, self.card, record=bad))
        self.record.raw["card_back_id"] = "wrong"
        self.assertIsNone(split_face_names(self.record))
