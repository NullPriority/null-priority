import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase, build_card_database, file_sha256
from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousOperation, Layer,
    OracleNameIndex, evaluate_continuous_effects,
)
from quorune.model import CardInstance


class Layers(unittest.TestCase):
    def test_catalog_planar_names(self):
        import hashlib
        from quorune.characteristic_evaluation import type_parts

        rows = [
            ("0313f39f-e6af-497a-8f7a-500cd43cbd4d", "Pizza Parlor", "Plane \u2014 New York"),
            ("04491781-0e6a-4a30-a69f-db226702adfc", "The Windy City", "Plane \u2014 Chicago"),
            ("three", "Split", "Artifact \u2014 Equipment // Creature \u2013 Elf"),
            ("four", "Hero", "Legendary Creature - Human"),
        ]
        index = OracleNameIndex(rows)
        self.assertEqual(index.names, ("Split",))
        wire = json.dumps({i: [n, line] for i, n, line in rows},
                          sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(index.digest, hashlib.sha256(wire).hexdigest())
        with self.assertRaisesRegex(ValueError, "recognized planar subtype"):
            type_parts("Plane \u2014 Unlisted Test Plane")

    def test_repair287_layers_Layers_catalog(self):
        rows = [("one", "Absent", "Creature"), ("two", "Hero", "Legendary Creature"),
                ("three", "Stone", "Artifact")]
        with TemporaryDirectory() as folder:
            src, rulings, path = (Path(folder) / f for f in ("cards.jsonl", "r.jsonl", "c.db"))
            src.write_text("".join(json.dumps(dict(oracle_id=i, name=n, type_line=k,
                                                   layout="normal")) + "\n" for i, n, k in rows),
                           encoding="utf8")
            rulings.write_text("", encoding="utf8")
            pin = file_sha256(src)
            build_card_database(src, rulings, path, expected_oracle_sha256=pin)
            host = CharacteristicEvaluationHostMixin()
            host.state = SimpleNamespace(active_player="P")
            card = CardInstance("a", "A", "oa", "Maker", "P", "P", "battlefield")
            base = dict(name="Maker", type_line="Creature", oracle_text="")

            def project(index):
                op = ContinuousOperation("add_oracle_names", index.digest)
                effect = ContinuousEffect("kit", "source", Layer.TEXT, "3", 1, (op,))
                return host._apply_layered_characteristic_annotations(
                    card, base, runtime_effects=[effect], maximum_layer=Layer.TEXT)

            index = OracleNameIndex(rows)
            with CardDatabase(path, expected_oracle_sha256=pin) as host.card_db:
                self.assertEqual(project(index)["additional_rules_names"], ["Absent"])
                with self.assertRaises(ValueError):
                    project(OracleNameIndex(rows[:1]))
                conn = host.card_db.connection
                conn.execute("DELETE FROM cards WHERE oracle_id='three'")
                conn.commit()
                with self.assertRaises(ValueError):
                    project(index)

    def test_catalog_versions_and_meld(self):
        import sqlite3

        parts = [dict(name="Graf Rats", id="one", component="meld_part"),
                 dict(name="Midnight Scavengers", id="two", component="meld_part"),
                 dict(name="Chittering Host", id="three", component="meld_result")]
        with TemporaryDirectory() as folder:
            src, rulings, path = (Path(folder) / f for f in ("cards.jsonl", "r.jsonl", "c.db"))
            rulings.write_text("", encoding="utf8")
            src.write_text("".join(json.dumps(dict(oracle_id=p["name"], name=p["name"], id="alt-" + p["id"],
                                                   type_line="Creature", layout="meld",
                                                   all_parts=parts)) + "\n" for p in parts),
                           encoding="utf8")
            pin = file_sha256(src)
            build_card_database(src, rulings, path, expected_oracle_sha256=pin, include_raw=True)
            read = OracleNameIndex.from_catalog
            with CardDatabase(path, expected_oracle_sha256=pin) as db:
                first = read(db)
                self.assertEqual(first.names, ("Graf Rats", "Midnight Scavengers"))
                self.assertIs(first, read(db))
                db.close()
                reopened = read(db)
                self.assertIsNot(first, reopened)
                self.assertEqual(first, reopened)
                writer = sqlite3.connect(path)
                try:
                    writer.execute("CREATE TABLE unrelated (id INTEGER)")
                    writer.commit()
                finally:
                    writer.close()
                refreshed = read(db)
                self.assertIsNot(reopened, refreshed)
                self.assertEqual(first, refreshed)
                self.assertIs(refreshed, read(db))
            compact = Path(folder) / "compact.db"
            build_card_database(src, rulings, compact, expected_oracle_sha256=pin)
            with CardDatabase(compact, expected_oracle_sha256=pin) as db:
                self.assertEqual(first, read(db))

            for index, bad in enumerate((
                [],
                parts + [parts[0]],
                [dict(parts[0], component="meld_result"), parts[1],
                 dict(parts[2], component="meld_part")],
                [parts[0], dict(parts[1], id="alt-one"), parts[2]],
            )):
                rows = [json.loads(line) for line in src.read_text(encoding="utf8").splitlines()]
                rows[0]["all_parts"] = bad
                src.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
                pin = file_sha256(src)
                for raw in (False, True):
                    with self.subTest(case=index, raw=raw):
                        target = Path(folder) / f"bad-{index}-{raw}.db"
                        build_card_database(src, rulings, target, expected_oracle_sha256=pin, include_raw=raw)
                        with CardDatabase(target, expected_oracle_sha256=pin) as db:
                            with self.assertRaisesRegex(ValueError, "meld"):
                                read(db)

    def test_title(self):
        for line in ("Create Bob, the Goblin, a Goblin creature token.",
                     "A card named Bob, the Goblin is a Goblin."):
            state = CharacteristicState("Maker", text=line, executable_text=line)
            op = ContinuousOperation("replace_text", {"from": "Goblin", "to": "Elf"})
            effect = ContinuousEffect("change", "source", Layer.TEXT, "3", 1, (op,))
            evaluate_continuous_effects(state, [effect])
            self.assertEqual(state.executable_text, line.replace("a Goblin", "a Elf"))
