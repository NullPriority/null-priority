import json
import unittest
from pathlib import Path


class RulesCorpusTests(unittest.TestCase):

    def _check_pinned_parent(self, key, parent, children, start, length, text_hash):
        root = Path(__file__).resolve().parents[1] / "rules"
        pin = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
        index = json.loads((root / "rule-index.json").read_text(encoding="utf-8"))
        self.assertEqual(pin, index["source_sha256"])
        record, = (row for row in index["rules"] if row["rule_id"] == key)
        self.assertEqual(pin, record["source_sha256"])
        self.assertEqual("2026-11-06", record["effective_date"])
        self.assertEqual(text_hash, record["text_sha256"])
        self.assertEqual(length, record["text_length"])
        self.assertEqual({"start_line": start, "end_line": start + 1}, record["source_span"])
        self.assertEqual(parent, record["parent_rule_id"])
        self.assertEqual([parent] if parent else [], record["dependency_ids"])
        direct = [row for row in index["rules"] if row["parent_rule_id"] == key]
        self.assertCountEqual(children, [r["rule_id"] for r in direct])
        for child in direct:
            self.assertIn(key, child["dependency_ids"])
            self.assertEqual(record["section"], child["section"])

    def test_pinned_card_types_heading(self):
        self._check_pinned_parent(
            "205.2", "205", ["205.2a", "205.2b", "205.2c"], 1409, 10,
            "17136b4ad4d850e05b53f64d53f402466d6d3c49fcdfeb81018831456bed1060",
        )
