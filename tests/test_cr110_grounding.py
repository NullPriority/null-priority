import json
import unittest

from common import ROOT


class PermanentGroundingTests(unittest.TestCase):
    def test_permanent_heading_and_entry_parentage(self):
        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        expected = {
            "110": (None, "af062f555431e4d98bea8e8f59dd8a642389fbe3318d82f686e46f0db6f9a030"),
            "110.1": ("110", "45855a4a6fe23dbb5c4a1549c3f9f19563dec5b3a06c4abe2324069ae84c8c3c"),
            "110.2": ("110", "594b044a02873fda1f46a3648753d1a766c13b191fc0b3b340b0137aec8029af"),
            "110.2a": ("110.2", "24c7fca628937b9410c00c816733f9a2486ebd138a06cf9272d37aa5912677c0"),
            "110.2b": ("110.2", "f4ebd6dd529285046b40eac92f12122533e98da94d4faf32a39a17748b7f4ad1"),
        }
        rows = [row for row in index["rules"] if row["rule_id"] in expected]
        self.assertCountEqual(expected.keys(), [row["rule_id"] for row in rows])
        for row in rows:
            self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                             row["source_sha256"])
            self.assertEqual({"id": "110", "title": "Permanents"}, row["section"])
            self.assertEqual(expected[row["rule_id"]],
                             (row["parent_rule_id"], row["text_sha256"]))
