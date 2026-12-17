import hashlib
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.carddb import ExpansionSymbolReview, PrintingReference, _original_expansions
from quorune.carddb_characteristics import copiable_card_characteristics
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.defined_token_faces import DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_IDENTITY_FIELD
from quorune.model import CardInstance
from tests import test_repair284_cards as fixtures


class Data(unittest.TestCase):
    setUp = fixtures.Catalog.setUp

    def test_transform(self):
        card = CardInstance("id", "ref", "1", "Day", "A", "A", "battlefield", is_token=True)

        def face(name):
            values = dict(name=name, type_line="Creature", colors=[], keywords=[], produced_mana=[],
                          mana_cost="", mana_value=0, activated_abilities=[], artist="Ink",
                          color_indicator=["G"], hand_modifier=1, life_modifier=-1)
            return dict(schema_version=2, name=name, characteristics=values)

        original = dict(schema_version=2, front=face("Day"), back=face("Night"))
        card.annotations[DEFINED_TOKEN_IDENTITY_FIELD] = original
        result = copiable_card_characteristics(card, None, {"name": "Other"})
        for side in ("front", "back"):
            values = result[DEFINED_TOKEN_FACES_FIELD][side]["characteristics"]
            self.assertNotIn("artist", values)
            self.assertEqual((["G"], 1, -1), (values["color_indicator"], values["hand_modifier"],
                                               values["life_modifier"]))
            self.assertEqual("Ink", original[side]["characteristics"]["artist"])

    def test_eligibility(self):
        row = self.db.by_oracle_id("1")
        deck = DeckDefinition("fixture", [DeckEntry(row.name)], [])
        loader = DeckLoader(self.db)
        for edition in ("arn", "new"):
            for status in ("legal", "banned", "not_legal"):
                card = replace(row, raw={"set": edition}, legalities={"commander": status})
                with patch.object(self.db, "lookup", return_value=card):
                    issues = loader.commander_legality_issues(deck)
                    self.assertEqual([] if status == "legal" else [status],
                                     [issue["legality"] for issue in issues])
            for kind in ("Plane", "Scheme", "Dungeon", "Phenomenon", "Vanguard"):
                with patch.object(self.db, "lookup", return_value=replace(row, type_line=kind)):
                    self.assertEqual("commander_invalid_card_type",
                                     loader.commander_legality_issues(deck)[0]["code"])

    def test_repair286_data_Data_history(self):
        for index, expected in enumerate(("ARABIAN_NIGHTS", "ANTIQUITIES", "HOMELANDS", None)):
            row = self.db.by_oracle_id(str(index))
            for edition in ("arn", "atq", "hml"):
                raw = dict(id="p", oracle_id=str(index), set=edition, lang="en",
                           rarity="rare", type_line="Artifact")
                card = replace(row, raw=raw)
                self.assertEqual([expected] if expected else [], _original_expansions(card))
                source = json.dumps(raw).encode()
                ref = PrintingReference("p", str(index), hashlib.sha256(source).hexdigest(),
                                        ExpansionSymbolReview("black", True, False))
                ref.verify(card, source)
                with self.assertRaises(ValueError):
                    replace(ref, symbol=ExpansionSymbolReview("gold", False, False)).verify(card, source)
