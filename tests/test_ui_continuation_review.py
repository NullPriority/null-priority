"""Review registered call sites without running any handler or using real payloads."""

import json
import unittest

from quorune.semantic_choices.model import automatic_preparation as automatic_step
from scripts.ui_continuation_review import review


def first_read(value):
    return value.get("private-marker")


class Direct:
    def complete(self, arbitrary_name, response, query):
        return arbitrary_name["private-marker"]


class DirectFallback:
    def complete(self, continuation, response, query):
        return tuple(value for value in continuation.get("private-marker") or ())


class Delegates:
    def complete(self, effect, response, query):
        return first_read(effect)


class Typed:
    def complete(self, effect, response, query):
        return effect.effect.get("private-marker"), response.get("choice")


class Conditional:
    def complete(self, arg, response, query):
        if isinstance(arg, dict):
            return arg.get("private-marker")
        return arg.effect


class Rebound:
    def complete(self, effect, response, query):
        effect = response
        return effect.get("private-marker")


class Automatic(Direct):
    def prepare(self, effect, context):
        from quorune.semantic_choices.model import AutoContinue, SemanticChoicePreparation
        return SemanticChoicePreparation(request=None, continuation_effect=effect,
                                         auto_continue=AutoContinue("Automatic"))


class AutomaticProtocol(Direct):
    def prepare(self, effect, context):
        return automatic_step(reason="Automatic", continuation_effect=effect)


class InvalidAutomaticProtocol(Direct):
    def prepare(self, effect, context):
        return automatic_step(continuation_effect=effect)


class ShadowedAutomaticProtocol(Direct):
    def prepare(self, automatic_step, context):
        return automatic_step(reason="An arbitrary parameter")


class Unknown:
    @property
    def complete(self):
        raise AssertionError("Descriptor must never run")


class ContinuationReviewTests(unittest.TestCase):
    def test_reads_follow_position_and_helpers_without_payload_keys(self):
        for cls, expected in ((Direct, "direct_mapping_read"), (DirectFallback, "direct_mapping_read"),
                              (Delegates, "helper_mapping_read"),
                              (Conditional, "conditional_mapping_read"), (Typed, "typed_access"),
                              (Rebound, "uncertain"), (Unknown, "uncertain")):
            with self.subTest(owner=cls.__name__):
                result = review(cls())
                self.assertEqual(expected, result["status"])
                self.assertNotIn("private-marker", json.dumps(result))

    def test_auto_continuation_keeps_dormant_mapping_read_separate(self):
        result = review(Automatic())
        self.assertEqual(result["status"], "skipped_no_input")
        self.assertIn("automatic", result["route_exceptions"])
        self.assertEqual(result["reads"][0]["access"], "subscript")

    def test_canonical_automatic_protocol_retains_dormant_read_evidence(self):
        result = review(AutomaticProtocol())
        self.assertEqual(result["status"], "skipped_no_input")
        self.assertIn("automatic", result["route_exceptions"])
        self.assertEqual(result["reads"][0]["access"], "subscript")
        for handler in (InvalidAutomaticProtocol(), ShadowedAutomaticProtocol()):
            with self.subTest(handler=type(handler).__name__):
                result = review(handler)
                self.assertEqual(result["status"], "direct_mapping_read")
                self.assertNotIn("automatic", result["route_exceptions"])

    def test_production_dispatch_passes_the_typed_object_not_its_effect(self):
        import ast
        from scripts.ui_continuation_review import ROOT
        path = ROOT / "quorune/semantic_choices/engine_coordination.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        complete = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                        and node.name == "_complete_registered_semantic_choice")
        calls = [node for node in ast.walk(complete)
                 if isinstance(node, ast.Call) and ast.unparse(node.func) == "handler.complete"]
        self.assertTrue(calls)
        self.assertEqual({ast.unparse(call.args[0]) for call in calls}, {"continuation"})
        from quorune.semantic_choices.model import SemanticChoiceContinuation
        self.assertFalse(hasattr(SemanticChoiceContinuation, "get"))
        self.assertFalse(hasattr(SemanticChoiceContinuation, "__getitem__"))
