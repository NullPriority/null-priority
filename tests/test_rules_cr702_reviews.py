"""Static traceability checks for CR 702 definition-only review entries.

These checks verify pinned rule-index metadata, text hashes, parent/section
membership, and heading integrity. They do not claim behavioral engine coverage
for any child or sibling rule.
"""

from __future__ import annotations

import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA256 = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
EFFECTIVE_DATE = "2026-11-06"
DEFINITIONS_FILE = ROOT / "rules" / "conformance-reviews" / "cr-702-unreviewed-definitions.json"
RULE_INDEX_FILE = ROOT / "rules" / "rule-index.json"
RULES_SECTION = {"id": "702", "title": "Keyword Abilities"}


class Cr702DefinitionTraceabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.document = json.loads(DEFINITIONS_FILE.read_text(encoding="utf-8"))
        rule_index = json.loads(RULE_INDEX_FILE.read_text(encoding="utf-8"))
        cls.rules_by_id = {row["rule_id"]: row for row in rule_index["rules"]}
        cls.index_source_sha256 = rule_index["source_sha256"]

    def test_definition_review_header_matches_pinned_snapshot(self) -> None:
        self.assertEqual(1, self.document["schema_version"])
        self.assertEqual(EFFECTIVE_DATE, self.document["effective_date"])
        self.assertEqual(SOURCE_SHA256, self.document["source_sha256"])
        self.assertEqual(SOURCE_SHA256, self.index_source_sha256)

    def test_definition_only_entries_trace_pinned_cr702_rules(self) -> None:
        cases = self.document["cases"]
        self.assertTrue(cases)
        seen: set[str] = set()
        for case in cases:
            rule_id = case["rule_id"]
            with self.subTest(rule_id=rule_id):
                self.assertNotIn(rule_id, seen)
                seen.add(rule_id)
                self.assertEqual("definition_only", case["classification"])
                self.assertEqual("definition_only", case["status"])
                self.assertEqual("static_traceability", case["assertion_kind"])
                self.assertTrue(case["reviewed"])
                self.assertEqual([], case["blockers"])

                row = self.rules_by_id[rule_id]
                self.assertEqual(SOURCE_SHA256, row["source_sha256"])
                self.assertEqual(case["rule_text_sha256"], row["text_sha256"])
                self.assertEqual(RULES_SECTION, row["section"])
                if re.fullmatch(r"702\.\d+", rule_id) and row.get("heading"):
                    self.assertEqual("702", row["parent_rule_id"])
                    self.assertEqual(
                        hashlib.sha256(row["heading"].encode("utf-8")).hexdigest(),
                        row["text_sha256"],
                    )
