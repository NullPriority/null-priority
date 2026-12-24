import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from quorune.carddb import (CardDatabase, ExpansionSymbolReview, PrintingReference,
                            build_card_database, file_sha256)
from quorune.deck import _construction_issue


class CatalogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, rulings, self.db = (Path(folder.name) / name for name in ("cards", "rules", "db"))
        self.source.write_text(json.dumps(dict(name="Bird", oracle_id="bird", type_line="Creature",
                                               oracle_text="Flying", printed_text="Haste")) + "\n")
        rulings.write_bytes(b"")
        build_card_database(self.source, rulings, self.db)
        with CardDatabase(self.db) as db:
            self.card = db.by_oracle_id("bird")

    def test_pin(self):
        with patch.dict(os.environ, QUORUNE_PINNED_CARD_DB=str(self.db),
                        QUORUNE_PINNED_ORACLE_SHA256=file_sha256(self.source)):
            with CardDatabase(self.db) as db:
                self.assertEqual("Flying", db.by_oracle_id("bird").oracle_text)
            os.environ["QUORUNE_PINNED_ORACLE_SHA256"] = "0" * 64
            with CardDatabase(self.db) as db, self.assertRaises(ValueError):
                db.by_oracle_id("bird")
            with self.assertRaises(ValueError):
                CardDatabase(self.db, expected_oracle_sha256=file_sha256(self.source))
            with self.assertRaises(ValueError):
                build_card_database(self.source, self.db.with_name("rules"), self.db, overwrite=True)
            self.assertTrue(self.db.exists())

    def test_repair281_catalog_CatalogTests_variant(self):
        self.assertIsNone(_construction_issue(self.card))
        for layout in ("plane", "phenomenon"):
            row = replace(self.card, layout=layout)
            self.assertTrue(_construction_issue(row))
            self.assertIsNone(_construction_issue(row, supplemental=True))

    def test_repair281_catalog_CatalogTests_copy(self):
        from test_event_spell_copy import EventSpellCopyNativeTests as Fixture
        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        self.addCleanup(fixture.doCleanups)
        game = fixture.session(707281)
        card = fixture.add(game.engine, "Grizzly Bears")
        card.annotations["copy_overrides"] = dict(name="Bear", type_line="Creature",
                                                  printing_watermark="old", expansion_symbol_color="gold")
        for capture in (game.engine._copyable_characteristics, game.engine._spell_copy_characteristics):
            values = capture(card)
            self.assertEqual("Bear", values["name"])
            self.assertNotIn("printing_watermark", values)
            self.assertNotIn("expansion_symbol_color", values)
        self.assertIn("printing_watermark", card.annotations["copy_overrides"])

    def test_repair281_catalog_CatalogTests_symbol(self):
        for edition, lang, line, early, core, color in (
            ("5ed", "en", "Creature", True, True, "absent"),
            ("5ed", "zhs", "Creature", True, True, "black"),
            ("tsb", "en", "Creature", False, False, "purple"),
            ("exo", "en", "Creature", False, False, "gold"),
            ("test", "en", "Basic Land", False, False, "white"),
        ):
            raw = dict(set=edition, lang=lang, type_line=line, rarity="rare", id="p", oracle_id="bird")
            data = json.dumps(raw).encode()
            row = replace(self.card, raw=raw, type_line=line)
            ref = PrintingReference("p", "bird", hashlib.sha256(data).hexdigest(),
                                    ExpansionSymbolReview(color, early, core))
            ref.verify(row, data)
            with self.assertRaises(ValueError):
                replace(ref, symbol=replace(ref.symbol, color="silver")).verify(row, data)
