import unittest
from types import SimpleNamespace as NS

from quorune.carddb_characteristics import library_card_rules_names
from quorune.library_search_model import counted_search_selector_is_closed
from quorune.rules.casting.face_queries import _discover_cast_methods


class SplitIntegration(unittest.TestCase):
    def setUp(self):
        self.record = NS(layout="split", faces=({"name": "Left"}, {"name": "Right"}))
        self.host = NS(card_record=lambda card: self.record,
                       _select_cast_face=lambda record, name: record.faces[1])
        self.card = NS(active_face="Right", annotations={
            "prospective_cast_face": True, "prospective_dfc_name": "Right",
            "copy_overrides": {},
        })

    def test_bound(self):
        self.assertEqual(((None, "Right"),), _discover_cast_methods(self.host, self.card))
        self.assertEqual(("Left", "Right"), library_card_rules_names(self.record))
        self.record.faces = self.record.faces[:1]
        self.assertEqual((), _discover_cast_methods(self.host, self.card))
        with self.assertRaises(ValueError):
            library_card_rules_names(self.record)

    def test_search(self):
        for name, expected in (("Left", True), ("Left // Right", False), ("Left\rRight", False)):
            self.assertEqual(expected, counted_search_selector_is_closed(
                {"types": ["instant"], "names": [name]}, destination="hand"))

    def test_repair276_integrated_split_SplitIntegration_combined(self):
        from quorune.carddb_characteristics import base_card_characteristics

        self.record.faces[0].update(type_line="Instant", oracle_text="First")
        self.record.faces[1].update(type_line="Sorcery", oracle_text="Second")
        record = NS(**vars(self.record), type_line="", oracle_text="", name="Left // Right",
                    mana_cost="", mana_value=0, colors=[], keywords=[], produced_mana=[],
                    power=None, toughness=None, loyalty=None, defense=None)
        card = NS(zone="library", annotations={}, shared_type_doors=None,
                  active_face="Right", object_kind="card", face_down=False)
        values = base_card_characteristics(card, record)
        self.assertEqual("First\nSecond", values["oracle_text"])
        self.assertEqual("Instant // Sorcery", values["type_line"])
