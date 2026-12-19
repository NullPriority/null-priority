"""Wave 1 rules compendium scope verification for standalone Commander exclusions."""

from pathlib import Path
import unittest

from scripts.nightly_rules import applicability, read
from scripts.update_rules_derived import profile_applicability


EXCLUDED_SECTIONS = {
    "311": "Planes",
    "312": "Phenomena",
    "313": "Vanguards",
    "314": "Schemes",
    "315": "Conspiracies",
    "801": "Limited Range of Influence Option",
    "803": "Attack Left and Attack Right Options",
    "804": "Deploy Creatures Option",
    "805": "Shared Team Turns Option",
    "807": "Grand Melee Variant",
    "808": "Team vs. Team Variant",
    "809": "Emperor Variant",
    "810": "Two-Headed Giant Variant",
    "811": "Alternating Teams Variant",
}
RETAINED_SECTIONS = ("802", "806")
RETAINED_800_EXCLUDED_SUBRULES = frozenset({"800.3", "800.4n", "800.4p"})  # tournament, ante, Planechase
RETAINED_903_EXCLUDED_SUBTREES = ("903.12", "903.13")  # Brawl & Commander Draft (pre-existing)


class RulesCompendiumWave1Tests(unittest.TestCase):
    def test_wave1_standalone_commander_outside_sections_are_signed_and_clean(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        source = read(root / "platform/profile-reviews.json")
        generated = read(root / "rules/profile-applicability.json")
        self.assertEqual(profile_applicability(source, index), generated)

        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}
        expected = {key for key, row in rules.items() if row["section"]["id"] in EXCLUDED_SECTIONS}
        self.assertEqual(185, len(expected))
        for sid, title in EXCLUDED_SECTIONS.items():
            self.assertEqual(title, rules[sid]["heading"])
        for key in expected:
            with self.subTest(rule=key):
                row = entries[key]
                self.assertEqual("outside", row["scope"])
                self.assertEqual("never", row["predicate"])
                self.assertEqual([], row["capabilities"])
                self.assertEqual([], row["dependencies"])

        selection = {**generated, "entries": [entries[key] for key in sorted(expected)]}
        audit = applicability(rules, selection, {}, index["source_sha256"])
        self.assertEqual(185, audit["reviewed"])
        self.assertEqual(expected, set(rules) - set(audit["gaps"]))

        for sid in RETAINED_SECTIONS:
            for key, row in rules.items():
                if row["section"]["id"] == sid:
                    self.assertNotEqual("outside", entries.get(key, {}).get("scope"), key)
        for key, row in rules.items():
            if row["section"]["id"] == "800" and key not in RETAINED_800_EXCLUDED_SUBRULES:
                self.assertNotEqual("outside", entries.get(key, {}).get("scope"), key)
        for key, row in rules.items():
            if row["section"]["id"] == "903" and not any(
                key == prefix or key.startswith(prefix) and key[len(prefix):len(prefix) + 1].isalpha()
                for prefix in RETAINED_903_EXCLUDED_SUBTREES
            ):
                self.assertNotEqual("outside", entries.get(key, {}).get("scope"), key)

    def test_wave1_outside_exclusion_mutations_fail_closed(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        generated = read(root / "rules/profile-applicability.json")
        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}

        for key in ("311.1", "801.1", "803.1", "804.1", "805.1", "809.1", "810.1"):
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
