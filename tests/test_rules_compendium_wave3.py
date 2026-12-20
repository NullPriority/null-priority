"""Wave 3 rules compendium verification: 100-123, 200-205, 800, 806 definitions and variant exclusions."""

from pathlib import Path
import unittest

from scripts.nightly_rules import applicability, read
from scripts.update_rules_derived import profile_applicability


WAVE3_OUTSIDE_IDS = (
    "100.6a", "100.6b", "100.7",
    "109.2d", "205.3n", "205.4h",
    "800.3", "800.4n", "800.4p",
)

WAVE3_RETAINED_IN_SCOPE_IDS = (
    "100.2d", "100.4", "102.4", "107.17", "107.17a",
    "123.1", "123.2", "123.2a", "123.4", "123.9",
    "205.2a", "205.3g", "205.3r", "800.4a", "800.6", "800.7",
    "802.2a", "802.4", "806.1", "806.2b",
)


class RulesCompendiumWave3Tests(unittest.TestCase):
    def test_wave3_outside_exclusions_are_signed_and_clean(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        source = read(root / "platform/profile-reviews.json")
        generated = read(root / "rules/profile-applicability.json")
        self.assertEqual(profile_applicability(source, index), generated)

        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}
        expected = set(WAVE3_OUTSIDE_IDS)
        self.assertEqual(9, len(expected))
        for key in expected:
            with self.subTest(rule=key):
                row = entries[key]
                self.assertEqual("outside", row["scope"])
                self.assertEqual("never", row["predicate"])
                self.assertEqual([], row["capabilities"])
                self.assertEqual([], row["dependencies"])

        selection = {**generated, "entries": [entries[key] for key in sorted(expected)]}
        audit = applicability(rules, selection, {}, index["source_sha256"])
        self.assertEqual(9, audit["reviewed"])
        self.assertEqual(expected, set(rules) - set(audit["gaps"]))

        for key in WAVE3_RETAINED_IN_SCOPE_IDS:
            with self.subTest(retained=key):
                self.assertNotEqual("outside", entries.get(key, {}).get("scope"), key)

    def test_wave3_definitions_and_headings_are_pinned_and_traceable(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        review = read(root / "rules/conformance-reviews/cr-wave3-100-205-800-806-definitions.json")
        cases_doc = read(root / "rules/conformance-cases.json")

        self.assertEqual(index["source_sha256"], review["source_sha256"])
        rules = {row["rule_id"]: row for row in index["rules"]}
        cases = {row["rule_id"]: row for row in cases_doc["cases"]}
        self.assertEqual(54, len(review["cases"]))

        for row in review["cases"]:
            rid = row["rule_id"]
            with self.subTest(rule=rid):
                self.assertEqual(rules[rid]["text_sha256"], row["rule_text_sha256"])
                self.assertEqual("definition_only", row["classification"])
                self.assertEqual("definition_only", row["status"])
                self.assertEqual("static_traceability", row["assertion_kind"])
                self.assertEqual([], row["blockers"])
                self.assertEqual([], row["required_scenarios"])
                self.assertEqual([], row["covered_scenarios"])
                self.assertTrue(row["reviewed"])
                self.assertEqual("definition_only", cases[rid]["status"])
                self.assertEqual(rules[rid]["text_sha256"], cases[rid]["rule_text_sha256"])

    def test_wave3_outside_exclusion_mutations_fail_closed(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        generated = read(root / "rules/profile-applicability.json")
        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}

        for key in ("100.7", "205.3n", "205.4h", "800.4n", "800.4p"):
            for mutation in (
                {"predicate": "always"},
                {"capabilities": ["probe"]},
                {"dependencies": ["903.3"]},
                {"review": None},
                {"rationale": "edited without re-review"},
            ):
                with self.subTest(rule=key, mutation=mutation):
                    mutated = {**entries[key], **mutation}
                    audit = applicability(
                        rules, {**generated, "entries": [mutated]}, {}, index["source_sha256"],
                    )
                    self.assertEqual(0, audit["reviewed"])


if __name__ == "__main__":
    unittest.main()
