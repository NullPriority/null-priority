import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_repair285_dice as mixed
from quorune.rules import night_shift_dice as night
from quorune.semantic_choices.scalar import ChooseOptionHandler
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError


class StoredTests(unittest.TestCase):
    def setUp(self):
        self.case = mixed.MixedTests()
        self.case.setUp()
        self.resolve = self.case.resolve
        self.resolve(dict(self.case.store, kinds=[6, 8, 6, 6]))
        self.before = self.case.f.read()
        self.case.f.command("S2")
        self.item = self.case.host.state.stack[-1]
        self.effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        self.offer = self.resolve(self.effect)

    def branch(self, offer, choice):
        self.assertEqual("B", offer["player"])
        handler = ChooseOptionHandler()
        ctx = SemanticChoiceContext("B", "S2", "B", "Stored", "C1", None, "stored", 1, Mock())
        prep = handler.prepare(offer, ctx)
        self.assertNotIn("private", str(prep.request.public_context))
        continuation = SimpleNamespace(stack_ref="S2", effect=prep.continuation_effect)
        result = handler.complete(continuation, {"choice": choice}, ctx.query)
        branch, = result.prepend_effects
        return dict(branch)

    def test_repair286_stored_StoredTests_subset(self):
        first = self.branch(self.offer, "2")
        offer = self.resolve(first)
        with self.assertRaises(SemanticNodeError):
            self.resolve(first)
        with self.assertRaises(SemanticChoiceError):
            self.branch(offer, "2")
        for slot in ("0", "1"):
            offer = self.resolve(self.branch(offer, slot))
        finish = self.branch(offer, "finish")
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=4):
            self.assertIsNone(self.resolve(finish))
        after = self.case.f.read()
        self.assertEqual([(6, 4), (8, 4), (6, 4)], [(s.sides, s.value) for s in after.slots[:3]])
        self.assertEqual(self.before.slots[3], after.slots[3])
        self.assertEqual(2, self.case.host._dispatch_semantic_event.call_count)
        with self.assertRaises(SemanticNodeError):
            self.resolve(finish)

    def test_reject_injected_answer(self):
        command = self.case.f.command("S3")
        item = self.case.host.state.stack[-1]
        item.context["stored_dice_answer"] = dict(
            instruction=command.to_dict(), actor="B", selected=[1],
        )
        before = json.dumps(item.context, sort_keys=True)
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die") as sampler:
            with self.assertRaises(SemanticNodeError):
                self.resolve(self.effect)
            sampler.assert_not_called()
        self.assertEqual(before, json.dumps(item.context, sort_keys=True))
        self.assertEqual(self.before, self.case.f.read())

    def test_retention_resume(self):
        offer = self.resolve(self.branch(self.offer, "1"))
        finish = self.branch(offer, "finish")
        with (patch.object(mixed.retained, "_active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=3)):
            tie = self.resolve(finish)
            self.item.context = json.loads(json.dumps(self.item.context))
            with self.assertRaises(SemanticNodeError):
                self.resolve(finish)
            self.assertEqual(self.before, self.case.f.read())
            branch, = tie["then_by_choice"]["die:2"]
            self.assertIsNone(self.resolve(branch))
        self.assertEqual(3, self.case.f.read().slots[1].value)
        self.assertEqual(self.before.revision + 1, self.case.f.read().revision)
        self.assertNotIn("stored_dice_answer", self.item.context)
        self.assertNotIn("stored_dice_selection_v1", self.item.context)

    def test_repair286_stored_StoredTests_decline(self):
        finish = self.branch(self.offer, "finish")
        self.item.controller = "A"
        with self.assertRaises(SemanticNodeError):
            self.resolve(finish)
        self.item.controller = "B"
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die") as sampler:
            self.assertIsNone(self.resolve(finish))
            sampler.assert_not_called()
        self.assertEqual(self.before, self.case.f.read())
        self.assertNotIn("stored_dice_answer", self.item.context)

    def test_adjust(self):
        offer = self.resolve(self.branch(self.offer, "1"))
        finish = self.branch(offer, "finish")
        source = SimpleNamespace(ref="paid", logical_object_id="private", annotations={}, printed_name="Paid")
        with (patch.object(night, "_available_adjustments",
                           side_effect=lambda *_: () if source.annotations else (source,)),
              patch.object(night, "available_life_for_payment", return_value=2),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=4)):
            payment = self.resolve(finish)
            self.assertEqual([1], self.item.context["stored_dice_answer"]["selected"])
            self.item.context = json.loads(json.dumps(self.item.context))
            branch, = payment["then_by_choice"]["paid:die:1:+1"]
            self.assertIsNone(self.resolve(branch))
        self.assertEqual(5, self.case.f.read().slots[1].value)
        self.case.host.pay_life_intent.assert_called_once()
        self.assertNotIn("stored_dice_answer", self.item.context)
