from types import SimpleNamespace
import unittest

from quorune.semantic_choices.model import (
    SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame,
)
from quorune.semantic_choices.token_and_copy import FabricateChoiceHandler


class FabricateIdentityTests(unittest.TestCase):
    def setUp(self):
        self.handler = FabricateChoiceHandler()
        self.identity = "private-incarnation"
        self.context = SimpleNamespace(
            actor="A", stack_ref="S", stack_label="Fabricate", source_ref="C",
            source_logical_object_id=self.identity, query=self,
        )

    def object(self, ref, *, zones):
        self.assertEqual((ref, zones), ("C", ("battlefield",)))
        return SimpleNamespace(zone="battlefield", logical_object_id=self.identity)

    def prepare(self):
        prepared = self.handler.prepare({"amount": 2}, self.context)
        self.assertNotIn("private-incarnation", str(prepared.request.public_context))
        return SemanticChoiceContinuation(
            self.handler.handler_id, 1, "S", prepared.continuation_effect,
            (), None, "test", SemanticChoiceFrame("test", 1, "S", 0, "A"),
        )

    def test_return_before_prompt(self):
        self.identity = "returned"
        pending = self.prepare()
        self.assertEqual(("token",), tuple(pending.effect["_legal_values"]))
        self.assert_token_only(pending)

    def assert_token_only(self, pending):
        before = pending.to_dict()
        with self.assertRaises(SemanticChoiceError):
            self.handler.complete(pending, {"choice": "counter"}, self)
        self.assertEqual(before, pending.to_dict())
        token, = self.handler.complete(pending, {"choice": "token"}, self).intents
        self.assertEqual(("Servo", 2), (token.name, token.quantity))

    def test_replay_and_return_after_prompt(self):
        saved = self.prepare().to_dict()
        pending = SemanticChoiceContinuation.from_dict(saved)
        self.assertEqual(saved, pending.to_dict())
        counter, = self.handler.complete(pending, {"choice": "counter"}, self).intents
        self.assertEqual((("C",), 2), (counter.object_refs, counter.amount))
        self.identity = "returned"
        self.assert_token_only(pending)

    def test_legacy_unbound_choice(self):
        saved = self.prepare().to_dict()
        del saved["effect"]["_source_logical_object_id"]
        self.assert_token_only(SemanticChoiceContinuation.from_dict(saved))
