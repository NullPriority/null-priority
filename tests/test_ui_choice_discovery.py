"""Offline classifier boundaries. A declaration does not demonstrate legal play."""

import unittest

from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ScalarChoice, SemanticChoiceRequest
from scripts.ui_choice_discovery import discover, dispatch_gaps, grouped_index


class SampleHandler:
    def prepare(self):
        if self.optional:
            return SemanticChoiceRequest("Confirm?", ScalarChoice("confirm", (True, False)))
        return SemanticChoiceRequest("Choose", ScalarChoice("count", value_type="integer"))

    def complete(self, response):
        return response.get("confirm"), response["count"]


class LegacyLifePayment:
    def prepare(self):
        return SemanticChoiceRequest("Pay life", ScalarChoice("life_payment", value_type="int"))

    def complete(self, response):
        return response["life_payment"]


class Automatic(SampleHandler):
    def prepare(self):
        return AutoContinue("Already resolved")


class InvalidRequest(SampleHandler):
    def prepare(self):
        return SemanticChoiceRequest("Choose", kind="new_shape")


class Unknown(SampleHandler):
    def prepare(self):
        return self.forward_to_runtime()


class StructuralDiscoveryTests(unittest.TestCase):
    def test_decisions_include_supplements_and_early_return_routes(self):
        from pathlib import Path
        from scripts.ui_decision_routes import inventory

        result = inventory(Path(__file__).resolve().parents[1])
        self.assertFalse(result["unresolved"])
        routes = result["routes"]
        self.assertLessEqual({"graveyard.order", "scheme.bottom", "trigger.nominate",
                              "exile.pile_choice", "cast.assist", "battle.enter_protector"}, routes.keys())
        for name, route in routes.items():
            self.assertTrue(route["issuers"], name)
            self.assertTrue(route["completions"], name)

    def test_registered_secret_number_is_text_and_completion_is_collective(self):
        operation = "secret_number_extremes"
        handler = default_semantic_choice_registry().handler_for_operation(operation)
        summary = discover(operation, handler, {"text"})
        self.assertEqual(summary["status"], "source_candidate")
        self.assertEqual(summary["variants"][0]["candidate_fields"], [{"name": "number", "control": "text"}])
        self.assertEqual(summary["response_keys_read"], ["number_commitments"])
        self.assertNotIn("browser_verified", str(summary))

    def test_context_probe_distinguishes_unavailable_payment_from_issued_bound(self):
        operation = "plunge_pay_life_look_pick_exile"
        handler = default_semantic_choice_registry().handler_for_operation(operation)
        probe = {"field": "life_payment", "context": {"stage": "pay_life", "max_payable": 20}}
        summary = discover(operation, handler, {"integer", "select"}, probe=probe)
        fields = [field for variant in summary["variants"] for field in variant["candidate_fields"]]
        self.assertIn({"name": "life_payment", "control": "integer"}, fields)
        self.assertNotIn("no_form", discover(operation, handler, {"integer", "select"})["review"])

        # Historical integer receipts relied on the actor context for their bounds.
        legacy = LegacyLifePayment()
        self.assertIn("no_form", discover(operation, legacy, {"integer"})["review"])
        issued = discover(operation, legacy, {"integer"}, probe=probe)
        self.assertEqual([{"name": "life_payment", "control": "integer"}],
                         issued["variants"][0]["candidate_fields"])

    def test_branches_stay_separate_and_dispatch_gaps_remain_visible(self):
        summary = discover("example", SampleHandler(), {"integer"})
        self.assertEqual(summary["response_keys_read"], ["confirm", "count"])
        self.assertIn("unknown_control", summary["review"])
        grouped = grouped_index({"example": {"structure": summary}})
        self.assertEqual(grouped["control_candidates"], {"integer": ["example"], "boolean": ["example"]})
        self.assertEqual(dispatch_gaps('if (control === "integer") return x;', {"boolean", "integer"}), ["boolean"])

    def test_unresolved_automatic_and_broken_producers_do_not_imply_coverage(self):
        for handler, status in ((Unknown(), "unclassified"), (Automatic(), "automatic_path_only_observed"),
                                (InvalidRequest(), "contract_review")):
            with self.subTest(status=status):
                self.assertEqual(discover("example", handler, {})["status"], status)

class OperationIndexTests(unittest.TestCase):
    def test_actual_dispatch_distinguishes_arity_and_parameter_review(self):
        from scripts.ui_interactions import ROOT
        from scripts.ui_operation_index import dispatch_check, dispatcher_calls
        calls = dispatcher_calls(ROOT)
        registry = default_semantic_choice_registry()
        self.assertEqual(dispatch_check(registry.handler_for_operation("public_planar_vote"), calls)["status"], "binds")
        self.assertEqual(set(dispatch_check(SampleHandler(), calls)["incompatible"]), {"prepare", "complete"})

        class Legacy:
            def prepare(self, effect, context):
                raise AssertionError("Signature discovery must not execute handlers")

            def complete(self, effect, response, context):
                raise AssertionError("Signature discovery must not execute handlers")

        verdict = dispatch_check(Legacy(), calls)
        self.assertEqual(verdict["status"], "parameter_review")
        self.assertIn("complete", verdict["review"])
        self.assertFalse(verdict["incompatible"])

    def test_literal_booleans_and_dynamic_targets_are_separate_probes(self):
        registry = default_semantic_choice_registry()
        controls = {"boolean", "select"}
        for op, expected in [("choose_control_recipient", "select"), ("counter_unless_pay", "boolean")]:
            result = discover(op, registry.handler_for_operation(op), controls)
            candidates = {field["control"] for variant in result["variants"] for field in variant["candidate_fields"]}
            self.assertEqual(candidates, {expected}, op)

    def test_group_references_are_unique_and_unknown_joins_fail(self):
        from scripts.ui_operation_index import bind_groups
        item = dict(families=["F02"], operations=["pick"], evidence="Object references")
        groups = {"owners": {"groups": [item]}}
        self.assertEqual(bind_groups({"pick": {}}, groups, {"F02"})["pick"]["families"], ["F02"])
        with self.assertRaisesRegex(ValueError, "Unknown operation"):
            bind_groups({}, groups, {"F02"})
        with self.assertRaisesRegex(ValueError, "Unknown family"):
            bind_groups({"pick": {}}, groups, set())
        with self.assertRaisesRegex(ValueError, "Duplicate operation"):
            bind_groups({"pick": {}}, {**groups, "duplicate": groups["owners"]}, {"F02"})

    def test_unmapped_handlers_stay_visible_and_bindings_do_not_certify_them(self):
        from scripts.ui_operation_index import index_operations
        data = {"families": [{"id": "F02", "operations": []}], "contract_reviews": {}, "variants": []}
        rows = {"unknown": {"dispatch": {"status": "binds"}}}
        report = index_operations(data, rows, {})
        self.assertEqual(report["missing_group_review"], ["unknown"])
        self.assertEqual(rows["unknown"]["family_ids"], [])
        self.assertNotIn("browser_verified", str(rows))


class FallbackReviewTests(unittest.TestCase):
    def test_literal_fallback_and_indirect_contexts_remain_distinct(self):
        from scripts.ui_order_review import scan

        source = """
def issue(host, actor):
    host.permissions.issue(kind="sample", allowed_actions=["choose"],
                           payload_by_actor={actor: {"refs": ["private-marker"]}})
    host.permissions.issue(kind="sample", allowed_actions=["choose"],
                           payload_by_actor={actor: {**payload, "refs": []}})
    host.permissions.issue(kind="sample", allowed_actions=["choose"],
                           payload_by_actor={actor: {"legal_actions": actions}})
"""
        sites = scan(source, "sample.py")
        self.assertEqual([key for key, _ in sites], ["fallback_sites", "indirect_sites"])
        self.assertNotIn("private-marker", str(sites))

    def test_array_field_is_not_an_options_list(self):
        from scripts.ui_order_review import scan

        source = """
x = {"choice_schema": {"order": [row.id for row in cards]}}
y = {"choice_schema": {"field": "card", "legal_refs": ["x"]}}
z = {"choice_schema": {"cast_options": [{"id": "cast"}]}}
"""
        sites = scan(source, "sample.py")
        self.assertEqual([row["field"] for key, row in sites if key == "list_descriptors"], ["order"])

    def test_same_field_has_no_authority_on_an_unrelated_decision(self):
        from scripts.ui_order_review import probe

        schema = {"order": ["private-ref-one", "private-ref-two"]}
        correct = probe("draw.library_bottom", "order", "order", {}, schema=schema, ordered=True)
        self.assertEqual(correct["status"], "field_found")
        other = probe("unknown", "order", "order", {}, schema=schema, ordered=True)
        self.assertEqual(other["status"], "missing_or_undelegated_field")
        self.assertNotIn("private-ref-one", str(other))
