import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase, build_card_database, file_sha256
from quorune.carddb_characteristics import (
    base_card_characteristics, copiable_card_characteristics,
    custom_copyable_characteristics, public_object_rules_names, same_rules_name,
)
from quorune.deck import _construction_issue
from quorune.entry_designations import resolve_entry_card_name
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.object_query import requested_controller
from quorune.selection.different_name_search import require_distinct_search_card_names


def card(zone="battlefield"):
    return CardInstance("one", "ref", "a", "Localized", "P1", "P2", zone)


class Views(unittest.TestCase):
    def catalog(self, *rows):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        src, rulings, out = (Path(folder.name) / x for x in ("src", "rulings", "db"))
        src.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
        rulings.touch()
        pin = file_sha256(src)
        build_card_database(src, rulings, out, expected_oracle_sha256=pin, include_raw=True)
        db = CardDatabase(out, expected_oracle_sha256=pin)
        self.addCleanup(db.close)
        return db

    def test_print(self):
        row = dict(name="North Gate", oracle_id="a", layout="normal", type_line="Land",
                   oracle_text="Draw a card.")
        plain = self.catalog(row)
        foreign = self.catalog(dict(row, lang="fr", printed_name="Porte",
                                    printed_text="Discard a card.", artist="X"))
        views = [base_card_characteristics(card(), db.lookup(row["name"]))
                 for db in (plain, foreign)]
        self.assertEqual(views[0], views[1])
        self.assertEqual(views[1]["name"], row["name"])
        self.assertEqual(views[1]["executable_oracle_text"], row["oracle_text"])
        foreign.connection.execute("UPDATE metadata SET value='bad' WHERE key='oracle_source_sha256'")
        with self.assertRaises(ValueError):
            foreign.lookup(row["name"])

    def test_deck(self):
        normal = dict(name="Both", oracle_id="z", layout="normal", type_line="Land")
        dungeon = dict(normal, oracle_id="a", layout="dungeon", type_line="Dungeon")
        db = self.catalog(normal, dungeon)
        self.assertEqual(db.lookup("Both").oracle_id, "z")
        special = db.by_oracle_id("a")
        self.assertIsNotNone(_construction_issue(special))
        self.assertIsNone(_construction_issue(special, supplemental=True))
        self.assertEqual(resolve_entry_card_name(db, "Both", nonland=True), "Both")

    def test_repair278_views_Views_control(self):
        c = card("graveyard")
        self.assertIsNone(c.controller_in_zone(c, c.zone))
        self.assertEqual(requested_controller(c), "P1")
        self.assertEqual(requested_controller(c, zone="stack"), "P2")
        self.assertEqual(c.outside_owner(involved=c, sideboard_starter="P2", legal_owner="P3"), "P1")
        self.assertEqual(c.outside_owner(sideboard_starter="P2", legal_owner="P3"), "P2")
        self.assertEqual(c.outside_owner(legal_owner="P3"), "P3")
        with self.assertRaises(ValueError):
            c.outside_owner(sideboard_starter="", legal_owner="P3")

    def test_parts(self):
        c = card()
        values = dict(hand_modifier=1, life_modifier=-2, color_indicator=["R"])
        marks = dict(set_code="ZZZ", language="fr", marks={"legal": "x"},
                     legal_text="x", credit="Y", finish="foil", collector_number="1")
        base = dict(values, **marks)
        c.annotations["token_characteristics"] = base
        c.annotations["copy_overrides"] = dict(marks)
        for view in (custom_copyable_characteristics(c), copiable_card_characteristics(c, None, base)):
            self.assertFalse(view.keys() & marks.keys())
            self.assertEqual({k: view[k] for k in values}, values)
            view["color_indicator"].clear()
            self.assertEqual(base["color_indicator"], ["R"])

    def test_repair278_views_Views_names(self):
        c = card()
        def names(a, b):
            return public_object_rules_names(c, dict(name=a, additional_rules_names=(b,)))
        left, middle = names("North", "South"), names("South", "East")
        self.assertFalse(same_rules_name(left, middle, names("East", "North")))
        self.assertTrue(same_rules_name(left, middle, names("South", "West")))
        c.face_down = True
        self.assertFalse(same_rules_name(left, names("North", "West")))
        db = self.catalog(dict(oracle_id="a", name="North", layout="normal", type_line="Land"),
                          dict(oracle_id="b", name="South", layout="normal", type_line="Land"))
        host = SimpleNamespace(card_record=lambda obj: db.by_oracle_id(obj.oracle_id))
        a, b = card("library"), card("library")
        b.oracle_id = "b"
        require_distinct_search_card_names(host, [a, b])
        b.oracle_id = "a"
        with self.assertRaises(GameRuleError):
            require_distinct_search_card_names(host, [a, b])

    def test_choices(self):
        db = self.catalog(
            dict(oracle_id="a", name="Scout // Shrine", layout="flip",
                 card_faces=[dict(name="Scout", type_line="Creature", mana_cost="{R}"),
                             dict(name="Shrine", type_line="Legendary Enchantment")]),
            dict(oracle_id="b", name="Union", layout="meld", type_line="Legendary Creature"),
            dict(oracle_id="c", name="Fragment", layout="meld", type_line="Land"))
        for name, allowed, denied in (("Scout", "creature", "legendary"),
                                      ("Shrine", "enchantment", "creature"),
                                      ("Union", "legendary", "land"),
                                      ("Fragment", "land", "creature")):
            with self.subTest(name=name):
                self.assertEqual(resolve_entry_card_name(
                    db, name, nonland=False, required_types=(allowed,)), name)
                with self.assertRaises(ValueError):
                    resolve_entry_card_name(db, name, nonland=False, required_types=(denied,))
