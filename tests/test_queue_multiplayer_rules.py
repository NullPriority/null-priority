"""Pinned section structure and profile controls, never variant gameplay."""
from hashlib import sha256
from pathlib import Path
from unittest import TestCase

from scripts.nightly_rules import applicability, indexed, read
from scripts.update_rules_derived import profile_applicability


ROOT = Path(__file__).resolve().parents[1]


class MultiplayerSections(TestCase):
    def check_section(self, key, title, start, suffixes):
        from test_rules_corpus import RulesCorpusTests

        records = read(ROOT / "rules/rule-index.json")["rules"]
        section = {"id": key, "title": title}
        members = [row for row in records if row["section"]["id"] == key]
        expected = [f"{key}.{suffix}" for suffix in suffixes.split()]
        self.assertCountEqual([key, *expected], [row["rule_id"] for row in members])
        for row in members:
            self.assertEqual(section, row["section"])
            name = row["rule_id"]
            if name == key:
                self.assertEqual(title, row["heading"])
            else:
                parent = name[:-1] if name[-1].isalpha() else key
                self.assertEqual(parent, row["parent_rule_id"])
                self.assertIn(parent, row["dependency_ids"])
        children = [name for name in expected if name[-1].isdigit()]
        digest = sha256(title.encode("utf-8")).hexdigest()
        RulesCorpusTests._check_pinned_parent(self, key, None, children, start, len(title), digest)
        with self.assertRaises(AssertionError):
            RulesCorpusTests._check_pinned_parent(
                self, key, None, children[:-1], start, len(title), digest,
            )

    def test_attack_direction(self):
        self.check_section("803", "Attack Left and Attack Right Options", 6603, "1 1a 1b")

    def test_deploy_creatures(self):
        self.check_section("804", "Deploy Creatures Option", 6611, "1 2")

    def test_team_vs_team(self):
        self.check_section("808", "Team vs. Team Variant", 6727, "1 2 3 3a 3b 4 5")

    def test_alternating_teams(self):
        self.check_section("811", "Alternating Teams Variant", 6840, "1 2 2a 2b 2c 3 4 5")

    def test_emperor_absent_and_unsigned_scope_remain_unverified(self):
        EMPEROR = ("809", "809.1", "809.2", "809.3", "809.3a", "809.3b", "809.3c",
                   "809.4", "809.5", "809.5a", "809.5b", "809.5c", "809.6", "809.6a", "809.7")

        index = read(ROOT / "rules/rule-index.json")
        rules = indexed(index["rules"], "rule_id")
        profile = profile_applicability(read(ROOT / "platform/profile-reviews.json"), index)
        rows = indexed(profile["entries"], "rule_id")
        # Isolate this family so approval of unrelated variants cannot affect counts.
        entries = [rows[key] for key in EMPEROR if key in rows]
        result = applicability(rules, {**profile, "entries": entries}, {}, index["source_sha256"])
        for key in EMPEROR:
            with self.subTest(rule=key):
                if key not in rows:
                    self.assertIn("scope_unknown", result["gaps"][key])
                elif rows[key]["review"] is None:
                    self.assertIn("independent_review_required", result["gaps"][key])
                else:
                    self.assertNotIn(key, result["gaps"])
