from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from quorune.cli import main
from quorune.rules_corpus import (
    RulesCorpusError,
    _trusted_https_url,
    compare_rule_indexes,
    parse_comprehensive_rules,
    rules_coverage,
    rules_inventory,
    sync_rules_corpus,
    verify_rules_corpus,
)


RULES_FIXTURE = """\
Magic: The Gathering Comprehensive Rules

These rules are effective as of June 19, 2026.

Contents
1. Game Concepts
100. General
7. Additional Rules
701. Keyword Actions
702. Keyword Abilities
Glossary

1. Game Concepts
100. General
100.1. Behavioral source text that must never enter the derived index.
100.1a A dependent subrule used by the parser test.

7. Additional Rules
701. Keyword Actions
701.1. Keyword action introduction.
701.2. Activate
701.2a Activation detail.
702. Keyword Abilities
702.1. Keyword ability introduction.
702.2. Flying
702.2a Flying detail.

Glossary

Activate
A glossary definition. See rule 701.2.

Flying
Another glossary definition. See rule 702.2.

Credits
"""


class RulesCorpusTests(unittest.TestCase):
    def test_profile_derivation_binds_text_and_never_signs_reviews(self):
        from scripts.update_rules_derived import profile_applicability, RulesDerivedError

        index = {"source_sha256": "pin", "rules": [{"rule_id": "1", "text_sha256": "hash"}]}
        row = dict(rule_id="1", scope="outside", predicate="never", rationale="fixture",
                   review=None, dependencies=[], capabilities=[])
        source = dict(profile="commander_review", source_sha256="pin", entries=[row])
        self.assertEqual([{**row, "text_sha256": "hash"}], profile_applicability(source, index)["entries"])
        self.assertNotIn("text_sha256", row)
        for invalid in (dict(source, source_sha256="stale"), dict(source, entries=[row, row]),
                        dict(source, entries=[dict(row, rule_id="2")]),
                        dict(source, entries=[dict(row, text_sha256="forged")]),
                        dict(source, entries=[dict(row, dependencies=["unknown"])])):
            with self.subTest(invalid=invalid), self.assertRaises(RulesDerivedError):
                profile_applicability(invalid, index)

    def test_official_url_normalization_encodes_spaces_without_widening_hosts(self):
        self.assertEqual(
            (
                "https://media.wizards.com/2026/downloads/"
                "MagicCompRules%2020260619.txt"
            ),
            _trusted_https_url(
                "https://media.wizards.com/2026/downloads/"
                "MagicCompRules 20260619.txt"
            ),
        )
        with self.assertRaises(RulesCorpusError):
            _trusted_https_url(
                "https://attacker.invalid/MagicCompRules.txt"
            )

    def test_parse_indexes_ids_hashes_sections_glossary_and_mechanics(self):
        parsed = parse_comprehensive_rules(
            RULES_FIXTURE,
            source_sha256="a" * 64,
        )
        self.assertEqual("2026-06-19", parsed["effective_date"])
        by_id = {
            row["rule_id"]: row for row in parsed["rules"]
        }
        self.assertEqual("100.1", by_id["100.1a"]["parent_rule_id"])
        self.assertEqual(
            {"100", "100.1", "100.1a", "701", "701.1", "701.2",
             "701.2a", "702", "702.1", "702.2", "702.2a"},
            set(by_id),
        )
        self.assertTrue(
            all(row["short_summary"] is None for row in parsed["rules"])
        )
        self.assertTrue(
            all(
                row["coverage_status"] == "unclassified"
                for row in parsed["rules"]
            )
        )
        self.assertEqual(
            {"activate", "flying"},
            {row["term_id"] for row in parsed["glossary"]},
        )
        mechanic_ids = {
            row["mechanic_id"] for row in parsed["mechanics"]
        }
        self.assertIn("activate", mechanic_ids)
        self.assertIn("flying", mechanic_ids)

    def test_parse_keeps_multi_letter_subrules_distinct(self):
        parsed = parse_comprehensive_rules(
            RULES_FIXTURE.replace(
                "100.1a A dependent subrule used by the parser test.",
                "100.1a A dependent subrule used by the parser test.\n"
                "100.1aa A later state-based action subrule.",
            ),
            source_sha256="a" * 64,
        )
        by_id = {row["rule_id"]: row for row in parsed["rules"]}

        self.assertEqual("100.1", by_id["100.1aa"]["parent_rule_id"])
        self.assertNotEqual(
            by_id["100.1a"]["text_sha256"],
            by_id["100.1aa"]["text_sha256"],
        )

    def test_keyword_heading_exclamation_is_indexed_without_subrule_sentences(self):
        parsed=parse_comprehensive_rules(RULES_FIXTURE.replace('702.2. Flying','702.179. Start Your Engines!\n702.179a This is a complete sentence!\n702.2. Flying'),source_sha256='a'*64)
        by_id={r['rule_id']:r for r in parsed['rules']}
        self.assertEqual('Start Your Engines!',by_id['702.179']['heading']);self.assertIsNone(by_id['702.179a']['heading'])
        self.assertIn('start-your-engines',{r['mechanic_id'] for r in parsed['mechanics']})

    def test_standalone_scope_reviews_keep_variant_records_in_global_accounting(self):
        from scripts.nightly_rules import applicability, read
        from scripts.update_rules_derived import profile_applicability

        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        source = read(root / "platform/profile-reviews.json")
        generated = read(root / "rules/profile-applicability.json")
        self.assertEqual(profile_applicability(source, index), generated)
        variants = {"901": "Planechase", "902": "Vanguard",
                    "904": "Archenemy", "905": "Conspiracy Draft"}
        rules = {row["rule_id"]: row for row in index["rules"]}
        for key, title in variants.items():
            self.assertEqual(title, rules[key]["heading"])
        expected = {key for key, row in rules.items() if row["section"]["id"] in variants}
        cases = read(root / "rules/conformance-cases.json")["cases"]
        self.assertEqual(set(rules), {case["rule_id"] for case in cases})
        entries = {row["rule_id"]: row for row in generated["entries"]}
        for key in expected:
            with self.subTest(key=key):
                self.assertEqual("outside", entries[key]["scope"])
                self.assertEqual("never", entries[key]["predicate"])
                self.assertEqual([], entries[key]["capabilities"])
                self.assertEqual([], entries[key]["dependencies"])
        # No card catalog is needed to prove a standalone configuration boundary.
        selection = {**generated, "entries": [entries[key] for key in sorted(expected)]}
        audit = applicability(rules, selection, {}, index["source_sha256"])
        self.assertEqual(expected, set(rules) - set(audit["gaps"]))
        for retained in ("903", "903.3", "701.31a", "607.2e", "800.4a", "806"):
            self.assertIn(retained, rules)
            self.assertNotEqual("outside", entries.get(retained, {}).get("scope"))
        for edit in ({"rationale": "unreviewed change"}, {"predicate": "always"},
                     {"text_sha256": "0" * 64}, {"review": None}):
            with self.subTest(edit=edit):
                changed = {**entries["904.13"], **edit}
                result = applicability(rules, {**selection, "entries": [changed]}, {},
                                       index["source_sha256"])
                self.assertEqual(0, result["reviewed"])


    def test_scope_decisions_do_not_remove_global_gaps_or_cross_profiles(self):
        from scripts.audit_format_readiness import attach_profile_scope
        from scripts.nightly_rules import read

        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        document = read(root / "rules/profile-applicability.json")
        source = read(root / "platform/profile-reviews.json")
        rows = {r["rule_id"]: {"tasks": ["review_profile_scope", "review_semantics"]}
                for r in index["rules"]}
        other = attach_profile_scope(index, rows, {}, "traditional", source, document)
        self.assertFalse(other["available"])
        self.assertEqual(len(rows), other["pending"])
        self.assertIn("review_profile_scope", rows["901"]["tasks"])
        with self.assertRaisesRegex(ValueError, "Stale profile"):
            attach_profile_scope(index, rows, {}, "commander_review", source, {**document, "entries": []})
        summary = attach_profile_scope(index, rows, {}, "commander_review", source, document)
        self.assertEqual(len(rows), summary["reviewed"] + summary["pending"])
        self.assertEqual(["review_semantics"], rows["901"]["tasks"])
        self.assertIn("review_profile_scope", rows["903.3"]["tasks"])
        self.assertIn("903.3", rows["903.9a"]["profile_dependencies"])
        self.assertLessEqual({"120.2a", "510.2"}, set(rows["903.10a"]["profile_dependencies"]))
        self.assertIn("review_semantics", rows["903.9a"]["tasks"])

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

    def test_pinned_parent_101(self):
        children = ['101.1', '101.2', '101.3', '101.4']
        args = ('101', None, children, 225, 22, "9ebdd11bd578c5426ac9eced26bbe2d21fdc99f22f21214ccc2d836de38eb765")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_102(self):
        children = ['102.1', '102.2', '102.3', '102.4']
        args = ('102', None, children, 249, 7, "84e12ac655dd8d75dd440c2895926813e0a4420e136dc6e0708e365c0d09cb3a")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_105(self):
        children = ['105.1', '105.2', '105.3', '105.4', '105.5']
        args = ('105', None, children, 387, 6, "88c45d9e526c08dd7f8b9d1d3ab96a72d68205232090be5da57e05251bfea650")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_108(self):
        children = ['108.1', '108.2', '108.3', '108.4', '108.5', '108.6']
        args = ('108', None, children, 555, 5, "a52fcbbc33644d315e787216b2237fa285c1811d68085140430e74f48f4cae57")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_111(self):
        children = ['111.1', '111.2', '111.3', '111.4', '111.5', '111.6', '111.7', '111.8', '111.9', '111.10', '111.11', '111.12', '111.13']
        args = ('111', None, children, 644, 6, "a039dfb9628b53ddaebcfe8ef0793e3fdf19867601295f00d192acef59050869")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_205_4(self):
        children = ['205.4a', '205.4b', '205.4c', '205.4d', '205.4e', '205.4f', '205.4g', '205.4h']
        args = ('205.4', '205', children, 1454, 10, "2d394b70944060de40b1f533b13ac4699027300d8c26d201f956ac2da928c569")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_209(self):
        children = ['209.1', '209.2']
        args = ('209', None, children, 1536, 7, "cfa3d938c034534e07bbe485e8a7eb6cc4a7f50251a44532bbd82c2f4c1585b1")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_300(self):
        children = ['300.1', '300.2']
        args = ('300', None, children, 1574, 7, "c910d474dcd724bff83ddedeb06bf1eceaf9fb3af7c76bb282be057f36e6dffa")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_302(self):
        children = ['302.1', '302.2', '302.3', '302.4', '302.5', '302.6', '302.7']
        args = ('302', None, children, 1616, 9, "9915bdfb4d7cc4fc2e2c3ebabf96bafb813e086785aa9245f694527cfabd3bc1")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_304(self):
        children = ['304.1', '304.2', '304.3', '304.4', '304.5']
        args = ('304', None, children, 1681, 8, "04ea9fee25ac1478818f65e435623c457555b3eaac5b774228530738ff152cbb")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_305(self):
        children = ['305.1', '305.2', '305.3', '305.4', '305.5', '305.6', '305.7', '305.8', '305.9']
        args = ('305', None, children, 1693, 5, "09e6b75ca97faefc6cb4b630c009135e8415fb2eb3946557d472b41b026603ad")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_306(self):
        children = ['306.1', '306.2', '306.3', '306.4', '306.5', '306.6', '306.7', '306.8', '306.9']
        args = ('306', None, children, 1718, 13, "94d9db87d1194b0a9ce39d9b9ee0900db28800e20c47404a018b55e7d6257da1")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_700(self):
        children = ['700.1', '700.2', '700.3', '700.4', '700.5', '700.6', '700.7', '700.8', '700.9', '700.10', '700.11', '700.12', '700.13', '700.14', '700.15', '700.16', '700.17']
        args = ('700', None, children, 3206, 7, "c910d474dcd724bff83ddedeb06bf1eceaf9fb3af7c76bb282be057f36e6dffa")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_2(self):
        children = ['701.2a']
        args = ('701.2', '701', children, 3289, 8, "24433c70eba5b15368fe2e1dda94fe3d61db2357aa144363b9ab487e60235ab2")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_4(self):
        children = ['701.4a', '701.4b']
        args = ('701.4', '701', children, 3303, 6, "3f5affd9bba8d2e1c43b35a6b1e14e2a056ca9d1faa0423ed0d30390d888c999")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_5(self):
        children = ['701.5a', '701.5b']
        args = ('701.5', '701', children, 3309, 4, "1500405573373612419407ad142611c4bee504ae927cc1835e1a1ec54c5497ad")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_6(self):
        children = ['701.6a', '701.6b']
        args = ('701.6', '701', children, 3315, 7, "a78cfdf4acfc294235d591aeb71a207048d6733d3019b68d69647b8c55d45d33")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_7(self):
        children = ['701.7a', '701.7b', '701.7c']
        args = ('701.7', '701', children, 3321, 6, "4759498ac2a719c619e2c8cf8ee60af2d2407425e95d308eb208425b2a6d427a")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_8(self):
        children = ['701.8a', '701.8b', '701.8c']
        args = ('701.8', '701', children, 3329, 7, "ea9bb7ea83febba109130b5765f3f35d1ccaa5c5fced54557040e5676d4fcaf6")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_9(self):
        children = ['701.9a', '701.9b', '701.9c']
        args = ('701.9', '701', children, 3337, 7, "eb1a70e39274bb762b5d7c1adb5debeea2b05e12af28207f21a375b596853273")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_24(self):
        children = ['701.24a', '701.24b', '701.24c', '701.24d', '701.24e', '701.24f', '701.24g']
        args = ('701.24', '701', children, 3498, 7, "317cb3a7efadd989cf93430f492995c8a33f10a31ea74699f2c0152bb6c3b9fb")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_17(self):
        children = ['702.17a', '702.17b', '702.17c']
        args = ('702.17', '702', children, 4110, 5, "2068b81b75d4b2b1dba07f5d37f972b989b5d265f5469bd0a12d087db49f200b")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_19(self):
        children = ['702.19a', '702.19b', '702.19c', '702.19d', '702.19e', '702.19f', '702.19g']
        args = ('702.19', '702', children, 4124, 7, "06d375c77047aa371fc0cbdea553e466d534b93acefbe31155df800f7d54381f")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_20(self):
        children = ['702.20a', '702.20b', '702.20c']
        args = ('702.20', '702', children, 4143, 9, "7b186aaf815451ab3e721bb76dd8520e11c31a6f4b35688c8ffdf1a560625a06")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_22(self):
        children = ['702.22a', '702.22b', '702.22c', '702.22d', '702.22e', '702.22f', '702.22g', '702.22h', '702.22i', '702.22j', '702.22k', '702.22m']
        args = ('702.22', '702', children, 4157, 7, "b1723b14f3a08d472300a66856c07a158b9f2d121e92dc180eb43e1d43ac006c")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_23(self):
        children = ['702.23a', '702.23b', '702.23c']
        args = ('702.23', '702', children, 4184, 7, "9c6aa95845a73edcec9a9568deba187100fbe690f0a6dfcc010810f04e6a9245")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_26(self):
        children = ['702.26a', '702.26b', '702.26c', '702.26d', '702.26e', '702.26f', '702.26g', '702.26h', '702.26i', '702.26j', '702.26k', '702.26m', '702.26n', '702.26p']
        args = ('702.26', '702', children, 4207, 7, "cb6cc594a6ad6bf6de34eda4179fc4fc91221ae15796ad1a4c7e77c88e9a7649")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_27(self):
        children = ['702.27a']
        args = ('702.27', '702', children, 4239, 7, "12c0f879c4a8fefea3acc88a3b2207fcbac6350b75d18637d29782ea2771f693")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_32(self):
        children = ['702.32a']
        args = ('702.32', '702', children, 4279, 6, "371684be175b1f4ae85f0de4b381cf7edce39e30010f0f983bca69cf2756cf9d")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_34(self):
        children = ['702.34a']
        args = ('702.34', '702', children, 4301, 9, "99ccd44c96cc0cb7f6dfa100e5c03088be5dff5187489211da53453b8e6fbf39")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_38(self):
        children = ['702.38a', '702.38b']
        args = ('702.38', '702', children, 4337, 7, "68ca5164ba06b2a6728ea08264d1045fa54ff70fb2f5f88a28a03181c7cd37e8")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_39(self):
        children = ['702.39a', '702.39b']
        args = ('702.39', '702', children, 4343, 7, "493c6b44c0b3d1db3faff94266ed38c91bb63519a2bd330aebe27e3ce1cb78f5")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_42(self):
        children = ['702.42a', '702.42b']
        args = ('702.42', '702', children, 4361, 7, "e67ed441eca495551917c5cdda7f5a8ba599f22c12815236bfdaf939be7f215e")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_46(self):
        children = ['702.46a', '702.46b']
        args = ('702.46', '702', children, 4390, 9, "1ddda2d79f497dedaae40f43fd577e881df13942d21eb1ba2a1b74218d851eaf")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_47(self):
        children = ['702.47a', '702.47b', '702.47c', '702.47d', '702.47e']
        args = ('702.47', '702', children, 4396, 6, "22580526cac333fd57ab9cbfff4780653db9a05bd36391b95ba9ff6dfe40e585")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_48(self):
        children = ['702.48a', '702.48b', '702.48c']
        args = ('702.48', '702', children, 4410, 8, "300e2bef4a7a4cd005043b5f77867b9e560ddca4feb735f47aab3616d731714e")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_49(self):
        children = ['702.49a', '702.49b', '702.49c', '702.49d']
        args = ('702.49', '702', children, 4418, 8, "338f89bb9f4839c611a80dcbd43a86252b475b30d6af46e618d7b3b78f3b7966")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_52(self):
        children = ['702.52a', '702.52b']
        args = ('702.52', '702', children, 4445, 6, "77490a3a728ac913dad4bc840c1f28052392c913a46b8c8777827696b0323bdd")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_53(self):
        children = ['702.53a', '702.53b']
        args = ('702.53', '702', children, 4451, 9, "0e85b7684a5306d1a7cc37eeadd48c976df7efa7662787b65fa30a6d47a9fafb")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_56(self):
        children = ['702.56a', '702.56b']
        args = ('702.56', '702', children, 4473, 9, "e014d9622f4de177686faeec5e8034270a908d8a1ffbfdd160f9d7dc4799547f")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_57(self):
        children = ['702.57a', '702.57b']
        args = ('702.57', '702', children, 4479, 8, "75205de8b342f506fdd229684a517db210b7517337d734f11bfb7ac6d8b52cab")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_58(self):
        children = ['702.58a', '702.58b']
        args = ('702.58', '702', children, 4485, 5, "a6e579f73baa506edf5e497866f7bb66da52b2da7677acb074ae52794cbfe7f5")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_59(self):
        children = ['702.59a']
        args = ('702.59', '702', children, 4491, 7, "0c5327fd45c725528c37b589d6198944faba2decd050086cbf89fa636c9843c7")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_60(self):
        children = ['702.60a', '702.60b']
        args = ('702.60', '702', children, 4495, 6, "f0e9810e9100146c0bc9e0adc911bcc666881648378ab1595da6b321909487f0")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_61(self):
        children = ['702.61a', '702.61b', '702.61c']
        args = ('702.61', '702', children, 4501, 12, "e505418a040be14950ebc536135c4296ef6068f524d47b7ebfb7400525c03a09")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_63(self):
        children = ['702.63a', '702.63b', '702.63c']
        args = ('702.63', '702', children, 4519, 9, "59ca06f9b4ac0fe8b6aec2440568bb0affdb8f901f729867661384c0edbd2c9f")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_69(self):
        children = ['702.69a', '702.69b']
        args = ('702.69', '702', children, 4565, 10, "ff4f98099c7da4c108894396964c245c2219fefd314378f40da37442a99de2e5")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_72(self):
        children = ['702.72a', '702.72b', '702.72c']
        args = ('702.72', '702', children, 4581, 8, "d0dc8a2a8303bf4ac2247fdba2d3b6d040dd15e59ca05f14b1ffb3b9b3140d35")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_77(self):
        children = ['702.77a', '702.77b']
        args = ('702.77', '702', children, 4607, 9, "c2c17a54e193d86678b7e7bb36f02bf0db8c677c91f7ac73a0fa57cb2acc8be5")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_78(self):
        children = ['702.78a', '702.78b']
        args = ('702.78', '702', children, 4613, 8, "d74ffdfcc913bbacf678cc4e8175cf7032fb0d124b9306952d640f7079d80c1c")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_81(self):
        children = ['702.81a']
        args = ('702.81', '702', children, 4633, 7, "79e5f5e2522925254bf0b9959fca87a9f11956691a1efc54f7193993f4fdc8cd")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_82(self):
        children = ['702.82a', '702.82b', '702.82c']
        args = ('702.82', '702', children, 4637, 6, "4c1e80409c4f601e3557b440b0af0f4e2b39decb9ac5531cd485e2565e1ae127")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_86(self):
        children = ['702.86a', '702.86b']
        args = ('702.86', '702', children, 4663, 11, "671272a880a3adb1a993b4cee02a9c38527bae639edeb0dd104caf8c8e4f12e5")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_87(self):
        children = ['702.87a', '702.87b', '702.87c']
        args = ('702.87', '702', children, 4669, 8, "46cc8f367eea8e88ddeb269b69fa5814971d30c60b88a86100925486411b4c19")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_88(self):
        children = ['702.88a', '702.88b', '702.88c']
        args = ('702.88', '702', children, 4677, 7, "1cf887c6e6bbd167000688e7bc174c5059286bd59e5406cfc64c8e6f8cda1348")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_89(self):
        children = ['702.89a', '702.89b']
        args = ('702.89', '702', children, 4685, 11, "4d0c3b801bf84d1f623ad3a8af345e9e159ca15e9c3bb74a6322fdbcfdc77efc")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_94(self):
        children = ['702.94a', '702.94b']
        args = ('702.94', '702', children, 4719, 7, "8428a92699723dcaa692c5a0123e9cd6e128220326dfa2b39d55eb20fd12e6f1")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_95(self):
        children = ['702.95a', '702.95b', '702.95c', '702.95d', '702.95e']
        args = ('702.95', '702', children, 4725, 8, "2aefede348a54498b541fd0949806d3dc76c9da70aac6e657890446d61485ac7")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_96(self):
        children = ['702.96a', '702.96b', '702.96c']
        args = ('702.96', '702', children, 4737, 8, "3b782428828dd6d141cd5eb1e5ef18bf693db784f3ef6a647e072ab86edf9172")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_99(self):
        children = ['702.99a', '702.99b', '702.99c']
        args = ('702.99', '702', children, 4753, 6, "8c3e467dc5c897ad5815261c08d622bf3ef3e14fd6fbf870271b7d02160b9473")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_101(self):
        children = ['702.101a', '702.101b']
        args = ('702.101', '702', children, 4771, 6, "f601d51ebf0288d807a9a7f499795ecdba8470d02b2bef26f0dc9c5dc434572e")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_102(self):
        children = ['702.102a', '702.102b', '702.102c', '702.102d']
        args = ('702.102', '702', children, 4777, 4, "8d2f97503969e3867d129e99ea21060ca9d949248049e7f8ff615b7d7ebd7b28")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_104(self):
        children = ['702.104a', '702.104b']
        args = ('702.104', '702', children, 4805, 7, "6e9942963c87ebe7343ddc48560a99e729f36b3638cb85755bf7b07c4d578716")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_107(self):
        children = ['702.107a']
        args = ('702.107', '702', children, 4831, 7, "8318416e784e803543a33095816fec0c692c99b6f20d179e20aa60395ed819ea")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_109(self):
        children = ['702.109a']
        args = ('702.109', '702', children, 4841, 4, "8c3ea2ea786aee267ed410e1043ac86787a47ffceba86efc59367dcb7df40f1b")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_110(self):
        children = ['702.110a', '702.110b']
        args = ('702.110', '702', children, 4845, 7, "572fdb537b5acbf83ec4ef3b5955a22a553e6e8a1cad1a814a067c7eab4583f0")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_113(self):
        children = ['702.113a', '702.113b']
        args = ('702.113', '702', children, 4867, 6, "3516f67acbf312535609c3f3ee748c82149a49816b7c6aaa587d2b6fd9683e8e")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_115(self):
        children = ['702.115a', '702.115b']
        args = ('702.115', '702', children, 4877, 6, "0b652fe58ff3582c2d9b33b8a5986d5ffb1855561e74f56b7ccbde675752a625")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_116(self):
        children = ['702.116a', '702.116b']
        args = ('702.116', '702', children, 4883, 6, "2b1fded3cfffbf69f1a1f8bc9790f1d9a70c761727a932ae26e0701e6c6c7065")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_119(self):
        children = ['702.119a', '702.119b', '702.119c']
        args = ('702.119', '702', children, 4901, 6, "be3d9c6e60345179c023520a397bde91309769eb6ca76814fe7e1e5a48646255")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_120(self):
        children = ['702.120a']
        args = ('702.120', '702', children, 4909, 8, "d563aaf7079b2715de3523f5e76183b41851a9a2b1ee7883fd798b6d82c8ad4f")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_125(self):
        children = ['702.125a', '702.125b', '702.125c']
        args = ('702.125', '702', children, 4965, 9, "05449b2ba3fbb8bf0bf6848f1e58420ab38513a8b9773fc1755bbfde33e2ba9e")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_127(self):
        children = ['702.127a']
        args = ('702.127', '702', children, 4981, 9, "07ac3909faa38bd20d8897cecc13ee8ee68f88669d3b059a4a466d6882725200")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_128(self):
        children = ['702.128a', '702.128b']
        args = ('702.128', '702', children, 4985, 6, "d899fdf302a8c400c63c68f8fc597c17dd8d6d95a2ad66e11110b5d0c8a9a595")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_129(self):
        children = ['702.129a']
        args = ('702.129', '702', children, 4991, 10, "76c19b4a80555d0e4f369303e040deb476ebf1970393c1d8e4edf746e94beec5")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_130(self):
        children = ['702.130a', '702.130b']
        args = ('702.130', '702', children, 4995, 7, "7fa37f7917dc17d62532c12bf6821af1d9be830f0db5e6ce2d5e72c4ed8eaecd")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_131(self):
        children = ['702.131a', '702.131b', '702.131c', '702.131d']
        args = ('702.131', '702', children, 5001, 6, "6a19d16c5d8b543833282a7a750a04981e21ec906a5388c03356630dbad24187")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_132(self):
        children = ['702.132a']
        args = ('702.132', '702', children, 5011, 6, "ac9e2cacfba09524c9ce8f3c7ed4a567ddf99881b99e412423ed7d38a2dfc181")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_138(self):
        children = ['702.138a', '702.138b', '702.138c', '702.138d']
        args = ('702.138', '702', children, 5043, 6, "037c968467aa3fd7c059c7d0b57e3460aa332f30db816efcd98943724a1d8db0")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_140(self):
        children = ['702.140a', '702.140b', '702.140c', '702.140d', '702.140e', '702.140f']
        args = ('702.140', '702', children, 5063, 6, "fa6ddadb5367135d430fb7cfdf1ede5b078efa72c96201e7b6f720e5e9f37252")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_142(self):
        children = ['702.142a', '702.142b']
        args = ('702.142', '702', children, 5081, 5, "c074e58d7a5207fdf6abb88bef510d4a029df899eab9d33fb51cd3262e02a0ce")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_144(self):
        children = ['702.144a']
        args = ('702.144', '702', children, 5101, 11, "ef1ee9906d0e92c89bcef9c3e062ab9ed4b603ac969cb84c442d0571f6454072")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_146(self):
        children = ['702.146a', '702.146b']
        args = ('702.146', '702', children, 5121, 7, "426e3915ec5ec25afb152e854e6f5d42b6e9222bb7dfe80d76ebf9f6e74e1ad7")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_147(self):
        children = ['702.147a']
        args = ('702.147', '702', children, 5127, 7, "8effbfa085b4ae271d0869f9835c46331f5e4b3139cb3c94a6bcd0b0d518a138")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_148(self):
        children = ['702.148a', '702.148b']
        args = ('702.148', '702', children, 5131, 6, "e946abd159c3e001431a6266172cc524d41158117457180e81e85ef7690a4354")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_151(self):
        children = ['702.151a', '702.151b']
        args = ('702.151', '702', children, 5149, 11, "7458d4f300eb4a08b0e9ef56b0f04c3635f6fd81f84b6582ca606efc0f17161b")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_152(self):
        children = ['702.152a', '702.152b']
        args = ('702.152', '702', children, 5155, 5, "ca6744f733d5782731f8489436fabcedb5b9b68f527e8edab51a0c587f242fca")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_153(self):
        children = ['702.153a', '702.153b']
        args = ('702.153', '702', children, 5161, 8, "234baa015b61563c1fb5782888373aef9e33096daac4bc60de373b5601b6acf2")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_154(self):
        children = ['702.154a', '702.154b', '702.154c', '702.154d']
        args = ('702.154', '702', children, 5167, 6, "54e3cf83ea4c749b817aeb8ac1035a4ee45ee40490b81abe162318597f8f7dcf")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_155(self):
        children = ['702.155a', '702.155b', '702.155c']
        args = ('702.155', '702', children, 5177, 10, "e4dfa2f0b4f93784bf21f8f55ba0f0487a16f2293022e6f02ac521ca5c0a8e51")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_156(self):
        children = ['702.156a']
        args = ('702.156', '702', children, 5185, 8, "4197769291ad8b46201351977b06eefadfa413d941d30ad77996dca62562cb71")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_157(self):
        children = ['702.157a', '702.157b']
        args = ('702.157', '702', children, 5189, 5, "df6163f4a4103bd6eb3c7801f2469fa3b56ae205c8747d3c7b8ec9a2b8d7ed65")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_160(self):
        children = ['702.160a']
        args = ('702.160', '702', children, 5213, 9, "c570c5baee7ad0d9654107fd0b32c0018fa3b5b0015fde36a4721acc5ac29ba3")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_165(self):
        children = ['702.165a', '702.165b', '702.165c', '702.165d']
        args = ('702.165', '702', children, 5238, 6, "838557924a5cdfb2f10f233635223e79be8443aef62f9d176cfe18787a2e8b03")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_178(self):
        children = ['702.178a', '702.178b']
        args = ('702.178', '702', children, 5365, 9, "460f4c80020d8ca500dd3ff6b51a2805d8d6f1f07a3cc0d7c5c72a2eccacbd0c")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_179(self):
        children = ['702.179a', '702.179b', '702.179c', '702.179d', '702.179e', '702.179f']
        args = ('702.179', '702', children, 5371, 19, "51a26e58bb00b45eee0d6405b6218f0abe18e102ea652d84898c8b362137f783")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_180(self):
        children = ['702.180a', '702.180b']
        args = ('702.180', '702', children, 5385, 9, "5d815169fcad49ae53ee1ea18c25574caf22ef459543fa771e23ab6e50b7589b")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_182(self):
        children = ['702.182a']
        args = ('702.182', '702', children, 5395, 10, "b14a70dbe1fea580c95fa644ec634f32f87cf745b620bbe2d8f471eeb24104de")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_183(self):
        children = ['702.183a']
        args = ('702.183', '702', children, 5399, 6, "2c736531c9b0380e5c9e6d6db782df372294f7b32eccb6b93ae9f6a218c3db2d")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_185(self):
        children = ['702.185a', '702.185b', '702.185c']
        args = ('702.185', '702', children, 5412, 4, "3db7c958dfdf5ab8d6e5874200dba26597b825229e0ae2e1ba3fd74632f54aa8")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_187(self):
        children = ['702.187a', '702.187b', '702.187c']
        args = ('702.187', '702', children, 5426, 6, "f3612c19784928091198755dfa84e711ab97edfa7cbeb4106812bae64de67ef3")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_189(self):
        children = ['702.189a', '702.189b']
        args = ('702.189', '702', children, 5438, 11, "e5620c4e8b564d3d7c4e9de10022561ae3f1296b7d1737629def791bcf5681ef")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_190(self):
        children = ['702.190a', '702.190b']
        args = ('702.190', '702', children, 5444, 5, "376453811042f536d54d3cd8477010ce4feebc329a577529b1a58b18361c4983")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_191(self):
        children = ['702.191a', '702.191b']
        args = ('702.191', '702', children, 5450, 9, "c7b1c3c93ff8225e5c4c6d8c53b35a09a178cbc14df363178577600b24997c59")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_192(self):
        children = ['702.192a']
        args = ('702.192', '702', children, 5456, 8, "12c150d5d00042c52a621fa25b4d2ea50b4b9a6d13591aa7fc1324fd6e668b86")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_193(self):
        children = ['702.193a', '702.193b']
        args = ('702.193', '702', children, 5460, 8, "14b8d9f9fe44ef48c1589068479bce7c94c5496c00cb06d6c0315f20022588e0")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_715(self):
        children = ['715.1', '715.2', '715.3', '715.4']
        args = ('715', None, children, 6020, 10, "47ee7dd7c1c203452ac8e3724645be80760186d5fec96f6bd14eb0c26359708b")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_719(self):
        children = ['719.1', '719.2', '719.3', '719.4', '719.5']
        args = ('719', None, children, 6112, 15, "0a8e9c74499577ce4dab5836eee85e218cd350cb09d9526321f68b8b78bdad6c")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_721(self):
        children = ['721.1', '721.2', '721.3', '721.4', '721.5']
        args = ('721', None, children, 6148, 10, "bcd887cdff5216eb01b0ff1166ae4dc0021bf7e27bc3d285097f323b55ff02e1")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_722(self):
        children = ['722.1', '722.2', '722.3', '722.4']
        args = ('722', None, children, 6174, 13, "e3e2d5396c66878802ddf6551ebf6b02fcb7ac352c623af78f744e6b5b102e48")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_802(self):
        children = ['802.1', '802.2', '802.3', '802.4', '802.5']
        args = ('802', None, children, 6580, 30, "23ed6f4fbdd534b663b49af48f0c82bf605d400420257591b67153eae1baf0ca")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_806(self):
        children = ['806.1', '806.2', '806.3']
        args = ('806', None, children, 6669, 20, "2057fea93cb055063c3b82481c04e18e60557346bd61e5dead87d640e1ff4f2a")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_107(self):
        children = ['107.1', '107.2', '107.3', '107.4', '107.5', '107.6', '107.7', '107.8', '107.9', '107.10', '107.11', '107.12', '107.13', '107.14', '107.15', '107.16', '107.17', '107.18']
        args = ('107', None, children, 450, 19, "db3e00462f89e96b78d764f0689a386216a61b23ba77e4fb0d711f2b393796fc")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_118(self):
        children = ['118.1', '118.2', '118.3', '118.4', '118.5', '118.6', '118.7', '118.8', '118.9', '118.10', '118.11', '118.12', '118.13', '118.14']
        args = ('118', None, children, 969, 5, "b88fc5fc4765148eb545962cddf4f19e4ca0380a533c047005f567a77695dcfd")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_309(self):
        children = ['309.1', '309.2', '309.3', '309.4', '309.5', '309.6', '309.7']
        args = ('309', None, children, 1768, 8, "97e12692f9dcb892cc873f9e37bfb431e1678f4dcb71d5fd2745def4f09b23ec")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_610(self):
        children = ['610.1', '610.2', '610.3', '610.4', '610.5']
        args = ('610', None, children, 2879, 16, "5bce2e0b324b69ac2de8bd525b36d991a0e1e9991823533450b16b091119c656")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_613(self):
        children = ['613.1', '613.2', '613.3', '613.4', '613.5', '613.6', '613.7', '613.8', '613.9', '613.10', '613.11']
        args = ('613', None, children, 2966, 33, "d8aaf49ea9fc6a001ac5de811f6a8b3dc5db00ab8b432296e6f35ec543e3f912")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_57(self):
        children = ['701.57a', '701.57b', '701.57c']
        args = ('701.57', '701', children, 3795, 8, "d4a33d5b78bccebe3f16843dc30e6c0f73b4eb6efb4e7114ddfebde7fa2c9954")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_58(self):
        children = ['701.58a', '701.58b', '701.58c', '701.58d', '701.58e', '701.58f', '701.58g', '701.58h']
        args = ('701.58', '701', children, 3803, 5, "8d77768365ddba0edb3595e715a97fae2a9f1180a862ce9f223476407f4b862d")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_60(self):
        children = ['701.60a', '701.60b', '701.60c', '701.60d']
        args = ('701.60', '701', children, 3829, 7, "f5ebb28614ebb0ee63cbc3903b00e91341c2cb637def377a5eeb899671d3cc2f")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_61(self):
        children = ['701.61a']
        args = ('701.61', '701', children, 3839, 6, "41134e804651829e823b064626cecec9b9a7cb9c3b1be92c967c6c0485409f84")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_62(self):
        children = ['701.62a', '701.62b']
        args = ('701.62', '701', children, 3843, 14, "9864f6192a6083b4db7b442ffffbca7487307fb4d30cadd6446f99804ef7cc17")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_63(self):
        children = ['701.63a', '701.63b']
        args = ('701.63', '701', children, 3849, 6, "9ae9cca0759f9cbb2581147878ab3b98e689f73716cb575c5b78800668040a52")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_66(self):
        children = ['701.66a', '701.66b']
        args = ('701.66', '701', children, 3867, 9, "50f77753a71629d3a566020c3480d4a4786e394fbabd7e8af45b64ed91477564")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_67(self):
        children = ['701.67a', '701.67b', '701.67c']
        args = ('701.67', '701', children, 3873, 9, "19d6b836f8f25bf521a6937d295bf71fa7f144c65abe8d47b4eca1e4515f585e")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_68(self):
        children = ['701.68a', '701.68b', '701.68c', '701.68d']
        args = ('701.68', '701', children, 3882, 6, "f4ba436410ceedd1c59153461f68598889cfb25578c82d13ab453493d700dfb1")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_701_72(self):
        children = ['701.72a', '701.72b', '701.72c']
        args = ('701.72', '701', children, 3904, 10, "47680e9a0bbc6d3efc94f82653adb79f6cc9a9d5068a8607e9b3e1252362c44d")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_166(self):
        children = ['702.166a', '702.166b', '702.166c', '702.166d']
        args = ('702.166', '702', children, 5248, 7, "d2f1b255f66b72c2e450f3989067e340aec49985a654204882fbc89ee903dadf")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_170(self):
        children = ['702.170a', '702.170b', '702.170c', '702.170d', '702.170e', '702.170f']
        args = ('702.170', '702', children, 5290, 4, "a0f0539ade59619774a220da2cc85050e20658f25e5e644224f645d953f91898")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_171(self):
        children = ['702.171a', '702.171b', '702.171c']
        args = ('702.171', '702', children, 5304, 6, "0ce4ab5f45d69b62ed6bde543b776e056fa35abfd389a71bb9d00e6da6b6cadb")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_172(self):
        children = ['702.172a', '702.172b']
        args = ('702.172', '702', children, 5312, 5, "34e49d9951a7b52a801ad53dd785a91835c6c1ab860060691769e93dfd779ff9")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_174(self):
        children = ['702.174a', '702.174b', '702.174c', '702.174d', '702.174e', '702.174f', '702.174g', '702.174h', '702.174i', '702.174j', '702.174k', '702.174m']
        args = ('702.174', '702', children, 5322, 4, "1a596a091cc5094358959b5822212e1da981cfde00b89c95e0e5fdee07ef8dba")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_175(self):
        children = ['702.175a', '702.175b']
        args = ('702.175', '702', children, 5348, 9, "9c6e4b6ca54616393f2dd8e47ce06dec3cd017402faedc73d2165f36865f43dd")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_176(self):
        children = ['702.176a']
        args = ('702.176', '702', children, 5354, 9, "914faf99763eb541c94583524b395bfc07237884dfa1a1fb62bf21d60e7388aa")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_702_177(self):
        children = ['702.177a', '702.177b']
        args = ('702.177', '702', children, 5358, 7, "76cfbe813be26901e4cb403b308b6fcff2a1edf4f5abc899b8a24f87cf718209")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_706(self):
        children = ['706.1', '706.2', '706.3', '706.4', '706.5', '706.6', '706.7', '706.8']
        args = ('706', None, children, 5623, 13, "1852504817546852f413f518ca18f32594f2be6d5e6785379d727fe704b2630b")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_724(self):
        children = ['724.1', '724.2', '724.3', '724.4', '724.5', '724.6', '724.7', '724.8', '724.9']
        args = ('724', None, children, 6217, 26, "29cf71ae822f0b5f722ce6aa4a77c46b14aa92de28428c595206ed4452b817ce")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_parent_731(self):
        children = ['731.1', '731.2', '731.3']
        args = ('731', None, children, 6368, 23, "f7efb002eda72748193ca37bd791808c0cddfb09a164cf155864ba2847c5d751")
        self._check_pinned_parent(*args)
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:2], children[:-1], *args[3:])
        with self.assertRaises(AssertionError):
            self._check_pinned_parent(*args[:-1], "0" * 64)

    def test_pinned_game_ending_heading(self):
        self._check_pinned_parent(
            "104", None, [f"104.{n}" for n in range(1, 7)], 325, 15,
            "6682290fa7b73d729d984188f9154f30950278193da6ebc7c464653815fd85d6",
        )

    def test_pinned_loss_category(self):
        self._check_pinned_parent(
            "104.3", "104", ["104.3" + suffix for suffix in "abcdefghijk"], 339, 40,
            "af139fb430a3355640e1dd12a0c30437f63cb594fb4a1f15f2e1e69c9fce23e5",
        )

    def test_pinned_counter_heading(self):
        self._check_pinned_parent(
            "122", None, [f"122.{n}" for n in range(1, 10)], 1179, 8,
            "e5a4fa99e74a75bd1880565e4d50906199bc40c0649ae4f22a8a2a72fd795af9",
        )

    def test_pinned_name_section(self):
        self._check_pinned_parent(
            "201", None, [f"201.{n}" for n in range(1, 7)], 1289, 4,
            "dcd1d5223f73b3a965c07e3ff5dbee3eedcfedb806686a05b9b3868a2c3d6d50",
        )

    def test_pinned_interchangeable_names_definition(self):
        self._check_pinned_parent(
            "201.3", "201", ["201.3a", "201.3b", "201.3c"], 1302, 164,
            "67e7015f922540234b63d2364c292612032cc9a7ca353e87a7f90ec4f433604b",
        )


    def test_pinned_interchangeable_names_effect_scope(self):
        self._check_pinned_parent(
            "201.3a", "201.3", [], 1304, 159,
            "64a51317c157ec81f7042b6d2e942ea9d2eb20c878066a4034e579e95262fc4f",
        )


    def test_pinned_interchangeable_names_indicator(self):
        self._check_pinned_parent(
            "201.3c", "201.3", [], 1308, 252,
            "417b01466c5aacde75de46dce4300ec548c7bd8052ca2aee95782f2d5d2ebcc3",
        )
        self._check_pinned_parent(
            "213.1d", "213.1", [], 1564, 140,
            "13e3e9cec3520898fdfacac3c20e52588af3be286870181ced9abd46dc90f531",
        )

    def test_pinned_commander_construction_category(self):
        self._check_pinned_parent(
            "903.5", "903", ["903.5" + suffix for suffix in "abcdef"], 6998, 72,
            "b686f5322de60f11ef930f484da879816c95e0405a43c79a247112ffcaacac96",
        )

    def test_pinned_preparation_heading(self):
        self._check_pinned_parent(
            "723", None, [f"723.{n}" for n in range(1, 6)], 6190, 17,
            "bd1fe888489439d6836218eb55efb6c7550ae242cdd2c3cf67e1eff197e7ac9e",
        )

    def test_pinned_meld_heading(self):
        self._check_pinned_parent(
            "713", None, [f"713.{n}" for n in range(1, 10)], 5939, 10,
            "80b4b0e0a4ef2a0db3cd69fc944fc5f129bb2de99717569cd5614ba8c60920b9",
        )

    def test_pinned_meld_pair_list(self):
        self._check_pinned_parent(
            "713.2", "713", ["713.2" + s for s in "abcdefg"], 5949, 36,
            "65e827ce291f18ba421547fcca99937b392a1e025beebf0e24afef29aa105c0b",
        )

    def test_pinned_type_line_heading(self):
        self._check_pinned_parent(
            "205", None, [f"205.{n}" for n in range(1, 5)], 1399, 9,
            "61c3129a9fb7462d6f6c309dba05c4ce636932d139ddc1f69ac49258d90376ee",
        )

    def test_pinned_subtypes_heading(self):
        self._check_pinned_parent(
            "205.3", "205", ["205.3" + s for s in "abcdefghijkmnpqr"], 1417, 8,
            "280b31be6e58fa6fc49d5f1f590c0cd99e4c53f08ad0992deab6f52ed396a09c",
        )

    def test_pinned_conversion_and_double_faced_card_headings(self):
        self._check_pinned_parent(
            "701.28", "701", ["701.28" + suffix for suffix in "abcdefgh"], 3560, 7,
            "5cd425f518c2e59a42b8b70008e62212d41060cc25916cfc47ad64383f9be745",
        )
        self._check_pinned_parent(
            "712", None, [f"712.{n}" for n in range(1, 17)], 5869, 18,
            "cae5ecffb97cf3765cbf8639c532a6646b89ff951640fa62a2e7389153576646",
        )

    def test_pinned_keyword_actions_heading(self):
        self._check_pinned_parent(
            "701", None, [f"701.{n}" for n in range(1, 73)], 3285, 15,
            "d1e39533880c6ff172b485cbbbb59ace84371fcab79f6151b13b0b6d29f87891",
        )

    def test_pinned_reveal_heading(self):
        title = b"Reveal"
        children = ["701.20" + suffix for suffix in "abcde"]
        digest = hashlib.sha256(title).hexdigest()
        self._check_pinned_parent("701.20", "701", children, 3446, len(title), digest)
        for wrong in (children[:-1], children + ["701.20f"]):
            with self.subTest(children=wrong), self.assertRaises(AssertionError):
                self._check_pinned_parent("701.20", "701", wrong, 3446, len(title), digest)

    def test_pinned_search_heading(self):
        title = b"Search"
        children = ["701.23" + suffix for suffix in "abcdefghij"]
        digest = hashlib.sha256(title).hexdigest()
        self._check_pinned_parent("701.23", "701", children, 3473, len(title), digest)
        for wrong in (children[:-1], children + ["701.23k"]):
            with self.subTest(children=wrong), self.assertRaises(AssertionError):
                self._check_pinned_parent("701.23", "701", wrong, 3473, len(title), digest)

    def test_pinned_transform_heading(self):
        self._check_pinned_parent(
            "701.27", "701", ["701.27" + s for s in "abcdefghij"], 3534, 9,
            "d2d68041b53daa7577b38494eb66792f9bd9a3450f025587347a00610c67fbce",
        )

    def test_pinned_copying_heading(self):
        self._check_pinned_parent(
            "707", None, [f"707.{n}" for n in range(1, 15)], 5661, 15,
            "88c363c4228c830be0c508fb7ff2a12c999b527b99436f497c02953fc600040b",
        )

    def test_pinned_keyword_abilities_heading(self):
        self._check_pinned_parent(
            "702", None, [f"702.{n}" for n in range(1, 197)], 3912, 17,
            "aca10ccbf4beb7bf263d05acf0fcae79ef63c2c0a8b04cd1f585015970e619f9",
        )

    def test_pinned_starting_game_heading(self):
        self._check_pinned_parent(
            "103", None, [f"103.{n}" for n in range(1, 9)], 259, 17,
            "27ab3dfdcb80c75196ab60ea254f49f9f897d3e641f1c7b9c0f8abc0c34ffa22",
        )

    def test_pinned_state_based_heading(self):
        self._check_pinned_parent(
            "704", None, [f"704.{n}" for n in range(1, 9)], 5530, 19,
            "55cda3ecfaf7361647947287bcfdcf0990e82fc0c6ccaf113caee6eb19657e86",
        )

    def test_pinned_state_based_actions_category(self):
        self._check_pinned_parent(
            "704.5", "704", ["704.5" + s for s in [*"abcdefghijkmnpqrstuvwxyz", "aa"]],
            5543, 39, "50859f5708352c7b7e618dd0a2e72f83aff3aed1a05d0c37bd1546cf029da25e",
        )

    def test_pinned_variant_state_action_category(self):
        self._check_pinned_parent(
            "704.6", "704", ["704.6" + suffix for suffix in "abcdef"], 5595, 90,
            "a33a65fb6b8e0c95cc1024b143f2c837cd4da3c9764149bf31b6dd9e6976ce20",
        )


    def test_commander_section_heading_and_parent_traces(self):
        root = Path(__file__).resolve().parents[1] / "rules"
        index = json.loads((root / "rule-index.json").read_text(encoding="utf-8"))
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        source = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
        self.assertEqual(source, manifest["source_sha256"])
        self.assertEqual(source, index["source_sha256"])
        self.assertEqual("2026-11-06", index["effective_date"])
        sections = [s for s in index["sections"] if s["section_id"] == "903"]
        self.assertEqual(1, len(sections))
        self.assertEqual("Commander", sections[0]["title"])
        self.assertEqual("9", sections[0]["major_section_id"])
        self.assertEqual(6963, sections[0]["source_line"])
        records = {r["rule_id"]: r for r in index["rules"]}
        self.assertEqual(len(index["rules"]), len(records))
        # The title accounts for the entire root. No descendant inherits credit.
        title = b"Commander"
        expected = {
            "903": (6963, len(title), hashlib.sha256(title).hexdigest()),
            "903.9": (7021, 67, "8f37a49a00da035b63764181538849f1a02769a41c482d87bf716d0585dfb880"),
            "903.10": (7029, 155, "15c4fd4a5477800da9f6120f4d4a46e499c325aa031e7b69d3317e42775a7c2f"),
        }
        for key, (line, size, digest) in expected.items():
            row = records[key]
            self.assertEqual(source, row["source_sha256"])
            self.assertEqual({"start_line": line, "end_line": line + 1}, row["source_span"])
            self.assertEqual(size, row["text_length"])
            self.assertEqual(digest, row["text_sha256"])
            self.assertEqual({"id": "903", "title": "Commander"}, row["section"])
        self.assertIsNone(records["903"]["parent_rule_id"])
        for key, parent in (("903.9", "903"), ("903.10", "903"), ("903.9a", "903.9"),
                            ("903.9b", "903.9"), ("903.9c", "903.9"), ("903.10a", "903.10")):
            self.assertEqual(parent, records[key]["parent_rule_id"])
            self.assertIn(parent, records[key]["dependency_ids"])

    def test_current_snapshot_indexes_august_additions_and_multi_letter_rule(self):
        root = Path(__file__).resolve().parents[1]
        manifest = json.loads(
            (root / "rules" / "manifest.json").read_text(encoding="utf-8")
        )
        rule_index = json.loads(
            (root / "rules" / "rule-index.json").read_text(encoding="utf-8")
        )
        by_id = {row["rule_id"]: row for row in rule_index["rules"]}

        self.assertEqual("2026-11-06", manifest["effective_date"])
        self.assertEqual("cr-index-v2", manifest["parser_version"])
        self.assertEqual("Meld Cards", by_id["713"]["heading"])
        self.assertEqual("The Monarch", by_id["726"]["heading"])
        self.assertEqual("Handling Illegal Actions", by_id["734"]["heading"])
        self.assertEqual("903.5", by_id["903.5f"]["parent_rule_id"])
        self.assertEqual("Recruit", by_id["701.70"]["heading"])
        self.assertEqual("Storied", by_id["702.195"]["heading"])
        self.assertGreater(by_id["122.1j"]["text_length"], 0)
        self.assertEqual("704.5", by_id["704.5aa"]["parent_rule_id"])

    def test_renumbered_sections_preserve_persisted_mechanic_ids(self):
        root = Path(__file__).resolve().parents[1]
        mechanics = json.loads((root / "rules/mechanic-index.json").read_text(encoding="utf-8"))
        by_id = {r["mechanic_id"]: r for r in mechanics["mechanics"]}
        for identity, section in (
            ("cr-716-class-cards", "717"), ("cr-721-station-cards", "722"),
            ("cr-725-the-monarch", "726"), ("cr-726-the-initiative", "727"),
        ):
            self.assertEqual([section], by_id[identity]["rule_references"])

    def test_sync_writes_compact_derived_files_and_verifies_raw_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "fixture.txt"
            source.write_text(RULES_FIXTURE, encoding="utf-8")
            result = sync_rules_corpus(
                root,
                source_file=source,
            )
            self.assertTrue(result["ok"])
            for relative in (
                "rules/manifest.json",
                "rules/rule-index.json",
                "rules/conformance-cases.json",
                "rules/glossary-index.json",
                "rules/mechanic-index.json",
                "rules/dependency-graph.json",
                "mechanics/registry.json",
                "coverage/rules-coverage.json",
                "coverage/rules-coverage.md",
                "coverage/rules-conformance.json",
                "coverage/rules-conformance.md",
                "coverage/mechanics-coverage.json",
                "coverage/mechanics-coverage.md",
            ):
                self.assertTrue((root / relative).is_file(), relative)
            for relative in (
                "coverage/rules-coverage.md",
                "coverage/rules-conformance.md",
                "coverage/mechanics-coverage.md",
            ):
                generated = (root / relative).read_text(encoding="utf-8")
                self.assertTrue(generated.startswith("---\n"), relative)
                self.assertIn('status: "generated"', generated)
                self.assertIn('maintenance: "generated"', generated)

            derived = (root / "rules/rule-index.json").read_text(
                encoding="utf-8"
            )
            self.assertNotIn(
                "Behavioral source text that must never enter",
                derived,
            )
            inventory = rules_inventory(root)
            self.assertEqual(11, inventory["rules"])
            coverage = rules_coverage(root)
            self.assertFalse(coverage["current_snapshot_complete"])
            self.assertEqual(11, coverage["status_counts"]["unclassified"])
            self.assertEqual(
                11,
                coverage["conformance"]["inventory_only_cases"],
            )
            self.assertEqual(
                0,
                coverage["conformance"]["semantic_passing_cases"],
            )
            verification = verify_rules_corpus(root)
            self.assertTrue(verification["ok"], verification["errors"])
            self.assertTrue(verification["raw_source_verified"])
            self.assertEqual(
                11,
                verification["conformance_cases_verified"],
            )
            mechanic_coverage = json.loads(
                (root / "coverage/mechanics-coverage.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(5, mechanic_coverage["total_mechanics"])
            self.assertFalse(
                mechanic_coverage["current_snapshot_complete"]
            )

            first_manifest = (
                root / "rules/manifest.json"
            ).read_bytes()
            sync_rules_corpus(root, source_file=source)
            second_manifest = (
                root / "rules/manifest.json"
            ).read_bytes()
            second_delta = (
                root / "coverage/rules-delta.json"
            ).read_bytes()
            sync_rules_corpus(root, source_file=source)
            self.assertEqual(
                first_manifest,
                second_manifest,
            )
            self.assertEqual(
                second_delta,
                (root / "coverage/rules-delta.json").read_bytes(),
            )

            conformance_path = root / "rules/conformance-cases.json"
            conformance = json.loads(
                conformance_path.read_text(encoding="utf-8")
            )
            conformance["cases"].pop()
            conformance["case_count"] -= 1
            conformance_path.write_text(
                json.dumps(conformance),
                encoding="utf-8",
            )
            failed = verify_rules_corpus(root)
            self.assertFalse(failed["ok"])
            self.assertTrue(
                any(
                    "missing rule IDs" in error
                    for error in failed["errors"]
                ),
                failed["errors"],
            )

    def test_diff_detects_changed_and_renumbered_rules(self):
        old = parse_comprehensive_rules(
            RULES_FIXTURE,
            source_sha256="a" * 64,
        )
        new_text = RULES_FIXTURE.replace(
            "100.1. Behavioral source text that must never enter the derived index.",
            "100.1. Changed behavioral source text.",
        ).replace(
            "100.1a A dependent subrule used by the parser test.",
            "100.1b A dependent subrule used by the parser test.",
        )
        new = parse_comprehensive_rules(
            new_text,
            source_sha256="b" * 64,
        )
        delta = compare_rule_indexes(
            {
                "effective_date": "2026-06-19",
                "source_sha256": "b" * 64,
                "rules": new["rules"],
            },
            {
                "effective_date": "2026-06-19",
                "source_sha256": "a" * 64,
                "rules": old["rules"],
            },
        )
        self.assertIn("100.1", delta["changed_rule_ids"])
        self.assertIn("100.1b", delta["added_rule_ids"])
        self.assertIn("100.1a", delta["removed_rule_ids"])
        self.assertEqual(
            [{"from": "100.1a", "to": "100.1b",
              "text_sha256": old["rules"][2]["text_sha256"]}],
            delta["renumbered_rules"],
        )
        self.assertTrue(delta["requires_review"])

    def test_sync_applies_reviews_and_invalidates_stale_overlays(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "fixture.txt"
            source.write_text(RULES_FIXTURE, encoding="utf-8")
            sync_rules_corpus(root, source_file=source)
            rule_index = json.loads(
                (root / "rules/rule-index.json").read_text(
                    encoding="utf-8"
                )
            )
            rule = next(
                row
                for row in rule_index["rules"]
                if row["rule_id"] == "100.1"
            )
            review_case = {
                "rule_id": "100.1",
                "rule_text_sha256": rule["text_sha256"],
                "classification": "behavioral",
                "status": "blocked",
                "assertion_kind": "unsupported_fail_closed",
                "reviewed": True,
                "implementation_components": ["CommanderEngine"],
                "executable_test_ids": [],
                "required_scenarios": ["positive"],
                "covered_scenarios": [],
                "blockers": ["fixture blocker"],
                "notes": ["Pinned review fixture."],
            }
            review_directory = root / "rules/conformance-reviews"
            review_directory.mkdir(parents=True)
            review_path = review_directory / "cr-100.json"

            def write_review(rule_text_sha256: str) -> None:
                review_path.write_text(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "effective_date": rule_index[
                                "effective_date"
                            ],
                            "source_sha256": rule_index[
                                "source_sha256"
                            ],
                            "family": "CR 100 fixture",
                            "cases": [
                                {
                                    **review_case,
                                    "rule_text_sha256": (
                                        rule_text_sha256
                                    ),
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )

            write_review(rule["text_sha256"])
            reviewed_result = sync_rules_corpus(
                root,
                source_file=source,
            )
            self.assertTrue(
                reviewed_result["ok"],
                reviewed_result["review_errors"],
            )
            conformance = json.loads(
                (root / "rules/conformance-cases.json").read_text(
                    encoding="utf-8"
                )
            )
            reviewed = next(
                row
                for row in conformance["cases"]
                if row["rule_id"] == "100.1"
            )
            self.assertEqual("blocked", reviewed["status"])

            review_path.unlink()
            deleted_verification = verify_rules_corpus(root)
            self.assertFalse(deleted_verification["ok"])
            self.assertTrue(
                any(
                    "absent from authoritative overlays" in error
                    for error in deleted_verification["errors"]
                ),
                deleted_verification["errors"],
            )

            write_review("f" * 64)
            stale_result = sync_rules_corpus(
                root,
                source_file=source,
            )
            self.assertFalse(stale_result["ok"])
            self.assertTrue(
                any(
                    "points to changed rule text" in error
                    for error in stale_result["review_errors"]
                ),
                stale_result["review_errors"],
            )
            conformance = json.loads(
                (root / "rules/conformance-cases.json").read_text(
                    encoding="utf-8"
                )
            )
            invalidated = next(
                row
                for row in conformance["cases"]
                if row["rule_id"] == "100.1"
            )
            self.assertEqual("unreviewed", invalidated["status"])
            self.assertFalse(invalidated["reviewed"])

            write_review(rule["text_sha256"])
            document = json.loads(
                review_path.read_text(encoding="utf-8")
            )
            document["cases"][0]["status"] = "invented"
            review_path.write_text(
                json.dumps(document),
                encoding="utf-8",
            )
            invalid_result = sync_rules_corpus(
                root,
                source_file=source,
            )
            self.assertFalse(invalid_result["ok"])
            self.assertTrue(
                any(
                    "unknown status" in error
                    for error in invalid_result[
                        "conformance_errors"
                    ]
                ),
                invalid_result["conformance_errors"],
            )

    def test_sync_pins_available_oracle_and_rulings_bulk_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "fixture.txt"
            oracle = root / "oracle.jsonl.gz"
            rulings = root / "rulings.jsonl.gz"
            database = root / "cards.sqlite3"
            source.write_text(RULES_FIXTURE, encoding="utf-8")
            oracle.write_bytes(b"oracle-snapshot")
            rulings.write_bytes(b"rulings-snapshot")
            connection = sqlite3.connect(database)
            connection.execute(
                "CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT)"
            )
            connection.executemany(
                "INSERT INTO metadata(key, value) VALUES (?, ?)",
                [
                    ("schema_version", "1"),
                    ("oracle_source", str(oracle)),
                    ("rulings_source", str(rulings)),
                    ("card_count", "123"),
                    ("ruling_count", "456"),
                    ("scryfall_oracle_updated_at", "oracle-time"),
                    ("scryfall_rulings_updated_at", "rulings-time"),
                ],
            )
            connection.commit()
            connection.close()

            sync_rules_corpus(
                root,
                source_file=source,
                card_db_path=database,
            )
            manifest = json.loads(
                (root / "rules/manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            snapshot = manifest["card_data_snapshot"]
            self.assertTrue(snapshot["available"])
            self.assertEqual(
                hashlib.sha256(b"oracle-snapshot").hexdigest(),
                snapshot["oracle_bulk"]["sha256"],
            )
            self.assertEqual(
                "oracle-time",
                snapshot["oracle_bulk"]["updated_at"],
            )
            self.assertEqual(
                456,
                snapshot["rulings_bulk"]["ruling_count"],
            )

    def test_cli_sync_inventory_verify_and_report_use_local_fixture(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "fixture.txt"
            report = root / "rules-report.md"
            source.write_text(RULES_FIXTURE, encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    0,
                    main(
                        [
                            "rules",
                            "sync",
                            "--root",
                            str(root),
                            "--source-file",
                            str(source),
                        ]
                    ),
                )
            synced = json.loads(output.getvalue())
            self.assertTrue(synced["ok"])

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    0,
                    main(["rules", "inventory", "--root", str(root)]),
                )
            self.assertEqual(11, json.loads(output.getvalue())["rules"])

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    0,
                    main(
                        [
                            "rules",
                            "conformance",
                            "--root",
                            str(root),
                        ]
                    ),
                )
            conformance = json.loads(output.getvalue())
            self.assertEqual(11, conformance["total_cases"])
            self.assertEqual(11, conformance["unreviewed_cases"])

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    0,
                    main(
                        [
                            "rules",
                            "next",
                            "--root",
                            str(root),
                            "--limit",
                            "1",
                        ]
                    ),
                )
            next_case = json.loads(output.getvalue())["next"][0]
            self.assertEqual("unreviewed", next_case["conformance_status"])
            self.assertEqual("inventory_only", next_case["assertion_kind"])

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    0,
                    main(["rules", "verify", "--root", str(root)]),
                )
            self.assertTrue(json.loads(output.getvalue())["ok"])

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    0,
                    main(
                        [
                            "rules",
                            "report",
                            "--root",
                            str(root),
                            "--output",
                            str(report),
                        ]
                    ),
                )
            self.assertIn(
                "Pinned-snapshot completeness: blocked",
                report.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
