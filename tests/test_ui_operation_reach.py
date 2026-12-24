"""Bounded operation joins must not borrow evidence across compiler layers."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.ui_operation_reach import capability_gate, operations_in, program_summary, report, wire_index


class BrowserObservations(unittest.TestCase):
    @staticmethod
    def example():
        offer = {"kind": "semantic.choice", "operation": "select_item", "controls": ["ref"], "duplicate": True}
        result = {"status": "passed", "annotations": [{"type": "issued-action-v1", "description": json.dumps(offer)}]}
        run = {"status": "expected", "projectName": "firefox", "expectedStatus": "passed", "results": [result]}
        spec = {"file": "interaction-item-live.spec.ts", "line": 17, "tags": ["interaction-live"], "tests": [run]}
        return {"suites": [{"specs": [spec]}]}, run

    def test_only_the_clean_live_observation_is_retained(self):
        from scripts.ui_command_evidence import summarize
        document, run = self.example()
        run["results"][0]["stdout"] = ["private-marker"]
        report = summarize(document, {"select_item": {}})
        self.assertEqual(report["operations"]["select_item"][0]["browser"], "firefox")
        self.assertEqual(report["controls"], {"ref": 1})
        self.assertNotIn("private-marker", json.dumps(report))
        for key, bad in [("status", "flaky"), ("expectedStatus", "failed"), ("projectName", "other")]:
            document, run = self.example()
            run[key] = bad
            self.assertFalse(summarize(document, {"select_item": {}})["operations"])

    def test_only_keys_present_in_accepted_envelopes_count_as_submitted(self):
        from scripts.ui_command_evidence import summarize
        document, run = self.example()
        offer = run["results"][0]["annotations"][0]
        original = json.loads(offer["description"])
        legacy = summarize(document, {})
        self.assertEqual((1, {}), (legacy["legacy_offers"], legacy["submitted"]))
        offer.update(type="issued-action-v2", description=json.dumps({**original, "submitted": ["targets"]}))
        current = summarize(document, {})
        self.assertEqual((0, {"targets": 1}), (current["legacy_offers"], current["submitted"]))
        self.assertEqual(current["controls"], {"ref": 1})
        for bad in ({"card_name": "hidden"}, "text", ["101"], [None]):
            offer["description"] = json.dumps({**original, "submitted": bad})
            with self.assertRaises(ValueError):
                summarize(document, {})

    def test_synthetic_unmatched_and_malformed_rows_do_not_certify_operations(self):
        from scripts.ui_command_evidence import summarize
        document, run = self.example()
        self.assertEqual(summarize(document, {"other": {}})["operations"], {})
        run["results"][0]["annotations"][0]["description"] = json.dumps({"choices": {"number": "hidden"}})
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            summarize(document, {})
        document["suites"][0]["specs"][0]["file"] = "interaction-lab.spec.ts"
        self.assertFalse(summarize(document, {})["cases"])


class OperationReachTests(unittest.TestCase):
    def test_only_exact_operation_ids_join_and_nested_matches_stay_distinct(self):
        effects = [{"op": "choose", "caption": "choose_more",
                    "then": [{"op": "choose_more"}]}, {"op": "choose_more_extra"}]
        self.assertEqual(list(operations_in(effects, {"choose", "choose_more"})), [
            ("choose", "effects[0]", True), ("choose_more", "effects[0].then[0]", False),
        ])

    def test_mode_specific_choice_is_not_an_unconditional_effect(self):
        schema = {"modes": {"second": {"effects": [{"op": "remove_chosen_counter"}]}}}
        self.assertEqual(list(operations_in([], {"remove_chosen_counter"}, schema)), [
            ("remove_chosen_counter", "target_schema.modes.second.effects[0]", False),
        ])

    def test_wire_declaration_without_lowerable_flag_remains_only_a_candidate(self):
        spec = {"schema_version": 1, "handlers": [{
            "handler_id": "example", "card_name": "Front // Back", "face_name": "Back",
            "nodes": [{"template_id": "example.v1", "capability_deps": ["dependency"],
                       "effects": [{"op": "choose"}]}],
        }]}
        with TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "sample.json").write_text(json.dumps(spec), encoding="utf-8")
            rows = wire_index({"choose", "unrelated"}, path)
        self.assertFalse(rows["choose"][0]["declared_lowerable"])
        self.assertEqual(rows["choose"][0]["face"], "Back")
        self.assertEqual(rows["unrelated"], [])

    def test_trusted_ability_does_not_promote_the_whole_program(self):
        record = SimpleNamespace(name="Example", oracle_id="id", legalities={"commander": "legal"})
        ability = SimpleNamespace(ability_id="A", event="resolve", active_zone="stack",
                                  trust_level="trusted", requires_arbiter=False, handlers=[], target_schema=None,
                                  effects=[{"op": "choose", "private": "never export"}])
        program = SimpleNamespace(abilities=[ability], semantic_hash="compile", residuals=[{}], trust_closure={
            "trusted": False, "strict_capability_ready": False, "trust_basis": "blocked",
            "blockers": ["residual"], "fingerprint": "closure",
        })
        result = program_summary(record, program, {"choose"})
        self.assertFalse(result["trusted"])
        self.assertEqual(result["operations"][0]["ability_id"], "A")
        self.assertNotIn("never export", json.dumps(result))

    def test_absent_dependencies_do_not_count_as_verified(self):
        self.assertNotEqual(capability_gate(None, None), capability_gate(None, []))
        self.assertNotEqual(capability_gate(None, [])["status"], "trusted")

    def test_real_declared_wire_and_verified_capability_are_not_commands(self):
        rows = {"p2_b3_47_jailbreak": {"capability_dependencies": [
            "spell.jailbreak.opponent_reanimate_reflexive_return"]}}
        result = report(rows)
        self.assertEqual(result["snapshot"]["status"], "not_checked")
        row = result["operations"]["p2_b3_47_jailbreak"]
        self.assertTrue(any(entry["card"] == "Jailbreak" for entry in row["wire"]))
        self.assertEqual(row["programs"], [])
        self.assertEqual(row["command_reach"], "unverified")
