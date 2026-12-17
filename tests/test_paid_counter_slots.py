from types import SimpleNamespace
from unittest import TestCase

from quorune.announced_counter_allocation import COUNTER_ALLOCATION_FIELD, announce_counter_allocation
from quorune.rules.paid_counter_slots import counter_child, surviving_shares


class PaidCounterSlotsTests(TestCase):
    def test_revalidated_reflexive_target_does_not_inherit_lost_share(self):
        schema = counter_child(7).to_dict()["target_schema"]
        self.assertNotIn("controller_relation", schema["groups"][0])
        self.assertEqual(["elf"], schema["groups"][0]["subtypes_any"])
        context = announce_counter_allocation(schema, ["A", "B", "C"],
            {COUNTER_ALLOCATION_FIELD: {"C": 2, "A": 1, "B": 4}}, trigger_creation=True)
        context.update(event="trigger.reflexive", reflexive_parent="S1", paid_counter_x=7,
                       target_schema_override=schema, targets_revalidated=True)
        item = SimpleNamespace(context=context, targets=["A", None, "C"])
        self.assertEqual({"A": 1, "C": 2}, surviving_shares(item, 7))
        context["paid_counter_x"] = 8
        with self.assertRaises(ValueError):
            surviving_shares(item, 7)

    def test_rejects_bad_announcement(self):
        schema = counter_child(4).to_dict()["target_schema"]
        self.assertIsNone(counter_child(0).target_schema)
        for shares in ({"A": 0, "B": 4}, {"A": 2, "B": 1}, {"A": True, "B": 3}, {"A": 4}):
            with self.assertRaises(ValueError):
                announce_counter_allocation(schema, ["A", "B"], {COUNTER_ALLOCATION_FIELD: shares},
                                            trigger_creation=True)
        with self.assertRaises(ValueError):
            announce_counter_allocation(schema, ["A"], {COUNTER_ALLOCATION_FIELD: {"A": 4}},
                                        trigger_creation=False)
