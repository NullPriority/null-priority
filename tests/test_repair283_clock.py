import unittest
from dataclasses import replace

from quorune import continuous_effects as ce


class ClockTests(unittest.TestCase):
    def setUp(self):
        identity = ce.ContinuousObjectIdentity("body", "first")
        self.static = ce.ContinuousEffect(
            "z", "body", ce.Layer.POWER_TOUGHNESS, "7b", 1,
            (ce.ContinuousOperation("set_power_toughness", [3, 3]),),
            origin=ce.ContinuousEffectOrigin.STATIC_ABILITY,
            relation=ce.ContinuousEffectRelation.SOURCE_OBJECT, related_object=identity,
        )
        self.setter = ce.ContinuousEffect(
            "a", "spell", ce.Layer.POWER_TOUGHNESS, "7b", 1,
            (ce.ContinuousOperation("set_power_toughness", [6, 6]),),
            origin=ce.ContinuousEffectOrigin.RESOLUTION,
            duration=ce.ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(identity,),
        )

    def test_tied_setters(self):
        for pair in ((self.static, self.setter), (self.setter, self.static)):
            for incarnation, expected, keys in (
                ("first", 6, ("z", "a")), ("second", 1, ()), ("first", 6, ("z", "a")),
            ):
                result = ce.evaluate_continuous_effects(
                    ce.CharacteristicState("Body", power=1, toughness=1), pair,
                    context=dict(zone="battlefield", object_id="body", logical_object_id=incarnation),
                )
                self.assertEqual(result.applied_effects, keys)
                self.assertEqual(result.characteristics["power"], expected)

    def test_stale_self_relation(self):
        other = replace(self.static, related_object=ce.ContinuousObjectIdentity("body", "second"))
        ordered, cycles = ce.order_continuous_effects((other, self.setter))
        self.assertEqual(ordered, [self.setter, other])
        self.assertFalse(cycles)
