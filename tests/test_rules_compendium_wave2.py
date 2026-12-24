"""Wave 2 rules compendium verification: scattered variant/ante outside exclusions and 100-205/900 definitions."""

from pathlib import Path
import unittest

from scripts.nightly_rules import applicability, read
from scripts.update_rules_derived import profile_applicability


WAVE2_OUTSIDE_IDS = (
    "100.2b", "100.4b", "100.4c", "100.4d", "100.6",
    "102.3",
    "103.1a", "103.1b", "103.2e", "103.4a", "103.4b", "103.4d", "103.4e",
    "103.5a", "103.5d", "103.6c", "103.7", "103.8b",
    "104.2c", "104.2d", "104.3g", "104.3h", "104.3i", "104.3k",
    "104.4d", "104.4e", "104.4f", "104.4g", "104.4h", "104.4i",
    "107.11", "107.12", "108.3a",
    "109.4d", "109.4e", "109.4f", "109.4g",
    "116.2i", "116.2j", "117.6",
    "119.1a", "119.1b", "119.1d", "119.1e", "119.4a",
    "123.2b",
    "207.4", "211", "211.1", "212", "212.1",
    "407.1", "407.2", "407.4",
    "613.7i", "613.7j",
    "701.31", "701.31b", "701.31c", "701.31d",
    "701.32", "701.32a", "701.32b", "701.32c",
    "701.33", "701.33a", "701.33b",
    "702.106", "702.106a", "702.106b", "702.106c", "702.106d", "702.106e", "702.106f",
    "703.4e",
    "704.6a", "704.6b", "704.6e", "704.6f",
    "706.7", "718.2b", "728.7", "730.2b", "730.5b", "733.1c",
)

RETAINED_IN_SCOPE_IDS = (
    "407", "407.3", "100.2d", "100.4", "102.4", "103.2d", "103.5c",
    "104.4b", "111.6", "113.6n", "113.6p", "122.1f", "123.2a",
    "205.2a", "205.3r", "206.4", "300.1", "701.31a", "703.4f", "724.5b",
)


class RulesCompendiumWave2Tests(unittest.TestCase):
    def test_wave2_variant_and_ante_outside_exclusions_are_signed_and_clean(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        source = read(root / "platform/profile-reviews.json")
        generated = read(root / "rules/profile-applicability.json")
        self.assertEqual(profile_applicability(source, index), generated)

        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}
        expected = set(WAVE2_OUTSIDE_IDS)
        self.assertEqual(85, len(expected))
        for key in expected:
            with self.subTest(rule=key):
                row = entries[key]
                self.assertEqual("outside", row["scope"])
                self.assertEqual("never", row["predicate"])
                self.assertEqual([], row["capabilities"])
                self.assertEqual([], row["dependencies"])

        selection = {**generated, "entries": [entries[key] for key in sorted(expected)]}
        audit = applicability(rules, selection, {}, index["source_sha256"])
        self.assertEqual(85, audit["reviewed"])
        self.assertEqual(expected, set(rules) - set(audit["gaps"]))

        for key in RETAINED_IN_SCOPE_IDS:
            with self.subTest(retained=key):
                self.assertNotEqual("outside", entries.get(key, {}).get("scope"), key)

    def test_wave2_headings_and_definitions_are_pinned_and_traceable(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        review = read(root / "rules/conformance-reviews/cr-wave2-100-205-definitions.json")
        cases_doc = read(root / "rules/conformance-cases.json")

        self.assertEqual(index["source_sha256"], review["source_sha256"])
        rules = {row["rule_id"]: row for row in index["rules"]}
        cases = {row["rule_id"]: row for row in cases_doc["cases"]}
        self.assertEqual(39, len(review["cases"]))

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

    def test_wave2_outside_exclusion_mutations_fail_closed(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        generated = read(root / "rules/profile-applicability.json")
        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}

        for key in ("407.1", "100.2b", "104.3h", "116.2i", "701.32a", "702.106a", "704.6a", "733.1c"):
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
