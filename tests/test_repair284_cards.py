import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from quorune.carddb import (CardDatabase, ExpansionSymbolReview, PrintingReference,
                            build_card_database, supplementary_card)
from quorune.carddb_characteristics import copiable_card_characteristics, public_object_rules_names, same_rules_name
from quorune.deck import _construction_issue
from quorune.model import CardInstance
from quorune.rules.copied_flip_faces import COPIED_FLIP_FACES, current_flip_copy_values


class Catalog(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.path = root / "db"
        self.names = ("City of Brass", "Ornithopter", "Reveka, Wizard Savant", "Forest")
        rows = [dict(name=name, oracle_id=str(i), type_line="Artifact", oracle_text="Flying",
                     printed_text="Haste", legalities={"commander": "legal"}, set="arn")
                for i, name in enumerate(self.names)]
        source = root / "cards"
        source.write_text("".join(json.dumps(row) + "\n" for row in rows))
        (root / "rules").write_bytes(b"")
        build_card_database(source, root / "rules", self.path, include_raw=True)
        self.db = CardDatabase(self.path)
        self.addCleanup(self.db.close)
        self.card = CardInstance("id", "ref", "1", "Ornithopter", "A", "A", "battlefield")

    def test_repair284_cards_Catalog_alias(self):
        alias = self.path.with_name("alias")
        alias.hardlink_to(self.path)
        with patch.dict(os.environ, QUORUNE_PINNED_CARD_DB=str(self.path),
                        QUORUNE_PINNED_ORACLE_SHA256="0" * 64):
            with CardDatabase(alias) as reader, self.assertRaises(ValueError):
                reader.by_oracle_id("1")
        self.assertEqual("Flying", self.db.by_oracle_id("1").oracle_text)

    def test_owner(self):
        owner = CardInstance.outside_owner
        self.assertEqual("A", owner(involved=self.card, sideboard_starter="B", legal_owner="C"))
        self.assertEqual("B", owner(sideboard_starter="B", legal_owner="C"))
        self.assertEqual("C", owner(legal_owner="C"))
        with self.assertRaises(ValueError):
            owner(sideboard_starter="", legal_owner="C")

    def test_forms(self):
        row = self.db.by_oracle_id("1")
        self.assertIsNone(_construction_issue(row))
        self.assertIsNone(_construction_issue(replace(row, raw={"set": "new"})))
        for kind in ("Plane", "Phenomenon", "Dungeon", "Scheme", "Vanguard"):
            special = replace(row, type_line=kind)
            self.assertTrue(_construction_issue(special))
            self.assertEqual(kind != "Dungeon", supplementary_card(special, allow_dungeon=True))

    def test_both_faces(self):
        faces = dict(schema_version=1, normal=dict(name="Red", artist="A"),
                     alternative=dict(name="Blue", collector_number="1"))
        for face in ("normal", "alternative"):
            faces[face].update(color_indicator=["G"], hand_modifier=1, life_modifier=-1,
                               ability_fragments=[{"set": "rule"}])
        self.card.annotations["copy_overrides"] = {COPIED_FLIP_FACES: faces}
        self.card.annotations["flipped"] = False
        copy = copiable_card_characteristics(self.card, None, {})
        for flipped, name in ((False, "Red"), (True, "Blue")):
            self.card.annotations["flipped"] = flipped
            current = current_flip_copy_values(self.card, copy)
            self.assertEqual(name, current["name"])
            self.assertTrue({"artist", "collector_number"}.isdisjoint(current))
            self.assertEqual([["G"], 1, -1, [{"set": "rule"}]],
                             [current[k] for k in ("color_indicator", "hand_modifier",
                                                  "life_modifier", "ability_fragments")])
        self.assertEqual("1", faces["alternative"]["collector_number"])

    def test_repair284_cards_Catalog_names(self):
        names = public_object_rules_names(self.card, {"name": "Blue", "additional_rules_names": ["Red"]})
        self.assertTrue(same_rules_name(names, ("Blue",)))
        self.assertTrue(same_rules_name(names, ("Red",)))
        self.assertFalse(same_rules_name(names, ("Blue",), ("Red",)))
        self.card.face_down = True
        self.assertEqual((), public_object_rules_names(self.card, {"name": "Blue"}))

    def test_printing(self):
        raw = dict(id="p", oracle_id="1", set="exo", lang="en", rarity="rare", type_line="Artifact")
        card = replace(self.db.by_oracle_id("1"), raw=raw)
        data = json.dumps(raw).encode()
        ref = PrintingReference("p", "1", hashlib.sha256(data).hexdigest(),
                                ExpansionSymbolReview("gold", False, False))
        ref.verify(card, data)
        with self.assertRaises(ValueError):
            replace(ref, symbol=ExpansionSymbolReview("silver", False, False)).verify(
                replace(card, raw=dict(raw, rarity="uncommon")), data)
        with self.assertRaises(ValueError):
            replace(ref, symbol=ExpansionSymbolReview("black", True, False)).verify(card, data)

    def test_archive(self):
        rows = self.db.rules_digest(self.names, format="json", include_rulings=False)
        self.assertEqual([["ARABIAN_NIGHTS"], ["ANTIQUITIES"], ["HOMELANDS"], []],
                         [row["original_expansions_206_3"] for row in rows])
        report = self.db.rules_digest(self.names, include_rulings=False)
        self.assertEqual(3, report.count("[Card Set Archive](https://magic.wizards.com/en/products/card-set-archive)"))
        self.assertNotIn("Card Set Archive", report.split("### Forest")[-1])
