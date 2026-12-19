"""Wave 6 rules compendium verification: final 41 rules (206-209, 213, 506, 508)."""

from pathlib import Path
import unittest

from scripts.nightly_rules import read


class RulesCompendiumWave6Tests(unittest.TestCase):
    def test_wave6_final_41_are_pinned_and_closed(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        generated = read(root / "rules/profile-applicability.json")
        review = read(root / "rules/conformance-reviews/cr-wave6-final-41.json")
        cases_doc = read(root / "rules/conformance-cases.json")

        self.assertEqual(index["source_sha256"], review["source_sha256"])
        self.assertEqual(41, len(review["cases"]))
        rules = {row["rule_id"]: row for row in index["rules"]}
        outside = {row["rule_id"] for row in generated["entries"] if row["scope"] == "outside"}
        cases = {row["rule_id"]: row for row in cases_doc["cases"]}

        for row in review["cases"]:
            rid = row["rule_id"]
            with self.subTest(rule=rid):
                self.assertEqual(rules[rid]["text_sha256"], row["rule_text_sha256"])
                self.assertTrue(row["reviewed"])
                self.assertEqual(row["status"], cases[rid]["status"])

        remaining = [
            rid for rid, row in rules.items()
            if row["section"]["id"] in ("206", "207", "208", "209", "213", "506", "508")
            and rid not in outside
            and cases[rid]["status"] == "unreviewed"
        ]
        self.assertEqual([], remaining)


if __name__ == "__main__":
    unittest.main()
