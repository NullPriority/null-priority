from hashlib import sha256
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.carddb import CardDatabase, build_card_database
from quorune.carddb_characteristics import base_card_characteristics, public_exile_rules_names
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card


class OracleSourceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "catalog.sqlite3"
        self.oracle = self.path.with_name("oracle.jsonl")
        self.rulings = self.path.with_name("rulings.jsonl")
        self.rulings.write_bytes(b"")
        self.row = dict(oracle_id="fixture:wording", name="Revised", type_line="Sorcery",
                        mana_cost="{U}", cmc=1, oracle_text="Draw a card.",
                        printed_text="Discard a card.")

    def build(self):
        data = json.dumps(self.row).encode()
        self.oracle.write_bytes(data)
        pin = sha256(data).hexdigest()
        build_card_database(self.oracle, self.rulings, self.path, include_raw=True,
                            expected_oracle_sha256=pin)
        return pin

    def test_current_text_compiles_and_stale_version_is_rejected(self):
        pin = self.build()
        with CardDatabase(self.path, expected_oracle_sha256=pin) as db:
            record = db.by_oracle_id(self.row["oracle_id"])
            card = CardInstance("1", "r", record.oracle_id, record.name, "A", "A", "hand")
            self.assertEqual(record.raw["printed_text"], "Discard a card.")
            self.assertEqual(base_card_characteristics(card, record)["executable_oracle_text"],
                             "Draw a card.")
            ir = compile_oracle_card(record)
            self.assertEqual(ir.faces[0].oracle_text, "Draw a card.")
            self.assertTrue(ir.faces[0].nodes)
            self.assertNotIn("Discard a card.", repr(ir.faces[0].nodes))
        for bad in ("", pin[:63], "a" * 64, pin.upper()):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                with CardDatabase(self.path, expected_oracle_sha256=bad) as db:
                    db.by_oracle_id(self.row["oracle_id"])
        self.oracle.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            build_card_database(self.oracle, self.rulings, self.path, overwrite=True,
                                expected_oracle_sha256=pin)
        with CardDatabase(self.path, expected_oracle_sha256=pin) as db:
            self.assertEqual(db.by_oracle_id(record.oracle_id).oracle_text, "Draw a card.")

    def test_pinned_catalog_rejects_partial_import(self):
        pin = self.build()
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("DELETE FROM cards")
            connection.commit()
        finally:
            connection.close()
        with CardDatabase(self.path, expected_oracle_sha256=pin) as db:
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                db.by_oracle_id(self.row["oracle_id"])

    def test_face_specific_text_and_hidden_exile(self):
        self.row.update(layout="modal_dfc", name="Front // Back", card_faces=[
            dict(name="Front", type_line="Sorcery", oracle_text="Draw a card.",
                 printed_text="Discard a card."),
            dict(name="Back", type_line="Land", oracle_text="{T}: Add {U}.",
                 printed_text="{T}: Add {B}."),
        ])
        pin = self.build()
        with CardDatabase(self.path, expected_oracle_sha256=pin) as db:
            record = db.by_oracle_id(self.row["oracle_id"])
            self.assertEqual([face.oracle_text for face in compile_oracle_card(record).faces],
                             ["Draw a card.", "{T}: Add {U}."])
            self.assertNotIn("Back", repr(record.presentation_face(0)))
            card = CardInstance("2", "m", record.oracle_id, record.name, "A", "A", "exile",
                                face_down=True)
            self.assertEqual(public_exile_rules_names(card, record), ())

    def test_custom_object_keeps_explicit_execution_text(self):
        card = CardInstance("3", "t", "custom", "Token", "A", "A", "battlefield",
                            is_token=True, annotations={"token_characteristics": {
                                "display_text": "Reminder", "oracle_text": "Flying"}})
        values = base_card_characteristics(card, None)
        self.assertEqual(values["oracle_text"], "Reminder")
        self.assertEqual(values["executable_oracle_text"], "Flying")
