"""Payment through the semantic choice handler and placement through the real intent owner."""
from types import SimpleNamespace
from unittest import TestCase

from quorune.announced_counter_allocation import (
    COUNTER_ALLOCATION_FIELD, announce_counter_allocation, bind_announced_counter_allocation,
)
from quorune.rules.departing_x_reflexive import COUNTER_VERSION, instruction
from quorune.rules.paid_counter_slots import counter_child
from quorune.semantic_choices.departure_x_payment import DepartingXPaymentHandler
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.counter_placement_handlers import FixedCounterPlacementTargetSetHandler


class PaidCounterPaymentTests(TestCase):
    def complete(self, response, *, amount=False):
        effect = {**instruction(COUNTER_VERSION), "player": "A"}
        if amount:
            effect.update(stage="amount", maximum=7)
        continuation = SimpleNamespace(effect=effect, semantic_frame=SimpleNamespace(controller="A"),
                                       stack_ref="S1", note="Counter payment")
        return DepartingXPaymentHandler().complete(continuation, response, SimpleNamespace(active_seats=("A", "B")))

    def test_decline_and_paid_zero_have_different_consequences(self):
        self.assertFalse(self.complete({"choice": "decline"}).intents)
        consequence, = self.complete({"x": 0}, amount=True).intents
        self.assertEqual(0, consequence.amount)
        self.assertIsNone(counter_child(consequence.amount).target_schema)
        for value in (-1, True, 8):
            with self.assertRaises(SemanticChoiceError):
                self.complete({"x": value}, amount=True)

    def test_payment_and_partial_resolution_reach_counter_intent(self):
        payment, consequence = self.complete({"x": 7}, amount=True).intents
        self.assertEqual({"GENERIC": 14}, dict(payment.requirements))
        self.assertEqual(7, consequence.amount)
        child = counter_child(consequence.amount).to_dict()
        schema = child["target_schema"]
        context = announce_counter_allocation(schema, ["A1", "B2", "B3"],
            {COUNTER_ALLOCATION_FIELD: {"A1": 1, "B2": 2, "B3": 4}}, trigger_creation=True)
        context.update(event="trigger.reflexive", reflexive_parent="S1", paid_counter_x=7,
                       target_schema_override=schema, targets_revalidated=True)
        item = SimpleNamespace(context=context, targets=["A1", None, "B3"])
        effect = bind_announced_counter_allocation(child["effects"][0], item)
        effect.update(cards=["A1", "B3"], source="A1")
        plan = FixedCounterPlacementTargetSetHandler().lower(
            effect, SimpleNamespace(actor="A", default_reason="Counter test"))
        intent, = plan.intents
        self.assertEqual({"A1": 1, "B3": 4}, dict(intent.target_shares))
        self.assertEqual(3, intent.resolution_allocation_version)
        item.targets = ["A1", None, "A1"]
        with self.assertRaises(ValueError):
            bind_announced_counter_allocation(child["effects"][0], item)
