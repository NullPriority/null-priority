"""CR 905 exclusion integrity and deck metadata controls, not draft gameplay."""
import unittest

from quorune.deck import DeckDefinition, parse_moxfield_json
from scripts import nightly_rules as gate


class ConspiracyDraftScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = gate.ROOT / "rules"
        index = gate.read(root / "rule-index.json")
        cls.source = index["source_sha256"]
        cls.rules = gate.indexed(
            [r for r in index["rules"] if r["section"]["id"] == "905"], "rule_id"
        )
        doc = gate.read(root / "profile-applicability.json")
        cls.rows = [r for r in doc["entries"] if r["rule_id"] in cls.rules]
        cls.document = {**doc, "entries": cls.rows}

    def test_draft_exclusions_preserve_global_inventory_and_dependencies(self):
        groups = {
            "905": ("905.1", "905.2", "905.3", "905.4", "905.5", "905.6"),
            "905.1": ("905.1a", "905.1b", "905.1c", "905.1d"),
            "905.2": ("905.2a", "905.2b", "905.2c"),
            "905.4": ("905.4a",),
        }
        expected = {"905": [], **{k: [p] for p, keys in groups.items() for k in keys}}
        self.assertEqual(expected, {k: r["dependency_ids"] for k, r in self.rules.items()})
        audit = gate.applicability(self.rules, self.document, {}, self.source)
        self.assertEqual({"reviewed": 15, "proposed": 15, "roots": [], "gaps": {}}, audit)
        for row in self.rows:
            with self.subTest(rule=row["rule_id"]):
                self.assertEqual("outside", row["scope"])
                self.assertIn("draft", row["rationale"].lower())
                self.assertFalse(gate.active(row, ["multiplayer", "command_zone", "draft"]))
        cases = gate.read(gate.ROOT / "rules/conformance-cases.json")["cases"]
        selected = [c for c in cases if c["rule_id"] in expected]
        global_result = gate.evaluate(list(self.rules.values()), selected, set(), locations={})
        self.assertEqual(15, global_result["inventory"])
        self.assertEqual(15, global_result["accounted"])
        self.assertEqual(0, global_result["verified"])
        self.assertEqual(set(expected), set(global_result["gaps"]))
        for parent, children in groups.items():
            for child in children:
                self.assertIn(f"dependency:{parent}", global_result["gaps"][child])

    def test_missing_or_reactivated_exclusion_fails_closed(self):
        self.assertEqual(15, len(self.rows))
        for row in self.rows:
            key = row["rule_id"]
            rest = [r for r in self.rows if r["rule_id"] != key]
            for replacement, issue in (
                ([], "scope_unknown"),
                ([{**row, "predicate": "always"}], "invalid_exclusion"),
                ([{**row, "text_sha256": "0" * 64}], "stale_scope"),
                ([{**row, "review": ""}], "independent_review_required"),
            ):
                with self.subTest(rule=key, issue=issue):
                    doc = {**self.document, "entries": rest + replacement}
                    audit = gate.applicability(self.rules, doc, {}, self.source)
                    self.assertEqual(14, audit["reviewed"])
                    self.assertIn(issue, audit["gaps"][key])

    def test_missing_draft_case_is_distinct_from_a_reviewed_profile_exclusion(self):
        cases = gate.read(gate.ROOT / "rules/conformance-cases.json")["cases"]
        selected = [row for row in cases if row["rule_id"] in self.rules]
        for key in self.rules:
            with self.subTest(key=key):
                partial = [row for row in selected if row["rule_id"] != key]
                report = gate.evaluate(list(self.rules.values()), partial, set(), locations={})
                self.assertEqual((15, 14), (report["inventory"], report["accounted"]))
                self.assertIn("missing_case", report["gaps"][key])
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            gate.evaluate(list(self.rules.values()), selected + [selected[0]], set(), locations={})

    def test_heading_matches_the_pinned_conspiracy_draft_section(self):
        self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                         self.source)
        self.assertEqual("Conspiracy Draft", self.rules["905"]["heading"])
        for row in self.rules.values():
            self.assertEqual({"id": "905", "title": "Conspiracy Draft"}, row["section"])
            self.assertEqual(self.source, row["source_sha256"])

    def test_duplicate_and_cross_bound_scope_records_cannot_supply_review(self):
        first, second, *rest = self.rows
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            gate.applicability(self.rules, {**self.document, "entries": self.rows + [first]},
                               {}, self.source)
        swapped = [{**first, "review": second["review"]},
                   {**second, "review": first["review"]}, *rest]
        audit = gate.applicability(self.rules, {**self.document, "entries": swapped},
                                   {}, self.source)
        self.assertEqual(13, audit["reviewed"])
        for row in first, second:
            self.assertIn("independent_review_required", audit["gaps"][row["rule_id"]])


class DraftFormatImportTests(unittest.TestCase):
    @staticmethod
    def boards():
        return {"commanders": [{"name": "Azami, Lady of Scrolls", "quantity": 1}],
                "mainboard": [{"name": "Island", "quantity": 99}]}

    def test_equivalent_declarations_keep_inner_metadata_and_absent_format_is_optional(self):
        original = {"format": " Commander ", "id": "inner", **self.boards()}
        parsed = parse_moxfield_json({"format": "COMMANDER", "data": original})
        self.assertEqual({"format": " Commander ", "id": "inner"}, parsed.metadata)
        self.assertIsNone(parsed.commander_format_issue())
        self.assertEqual(parsed.to_dict(), DeckDefinition.from_dict(
            {**parsed.to_dict(), "format": "commander"}).to_dict())
        self.assertNotIn("format", parse_moxfield_json({"deck": self.boards()}).metadata)

    def test_unrecognized_wrapper_falls_back_only_when_no_boards_were_parsed(self):
        raw = {"deck": {}, "data": {"format": "Conspiracy Draft", **self.boards()}}
        self.assertIn("declares format", parse_moxfield_json(raw).commander_format_issue())
        preferred = {"deck": {"format": "Commander", **self.boards()}, "data": raw["data"]}
        deck = parse_moxfield_json(preferred)
        self.assertEqual("Commander", deck.metadata["format"])
        self.assertIsNone(deck.commander_format_issue())
