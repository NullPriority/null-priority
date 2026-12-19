import unittest
from types import SimpleNamespace

from quorune.rules.composition_faces import _physical_turn_up_face, physical_card_transform_faces
from quorune.zone_trigger_events import type_parts


class PhysicalSidesTests(unittest.TestCase):
    def test_masked_sides_ignore_transform_and_restore_front(self):
        host = SimpleNamespace(_type_parts=type_parts)
        faces = ({"name": "Day", "type_line": "Land"}, {"name": "Night", "type_line": "Creature"})
        for layout in ("modal_dfc", "transform"):
            with self.subTest(layout=layout):
                record = SimpleNamespace(layout=layout, faces=faces)
                card = SimpleNamespace(active_face="Night", face_down=True)
                self.assertIsNone(physical_card_transform_faces(host, card, record))
                self.assertEqual(("Day", "Land"), _physical_turn_up_face(
                    host, card, is_token=False, record=record))
                self.assertEqual(("Night", True), (card.active_face, card.face_down))
                card.face_down = False
                self.assertEqual(("Night", "Day"), physical_card_transform_faces(host, card, record))
                record.layout = "meld"
                self.assertIsNone(physical_card_transform_faces(host, card, record))

    def test_invalid_reverse_cannot_supply_a_physical_pair(self):
        host = SimpleNamespace(_type_parts=type_parts)
        front = {"name": "Day", "type_line": "Land"}
        card = SimpleNamespace(active_face="Day", face_down=False)
        for reverse in (front, {"name": "Night"}, {"name": " ", "type_line": "Creature"}):
            with self.subTest(reverse=reverse):
                record = SimpleNamespace(layout="transform", faces=(front, reverse))
                with self.assertRaises(ValueError):
                    physical_card_transform_faces(host, card, record)
                with self.assertRaises(ValueError):
                    _physical_turn_up_face(host, card, is_token=False, record=record)
