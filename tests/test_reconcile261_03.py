"""CR 701.40b and 712.12a. Isolate printed-front pricing from card registration."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.manifest import library_face_down_annotations, manifest_turn_up_spec


class ManifestFrontTests(unittest.TestCase):
    def setUp(self):
        self.front = {"name": "Front", "type_line": "Creature", "mana_cost": "{0}"}
        self.back = {"name": "Back", "type_line": "Creature", "mana_cost": "{G}"}
        self.record = SimpleNamespace(oracle_id="fixture", layout="modal_dfc",
                                      faces=(self.front, self.back))
        self.host = SimpleNamespace(
            card_db=SimpleNamespace(by_oracle_id=lambda identity: self.record),
            _type_parts=lambda line: (line.lower().split(), ()),
        )
        self.card = SimpleNamespace(
            oracle_id="fixture", object_kind="card", is_token=False, controller="A",
            phased_out=False, face_down=True, zone="battlefield",
            annotations=library_face_down_annotations(cloaked=False),
        )

    def test_zero_price_still_requires_complete_source(self):
        with patch("quorune.manifest._manifest_source_is_complete", return_value=False) as ready:
            self.assertIsNone(manifest_turn_up_spec(self.host, "A", self.card))
            ready.assert_called_once_with(self.host, "fixture")
            ready.return_value = True
            spec = manifest_turn_up_spec(self.host, "A", self.card)
            self.assertEqual(("manifest", "{0}"), (spec.method, spec.cost_text))

    def test_creature_back_never_supplies_missing_front_requirements(self):
        with patch("quorune.manifest._manifest_source_is_complete") as ready:
            for layout in ("modal_dfc", "transform"):
                self.record.layout = layout
                for front in ({"type_line": "Land", "mana_cost": "{0}"},
                              {"type_line": "Creature", "mana_cost": ""}):
                    with self.subTest(layout=layout, front=front):
                        self.record.faces = (front, self.back)
                        self.assertIsNone(manifest_turn_up_spec(self.host, "A", self.card))
                        self.assertTrue(self.card.face_down)
            ready.assert_not_called()
