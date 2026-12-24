"""Pin the three card form sections separately from engine behavior."""

from hashlib import sha256
import json
import unittest

from common import ROOT


class InsetSectionTests(unittest.TestCase):
    def test_distinct_section_titles_spans_and_exact_child_inventory(self):
        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        pin = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
        self.assertEqual(pin, index["source_sha256"])
        for section, title, line, clauses in (
            ("719", "Prototype Cards", 6112, "1 2 2a 3 3a 3b 3c 3d 4 5"),
            ("721", "Omen Cards", 6148, "1 2 2a 2b 2c 3 3a 3b 3c 3d 4 5"),
            ("722", "Station Cards", 6174, "1 2 2a 2b 2c 3 4"),
        ):
            with self.subTest(section=section):
                rows = [r for r in index["rules"] if (r.get("section") or {}).get("id") == section]
                self.assertEqual(
                    [section, *(section + "." + clause for clause in clauses.split())],
                    [r["rule_id"] for r in rows],
                )
                heading = rows[0]
                self.assertEqual(title, heading["heading"])
                self.assertEqual({"start_line": line, "end_line": line + 1}, heading["source_span"])
                self.assertEqual(sha256(title.encode()).hexdigest(), heading["text_sha256"])
                self.assertEqual([], heading["dependency_ids"])
                self.assertIsNone(heading["parent_rule_id"])
                for row in rows:
                    self.assertEqual(pin, row["source_sha256"])
                    self.assertEqual({"id": section, "title": title}, row["section"])
                for row in rows[1:]:
                    key = row["rule_id"]
                    parent = key[:-1] if key[-1].isalpha() else section
                    self.assertEqual(parent, row["parent_rule_id"])
                    self.assertIn(parent, row["dependency_ids"])
