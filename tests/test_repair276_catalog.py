import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from quorune.carddb import CardDatabase, build_card_database
from quorune.carddb_characteristics import (
    different_rules_names, library_card_rules_names, same_rules_name,
)
from quorune.card_printing import english_printing_aliases
from quorune.entry_designations import resolve_entry_card_name


class CatalogChoice(TestCase):
    def catalog(self, *rows):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        source, rulings, target = root / "oracle", root / "rulings", root / "cards.db"
        source.write_text("".join(json.dumps({"oracle_id": str(i), **row}) + "\n"
                                  for i, row in enumerate(rows)), encoding="utf8")
        rulings.write_text("", encoding="utf8")
        build_card_database(source, rulings, target)
        db = CardDatabase(target)
        self.addCleanup(db.close)
        return db

    def test_noncard_and_translation(self):
        db = self.catalog(
            dict(name="Placeholder", layout="front_card", type_line="Creature"),
            dict(name="Marker", layout="token", type_line="Token Creature"),
            dict(name="Traveler", printed_name="Voyageur", printed_text="Old",
                 oracle_text="Flying", type_line="Creature"),
        )
        for invalid in ("Placeholder", "Marker", "Voyageur"):
            self.assertEqual(db.search_card_names(invalid), [])
            with self.assertRaises(ValueError):
                resolve_entry_card_name(db, invalid, nonland=False)
        self.assertEqual(resolve_entry_card_name(db, "Traveler", nonland=True), "Traveler")
        self.assertEqual(db.lookup("Traveler").oracle_text, "Flying")

    def test_face_filters(self):
        rows = [dict(name="Union", layout="meld", type_line="Creature")]
        for layout, kind in (("flip", "Legendary Creature"), ("adventure", "Instant — Adventure"),
                             ("adventure", "Sorcery — Omen"), ("prepare", "Instant")):
            index = len(rows)
            rows.append(dict(name=f"First{index} // Second{index}", layout=layout,
                             card_faces=[dict(name=f"First{index}", type_line="Creature"),
                                         dict(name=f"Second{index}", type_line=kind)]))
        db = self.catalog(*rows)
        for name, trait in (("Union", "creature"), ("Second1", "legendary"),
                            ("Second2", "instant"), ("Second3", "sorcery"), ("Second4", "instant")):
            self.assertEqual(resolve_entry_card_name(db, name, nonland=True,
                                                     required_types=(trait,)), name)
            with self.assertRaises(ValueError):
                resolve_entry_card_name(db, name, nonland=False, required_types=("land",))
        with self.assertRaises(KeyError):
            db.lookup(rows[1]["name"], nameable_only=True)

    def test_reviewed_names(self):
        oid, canonical, spelling = next(iter(english_printing_aliases().values()))
        db = self.catalog(dict(oracle_id=oid, name=canonical, type_line="Creature"))
        chosen = resolve_entry_card_name(db, spelling, nonland=True)
        self.assertEqual(chosen, canonical)
        names = library_card_rules_names(db.lookup(canonical))
        self.assertTrue(same_rules_name(names, ("Other", spelling)))
        self.assertFalse(different_rules_names(names, ("Other", spelling)))
        self.assertTrue(different_rules_names(names, ("Other",)))
        self.assertFalse(same_rules_name(names, ("Other", spelling), ("Other",)))
        self.assertFalse(different_rules_names(names, ()))
