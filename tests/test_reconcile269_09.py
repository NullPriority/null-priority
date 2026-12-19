import unittest

from quorune.manifest import MANIFEST_MARKER, is_manifested, library_face_down_annotations
from quorune.model import CardInstance
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, MORPH_FACE_DOWN_VALUES
from quorune.zone_object_state import mark_card_manifested


class ManifestProjectionTests(unittest.TestCase):
    def test_manifest_entry_owns_each_list_without_changing_the_plain_mask(self):
        expected = {
            "name": "", "mana_cost": "", "mana_value": 0, "text": "",
            "supertypes": [], "card_types": ["Creature"], "subtypes": [],
            "colors": [], "abilities": [], "power": 2, "toughness": 2,
        }
        cards = [
            CardInstance(key, key, key, "Private name", "A", seat, "battlefield")
            for key, seat in (("one", "B"), ("two", "C"))
        ]
        for card in cards:
            mark_card_manifested(card, controller=card.controller)
            self.assertTrue(is_manifested(card))
            self.assertEqual(card.known_to, [card.controller])
            self.assertEqual(card.revealed_to, [])
            self.assertEqual(card.annotations, {
                MANIFEST_MARKER: {"schema_version": 1},
                MORPH_FACE_DOWN_ANNOTATION: expected,
            })

        first, second = (card.annotations[MORPH_FACE_DOWN_ANNOTATION] for card in cards)
        for field, value in expected.items():
            if isinstance(value, list):
                self.assertIsNot(first[field], MORPH_FACE_DOWN_VALUES[field])
                self.assertIsNot(first[field], second[field])
                first[field].append("Private name")
        self.assertFalse(is_manifested(cards[0]))
        self.assertTrue(is_manifested(cards[1]))
        self.assertEqual(second, expected)
        self.assertEqual(MORPH_FACE_DOWN_VALUES, expected)
        self.assertEqual(library_face_down_annotations(cloaked=False), cards[1].annotations)
