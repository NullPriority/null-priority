import json
from pathlib import Path
import unittest


def check_heading(self: unittest.TestCase, key: str, suffixes: str, line: int, length: int, digest: str):
    index = json.loads((Path(__file__).resolve().parents[1] / "rules" /
                        "rule-index.json").read_text(encoding="utf-8"))
    pin = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
    self.assertEqual(pin, index["source_sha256"])
    row, = (r for r in index["rules"] if r["rule_id"] == key)
    self.assertEqual(pin, row["source_sha256"])
    self.assertEqual(key.split(".")[0], row["parent_rule_id"])
    self.assertEqual([key.split(".")[0]], row["dependency_ids"])
    self.assertEqual({"start_line": line, "end_line": line + 1}, row["source_span"])
    self.assertEqual(digest, row["text_sha256"])
    self.assertEqual(length, row["text_length"])
    children = [r for r in index["rules"] if r["parent_rule_id"] == key]
    self.assertCountEqual([key + letter for letter in suffixes],
                          [r["rule_id"] for r in children])
    for child in children:
        self.assertIn(key, child["dependency_ids"])
        self.assertEqual(row["section"], child["section"])
