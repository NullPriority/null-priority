import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from quorune.carddb import CardDatabase, build_card_database, file_sha256
from quorune.carddb_characteristics import (
    different_rules_names, library_card_rules_names, library_reveal_printed_identity, same_rules_name,
)


class CatalogIdentityTests(TestCase):
    def test_omen_reveal_and_search_agree_in_either_order(self):
        main = dict(name="Sky", type_line="Creature — Dragon")
        inset = dict(name="Wind", type_line="Instant — Omen")
        for faces in ((inset, main), (main, inset)):
            record = SimpleNamespace(layout="adventure", faces=faces)
            self.assertEqual(("Sky", main["type_line"]), library_reveal_printed_identity(record))
            names = library_card_rules_names(record)
            self.assertEqual(("Sky",), names)
            self.assertTrue(different_rules_names(names, ("Wind",)))
            self.assertFalse(same_rules_name(names, ("Wind",)))
        with self.assertRaises(ValueError):
            library_card_rules_names(SimpleNamespace(layout="adventure", faces=(inset, inset)))

    def test_split_catalog_combines_only_split_costs(self):
        faces = [dict(name="Rain", mana_cost="{U}", type_line="Instant"),
                 dict(name="Shine", mana_cost="{2}{W}{U}", type_line="Sorcery")]
        with TemporaryDirectory() as root:
            cards, rulings, db = (Path(root) / n for n in ("cards", "rulings", "db"))
            row = dict(name="Rain // Shine", layout="split", oracle_id="split", card_faces=faces)
            cards.write_text(json.dumps(row) + "\n", encoding="utf8")
            rulings.write_text("", encoding="utf8")
            pin = file_sha256(cards)
            build_card_database(cards, rulings, db, expected_oracle_sha256=pin)
            with CardDatabase(db, expected_oracle_sha256=pin) as catalog:
                record = catalog.by_oracle_id("split")
                self.assertEqual(5, record.mana_value)
                self.assertEqual(("W", "U"), record.colors)
                self.assertEqual("{U} // {2}{W}{U}", record.mana_cost)
                names = library_card_rules_names(record)
                self.assertEqual(("Rain", "Shine"), names)
                self.assertFalse(different_rules_names(names, ("Shine",)))
                self.assertTrue(same_rules_name(names, ("Rain",)))
                self.assertFalse(same_rules_name(names, ("Rain",), ("Shine",)))
