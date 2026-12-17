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
