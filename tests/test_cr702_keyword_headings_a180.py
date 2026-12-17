"""Static traceability only. These checks do not establish any keyword behavior."""

import hashlib
import json
import unittest

from common import ROOT


class KeywordHeadingTests(unittest.TestCase):
    def test_pinned_names_and_complete_direct_children(self):
        headings = {
            "702.17": ("Reach", "abc"),
            "702.19": ("Trample", "abcdefg"),
            "702.20": ("Vigilance", "abc"),
            "702.22": ("Banding", "abcdefghijkm"),
            "702.23": ("Rampage", "abc"),
            "702.26": ("Phasing", "abcdefghijkmnp"),
        }
        rows = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))["rules"]
        for heading, (name, suffixes) in headings.items():
            with self.subTest(keyword=name):
                root, = (row for row in rows if row["rule_id"] == heading)
                self.assertEqual("702", root["parent_rule_id"])
                self.assertEqual(name, root["heading"])
                self.assertEqual(hashlib.sha256(name.encode("utf-8")).hexdigest(), root["text_sha256"])
                children = [row for row in rows if row["parent_rule_id"] == heading]
                self.assertCountEqual([heading + suffix for suffix in suffixes],
                                      [row["rule_id"] for row in children])
                for row in [root, *children]:
                    self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                                     row["source_sha256"])
                    self.assertEqual({"id": "702", "title": "Keyword Abilities"}, row["section"])
