from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.composition_face_changes import commit_face_up_status
from quorune.errors import GameRuleError
from quorune.face_down_copy import current_face_down_copy_values, revealed_face_down_characteristics
from quorune.manifest import library_face_down_annotations, manifest_turn_up_spec
from quorune.model import CardInstance


class FaceTests(TestCase):
    def setUp(self):
        self.card = CardInstance("a", "r", "o", "Hidden", "A", "B", "battlefield",
                                 face_down=True, annotations=library_face_down_annotations(cloaked=False))
        state = NS(cards={"a": self.card}, face_down_characteristics_version=1, timestamp_sequence=2, continuous_effects=[])
        self.host = NS(state=state)
        self.owner = NS(host=self.host, state=state)

    def test_repair278_face_FaceTests_mask(self):
        card = self.card
        self.assertEqual("2", current_face_down_copy_values(self.host, card)["power"])
        card.face_down = 1
        self.assertIsNone(manifest_turn_up_spec(self.host, "B", card))
        for card.zone in ("stack", "battlefield"):
            with self.assertRaises(GameRuleError):
                current_face_down_copy_values(self.host, card)

    def test_repair278_face_FaceTests_stale(self):
        def change(host, card, *, preview, selections):
            self.assertFalse(preview.face_down)
            self.assertTrue(card.face_down)
            card.controller = "C"

        with patch("quorune.semantic_runtime.entry_copy.resolve_face_up_copy", change):
            with self.assertRaisesRegex(GameRuleError, "subject changed"):
                commit_face_up_status(self.owner, self.card, viewers=("A", "B", "C"))
        self.assertTrue(self.card.face_down)
        self.assertEqual(2, self.host.state.timestamp_sequence)
        with patch("quorune.semantic_runtime.entry_copy.resolve_face_up_copy", return_value=None):
            commit_face_up_status(self.owner, self.card, viewers=("A", "B", "C"))
        self.assertEqual(["A", "B", "C"], self.card.revealed_to)

    def test_flip(self):
        record = NS(layout="flip", oracle_id="o", faces=[
            dict(name="First", type_line="Creature"), dict(name="Second", type_line="Enchantment")])
        self.host.card_db = NS(by_oracle_id=lambda key: record)
        self.card.active_face = "First"
        self.card.annotations.update(flipped=True, copy_overrides={"name": "Other"})
        with patch("quorune.carddb_characteristics.base_card_characteristics",
                   side_effect=lambda view, rec: (view.active_face, view.annotations)):
            self.assertEqual(("Second", {}), revealed_face_down_characteristics(self.host, self.card))
        self.assertTrue(self.card.face_down)
        self.card.annotations["flipped"] = 1
        with self.assertRaises(GameRuleError):
            revealed_face_down_characteristics(self.host, self.card)
