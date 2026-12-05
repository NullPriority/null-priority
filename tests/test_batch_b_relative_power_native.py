"""Original native relative-power boundary and preserved comparison witnesses."""
from dataclasses import replace
import unittest

from quorune.relative_power_target import (
    CREATURE_POWER_PREDICATE, GREATER_CREATURE_POWER_PREDICATE, MANA_VALUE_LT_POWER,
    MANA_VALUE_LE_POWER, RelativePowerSourceSnapshot, RelativePowerTargetCondition,
    RelativePowerTargetError, RelativePowerDepartureSnapshot, pin_relative_power_source_departures,
)


class RelativePowerNativeWitnesses(unittest.TestCase):
    def test_greater_and_existing_less_compare_current_or_last_known_exactly(self):
        source = RelativePowerSourceSnapshot("object", "incarnation", "ref", 5)
        greater = RelativePowerTargetCondition(source, kind=GREATER_CREATURE_POWER_PREDICATE)
        less = RelativePowerTargetCondition(source, kind=CREATURE_POWER_PREDICATE)
        self.assertTrue(greater.permits(target_power=4, current_source_power=3))
        self.assertFalse(greater.permits(target_power=3, current_source_power=3))
        self.assertFalse(greater.permits(target_power=4, current_source_power=3, use_last_known=True))
        self.assertTrue(greater.permits(target_power=6, current_source_power=None, use_last_known=True))
        self.assertTrue(greater.permits(target_power=1, current_source_power=None))
        self.assertFalse(greater.permits(target_power=0, current_source_power=None))
        self.assertTrue(less.permits(target_power=2, current_source_power=3))
        self.assertFalse(less.permits(target_power=3, current_source_power=3))
        self.assertEqual(greater, RelativePowerTargetCondition.from_dict(greater.to_dict()))
        with self.assertRaises(RelativePowerTargetError):
            greater.permits(target_power=True, current_source_power=3)
        with self.assertRaises(RelativePowerTargetError):
            replace(greater, schema_version=True)

    def test_existing_mana_value_comparisons_and_nonfinite_rejection(self):
        source = RelativePowerSourceSnapshot("object", "incarnation", "ref", 3)
        less = RelativePowerTargetCondition(source, kind=MANA_VALUE_LT_POWER)
        at_most = RelativePowerTargetCondition(source, kind=MANA_VALUE_LE_POWER)
        self.assertFalse(less.permits_mana_value(mana_value=3, current_source_power=3, use_last_known=False))
        self.assertTrue(at_most.permits_mana_value(mana_value=3, current_source_power=3, use_last_known=False))
        self.assertTrue(less.permits_mana_value(mana_value=2, current_source_power=None, use_last_known=True))
        for invalid in (True, -1, float("inf"), float("nan")):
            with self.subTest(invalid=invalid), self.assertRaises(RelativePowerTargetError):
                less.permits_mana_value(mana_value=invalid, current_source_power=3, use_last_known=False)

    def test_departure_pins_only_the_original_source_incarnation(self):
        source = RelativePowerSourceSnapshot("object", "incarnation", "ref", 3)
        condition = RelativePowerTargetCondition(source, kind=GREATER_CREATURE_POWER_PREDICATE)
        class Item:
            context = {"target_schema_override": {"groups": [
                {"predicate": GREATER_CREATURE_POWER_PREDICATE, "resolution_condition": condition.to_dict()}]}}
        item = Item()
        self.assertEqual(0, pin_relative_power_source_departures([item],
            [RelativePowerDepartureSnapshot("object", "different", 8)]))
        self.assertEqual(1, pin_relative_power_source_departures([item],
            [RelativePowerDepartureSnapshot("object", "incarnation", 8)]))
        pinned = RelativePowerTargetCondition.from_dict(item.context["target_schema_override"]["groups"][0]["resolution_condition"])
        self.assertTrue(pinned.permits(target_power=9, current_source_power=None, use_last_known=True))
        self.assertFalse(pinned.permits(target_power=8, current_source_power=None, use_last_known=True))
