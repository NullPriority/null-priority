from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.carddb import CardDatabase, OriginalExpansion, build_card_database, _combined_faces
from quorune.carddb_characteristics import (
    custom_copyable_characteristics, copiable_card_characteristics, public_object_rules_names,
)
from quorune.compiler.oracle_source_text import without_ability_word_label, without_parenthetical_reminder
from quorune.deck import DeckEntry, _construction_issue
from quorune.designated_construction import printed_identity
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        rows = [
            dict(name="Ornithopter", type_line="Artifact Creature — Thopter", oracle_text="Flying",
                 power="0", toughness="2", mana_cost="{0}", legalities={"commander": "legal"}),
            dict(name="Cryptic Spires", type_line="Land"),
            dict(name="Bitterblossom", type_line="Tribal Enchantment — Faerie"),
        ]
        (root / "cards").write_text("".join(json.dumps(dict(row, oracle_id=str(i))) + "\n"
                                            for i, row in enumerate(rows)), encoding="utf8")
        (root / "rulings").write_text("", encoding="utf8")
        build_card_database(root / "cards", root / "rulings", root / "catalog", include_raw=True)
        self.db = CardDatabase(root / "catalog")
        self.addCleanup(self.db.close)
        self.card = CardInstance("id", "ref", "0", "Ornithopter", "A", "A", "battlefield")

    def test_copy_projection(self):
        print_fields = dict(collector_number="1", illustration_credit="artist", legal_text="copyright",
                            illustration="art", expansion_symbol="icon", watermark="guild", flavor_text="Draw.")
        values = dict(print_fields, name="Copy", mana_cost="{1}", color_indicator=["G"],
                      type_line="Creature", oracle_text="Flying", power="2", toughness="1",
                      loyalty="4", defense="3", hand_modifier=1, life_modifier=-2)
        self.card.annotations["token_characteristics"] = values
        self.card.is_token = True
        token = custom_copyable_characteristics(self.card)
        spell = CardInstance("other", "ref2", "0", "Copy", "A", "A", "stack",
                             annotations={"copy_overrides": values})
        for result in (token, copiable_card_characteristics(spell, None, print_fields)):
            self.assertTrue(print_fields.keys().isdisjoint(result))
            for key in values.keys() - print_fields.keys():
                self.assertEqual(values[key], result[key])
            result["color_indicator"].append("B")
            self.assertEqual(["G"], values["color_indicator"])

    def test_current_names(self):
        arabian, antiquities, homelands = OriginalExpansion
        self.assertEqual([77, 85, 115], [len(item.value) for item in OriginalExpansion])
        self.assertTrue(arabian.matches(("Abu Ja'far",)))
        self.assertTrue(homelands.matches(("Reveka, Wizard Savant",)))
        self.assertFalse(homelands.matches(("Reveka",)))
        self.assertFalse(arabian.matches(()))
        effective = {"name": "Ornithopter", "additional_rules_names": ["City of Brass"]}
        names = public_object_rules_names(self.card, effective)
        self.assertTrue(arabian.matches(names))
        self.assertTrue(antiquities.matches(names))
        effective["name"] = "Forest"
        self.assertFalse(antiquities.matches(public_object_rules_names(self.card, effective)))
        self.card.face_down = True
        self.assertEqual((), public_object_rules_names(self.card, effective))
        digest = self.db.rules_digest(["Ornithopter"], format="json", include_rulings=False)
        self.assertEqual(["ANTIQUITIES"], digest[0]["original_expansions_206_3"])

    def test_printing_invariance(self):
        card = self.db.lookup("Ornithopter")
        before = compile_oracle_card(card)
        self.assertTrue(before.faces[0].nodes)
        for color in ("red-orange", "gold", "silver", "black", "white", "purple", None):
            variant = replace(card, raw=dict(card.raw, expansion_symbol=color, set="other",
                                             flavor_text="Destroy all artifacts.", watermark="guild"))
            self.assertEqual(before.faces, compile_oracle_card(variant).faces)
            self.assertEqual("legal", variant.legalities["commander"])
            self.assertEqual(printed_identity(card), printed_identity(variant))
        self.assertEqual("Flying", without_parenthetical_reminder("Flying (Draw three cards.)"))
        self.assertEqual("Draw a card.", without_ability_word_label("Raid — Draw a card."))
        self.assertIsNone(without_ability_word_label("If tapped — Draw a card."))

    def test_kindred_import(self):
        record = self.db.lookup("Bitterblossom")
        self.assertTrue(record.has_type("kindred"))
        self.assertFalse(record.has_type("tribal"))
        self.assertEqual("Tribal Enchantment — Faerie", record.raw["type_line"])
        faces = _combined_faces({"card_faces": [{"name": "Fixture", "type_line": "Tribal Instant — Tribal"}]})[2]
        self.assertEqual("Kindred Instant — Tribal", faces[0]["type_line"])

    def test_spires_per_entry(self):
        for pair in (("W", "G"), ("R", "U")):
            entry = DeckEntry("Cryptic Spires", circled=pair)
            record = DeckEntry(**entry.to_dict()).printed_record(self.db)
            self.assertEqual(frozenset(pair), printed_identity(record))
            self.assertTrue(_construction_issue(record))
        self.assertFalse(printed_identity(self.db.lookup("Cryptic Spires")))
        with self.assertRaises(ValueError):
            DeckEntry("Cryptic Spires", circled=("R", "R"))
        with self.assertRaises(ValueError):
            DeckEntry("Ornithopter", circled=("U", "B")).printed_record(self.db)
