import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.carddb import CardDatabase, _catalog_mana_value, build_card_database, file_sha256
from quorune.errors import GameRuleError


class ImportedManaValueTests(unittest.TestCase):
    def test_bulk_missing_total_and_explicit_zero(self):
        cases = [
            (dict(mana_cost="{X}{X}{2/W}{G/P}{HW}"), 3.5),
            (dict(mana_cost="{3}{U}", cmc=None), 4),
            (dict(mana_cost="{3}{U}", cmc=0), 0),
            (dict(cmc=7), 7),
            (dict(mana_cost=""), 0),
            ({}, 0),
        ]
        with TemporaryDirectory() as root:
            source, rulings, db = (Path(root) / n for n in ("cards", "rulings", "db"))
            rows = [dict(row, name=f"Single {i}", oracle_id=f"id{i}", colors=[])
                    for i, (row, _) in enumerate(cases)]
            source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
            rulings.write_text("", encoding="utf8")
            digest = file_sha256(source)
            build_card_database(source, rulings, db, expected_oracle_sha256=digest)
            for _ in range(2):
                with CardDatabase(db, expected_oracle_sha256=digest) as catalog:
                    for i, (_, expected) in enumerate(cases):
                        self.assertEqual(expected, catalog.by_oracle_id(f"id{i}").mana_value)

    def test_untrusted_cost_is_not_a_zero_value(self):
        for cost in ("{U} trailing", False, [], "{W} // {U}"):
            with self.subTest(cost=cost), self.assertRaises(GameRuleError):
                _catalog_mana_value({"mana_cost": cost}, has_faces=False)
        combined = {"mana_cost": "{W} // {U}", "cmc": 2}
        self.assertEqual(2, _catalog_mana_value(combined, has_faces=True))
