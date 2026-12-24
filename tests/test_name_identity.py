"""English Oracle identities, including private selection and alternate titles."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quorune.card_printing import CardPrinting
from quorune.carddb import CardDatabase
from quorune.carddb_characteristics import (
    base_card_characteristics, different_rules_names, public_object_rules_names, same_rules_name,
)
from quorune.deck import CommanderDeckConstraints, CommanderDeckInventory, DeckDefinition, DeckEntry
from quorune.dynamic_characteristics import _name_quantity_values
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.runtime_alias import lookup_runtime_alias
from quorune.selection.different_name_search import require_distinct_search_card_names
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record


class NameIdentityTests(unittest.TestCase):
    def test_catalog_printings_and_secondary_title_share_singleton_count(self):
        title = "Greymond, Avacyn's Stalwart"
        alias = "Rick, Steadfast Leader"
        oid = "739a5220-50cd-4148-be58-1bbdeef2954e"
        with TemporaryDirectory() as folder:
            catalog = Path(folder) / "names.json"
            catalog.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{
                "oracle_id": oid, "name": title, "type_line": "Legendary Creature", "layout": "normal",
            }]}), encoding="utf-8")
            database = catalog.with_suffix(".sqlite3")
            build_fixture_database([catalog], database)
            db = CardDatabase(database)
            try:
                record = lookup_runtime_alias(db, alias)
                self.assertEqual((oid, title), (record.oracle_id, record.name))
                deck = DeckDefinition("prints", [DeckEntry(title, 1), DeckEntry(alias, 1)], [])
                inventory = CommanderDeckInventory.resolve(db, deck)
                self.assertEqual({title: 2}, dict(inventory.counts))
                self.assertIsNotNone(CommanderDeckConstraints.copy_issue(record, inventory.counts[title]))
                self.assertIsNone(CommanderDeckConstraints.copy_issue(record, 1))
            finally:
                db.close()
        card = CardInstance("one", "ref", oid, title, "A", "A", "battlefield")
        public = base_card_characteristics(card, record)
        self.assertIsNotNone(_name_quantity_values(None, card, public, alias, card.zone))
        self.assertIsNone(_name_quantity_values(None, card, public, "Plains", card.zone))

    def test_language_and_hidden_zone_do_not_supply_display_names(self):
        record = replace(query_record(""), name="Grizzly Bears")
        groups = []
        for language, label in (("en", "Grizzly Bears"), ("fr", "Grizzlis")):
            card = CardInstance(language, language, record.oracle_id, label, "A", "A", "battlefield",
                                printing=CardPrinting(language=language, faces=(label,)))
            effective = base_card_characteristics(card, record)
            groups.append(public_object_rules_names(card, effective, record))
            self.assertEqual((), public_object_rules_names(replace(card, zone="hand"), effective, record))
            self.assertEqual((), public_object_rules_names(replace(card, face_down=True), effective, record))
        self.assertEqual([("Grizzly Bears",)] * 2, groups)
        self.assertTrue(same_rules_name(*groups))
        self.assertFalse(different_rules_names(*groups))

    def test_common_intersection_and_private_search(self):
        ab = ("A", "B")
        self.assertTrue(same_rules_name(ab, ("B",), ("B", "C")))
        self.assertFalse(same_rules_name(ab, ("B", "C"), ("A", "C")))
        self.assertFalse(same_rules_name((), ()))
        self.assertFalse(different_rules_names(ab, ()))
        self.assertTrue(different_rules_names(ab, ("C",)))
        self.assertFalse(different_rules_names(ab, ("B",)))
        split = replace(query_record(""), name="A // B", layout="split", faces=({"name": "A"}, {"name": "B"}))
        records = [split, replace(split, name="B", layout="normal", faces=()),
                   replace(split, name="C", layout="normal", faces=())]
        cards = [CardInstance(str(i), str(i), row.oracle_id, row.name, "A", "A", "library")
                 for i, row in enumerate(records)]
        host = SimpleNamespace(card_record=lambda card: records[int(card.object_id)])
        require_distinct_search_card_names(host, [cards[0], cards[2]])
        with self.assertRaises(GameRuleError) as failure:
            require_distinct_search_card_names(host, cards[:2])
        self.assertEqual("Choose cards with different names", str(failure.exception))
        self.assertEqual(["library"] * 3, [card.zone for card in cards])
