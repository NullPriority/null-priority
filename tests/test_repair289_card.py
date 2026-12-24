import hashlib
import json
import unittest
from dataclasses import replace

from quorune.carddb import ExpansionSymbolReview, PrintingReference
from quorune.carddb_characteristics import base_card_characteristics, copiable_card_characteristics
from quorune.object_query import object_query_result, ObjectQueryError
from tests import test_repair284_cards as fixture


class Card(unittest.TestCase):
    setUp = fixture.Catalog.setUp

    def test_repair289_card_Card_parts(self):
        parts = dict(hand_modifier="+2", life_modifier="-1", color_indicator=["U"])
        values = dict(parts, legal_text="copyright", illustration="art", collector_number="4")
        self.card.annotations["token_characteristics"] = values
        self.card.is_token = True
        for zone in ("battlefield", "stack"):
            self.card.zone = zone
            base = base_card_characteristics(self.card, None)
            captured = copiable_card_characteristics(self.card, None, base)
            for key, value in parts.items():
                self.assertEqual(value, captured[key])
            self.assertTrue({"legal_text", "illustration", "collector_number"}.isdisjoint(captured))
            def query(visible):
                return object_query_result(self.card, captured, type_parts=((), (), ()),
                                           known_to_actor=visible, attached_to_ref=None)
            result = query(True)
            self.assertEqual((2, -1, ("U",)), (result.hand_modifier, result.life_modifier,
                                               result.color_indicator))
            with self.assertRaises(ObjectQueryError):
                _ = query(False).characteristics
            captured["color_indicator"].clear()
            self.assertEqual(["U"], values["color_indicator"])

    def test_repair289_card_Card_catalog(self):
        card = self.db.lookup("Ornithopter")
        view = base_card_characteristics(self.card, card)
        self.assertEqual("Flying", view["executable_oracle_text"])
        self.assertNotIn("printed_text", view)
        rows = self.db.rules_digest(self.names, format="json", include_rulings=False)
        for row in rows[:3]:
            self.assertEqual("https://magic.wizards.com/en/products/card-set-archive",
                             row["card_set_archive_206_5"])
        self.assertNotIn("card_set_archive_206_5", rows[-1])

    def test_repair289_card_Card_transition(self):
        for edition, early in (("sth", True), ("exo", False), ("usg", False)):
            raw = dict(id="p", oracle_id="1", set=edition, lang="en", rarity="rare",
                       type_line="Artifact")
            data = json.dumps(raw).encode()
            card = replace(self.db.by_oracle_id("1"), raw=raw)
            def citation(before):
                return PrintingReference("p", "1", hashlib.sha256(data).hexdigest(),
                                         ExpansionSymbolReview("black" if before else "gold",
                                                               before, False))
            citation(early).verify(card, data)
            with self.assertRaises(ValueError):
                citation(not early).verify(card, data)
            other = json.dumps(dict(raw, released_at=None)).encode()
            with self.assertRaises(ValueError):
                replace(citation(early), source_sha256=hashlib.sha256(other).hexdigest()).verify(card, other)
