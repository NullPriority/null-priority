from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.activation_usage import (
    ActivationLimit, ActivationUsageError, activation_usage_verdict,
    commit_activation_usage, reset_copied_activation_usage,
)
from quorune.rules.activation import availability
from quorune.rules.activation_counter_cost import SourceCounterRemovalCost


class ActivationLimits(TestCase):
    def test_donor_reset_is_atomic_and_scoped(self):
        card = SimpleNamespace(annotations={})
        args = dict(limit=ActivationLimit.TWICE_PER_TURN, turn_sequence=3)
        for donor in ("left", "right"):
            for _ in range(2):
                commit_activation_usage(card, ability_id=donor, **args)
        card.annotations["exhaust_activations"] = ["left", "left"]
        original = deepcopy(card.annotations)
        with self.assertRaises(ActivationUsageError):
            reset_copied_activation_usage(card, ability_ids=["left"])
        self.assertEqual(original, card.annotations)
        del card.annotations["exhaust_activations"]
        reset_copied_activation_usage(card, ability_ids=["left"])
        self.assertTrue(activation_usage_verdict(card, ability_id="left", **args).available)
        self.assertFalse(activation_usage_verdict(card, ability_id="right", **args).available)

    def test_invalid_turn_marks_do_not_reopen_allowance(self):
        for marks in ({"once_per_turn_activations": {"id": -1}},
                      {"second_boast_activations": {"id": 3}}):
            card = SimpleNamespace(annotations=deepcopy(marks))
            with self.assertRaises(ActivationUsageError):
                commit_activation_usage(card, ability_id="id",
                                        limit=ActivationLimit.TWICE_PER_TURN, turn_sequence=3)
            self.assertEqual(marks, card.annotations)

    def test_loyalty_reserved_before_additional_cost(self):
        host = SimpleNamespace(_loyalty_cost_modifier_present=lambda: False)
        card = SimpleNamespace(counters={"loyalty": 2}, zone="battlefield",
                               phased_out=False, logical_object_id="walker")
        with patch.object(availability, "_main_phase_timing", return_value=True), patch.object(
            availability, "loyalty_usage_block", return_value=None
        ):
            for cost in (SourceCounterRemovalCost("loyalty", 1),
                         SourceCounterRemovalCost(None, 1, 2)):
                ability = SimpleNamespace(loyalty_delta=-2, source_counter_removal_cost=cost)

                def check():
                    return availability._loyalty_availability(host, "A", card, ability)

                card.counters = {"loyalty": 2}
                self.assertEqual("unpayable", check()[0])
                card.counters["charge"] = 1
                if cost.schema_version == 2:
                    self.assertIsNone(check())
                else:
                    self.assertEqual("unpayable", check()[0])
                card.counters = {"loyalty": 3}
                self.assertIsNone(check())
                self.assertEqual({"loyalty": 3}, card.counters)
                card.counters["loyalty"] = "3"
                self.assertEqual("unresolved", check()[0])
