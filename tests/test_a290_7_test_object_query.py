import unittest
from types import SimpleNamespace
from quorune.object_query import exact_numeric_characteristic


class ObjectQueryTests(unittest.TestCase):

    def test_noncreature_modifier_waits_for_creature_type(self):
        card = SimpleNamespace(zone="battlefield", counters={"+1/+1": 1},
                               annotations={"until_end_of_turn": {"toughness": -2}})
        vehicle = {"type_line": "Artifact — Vehicle", "power": "7", "toughness": "11"}
        animated = dict(vehicle, type_line="Artifact Creature — Vehicle")

        def pair(data):
            return tuple(exact_numeric_characteristic(card, data, key)
                         for key in ("power", "toughness"))

        self.assertEqual((None, None), pair(vehicle))
        self.assertEqual((8, 10), pair(animated))
        self.assertEqual((None, None), pair(vehicle))
        self.assertEqual((8, 10), pair(animated))

    def test_explicitly_absent_creature_value_is_zero_only_for_that_stat(self):
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousOperation, Layer,
        )
        from quorune.model import CardInstance

        card = CardInstance(
            object_id="default-source", ref="default-ref", oracle_id="custom-token:default",
            printed_name="Default Source", owner="A", controller="A", zone="battlefield",
        )
        default = ContinuousEffect(
            effect_id="default", source_id=card.object_id, layer=Layer.POWER_TOUGHNESS,
            sublayer="7a", timestamp=1, operations=(ContinuousOperation("default_creature_stats"),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        for missing, other in (("power", "toughness"), ("toughness", "power")):
            base = {"name": card.printed_name, "type_line": "Creature", missing: None, other: "3"}
            # CR 208.5. Only the typed layer operation establishes the default.
            data = evaluate_card_characteristics(card, base, runtime_effects=(default,))
            self.assertEqual(0, exact_numeric_characteristic(card, data, missing))
            self.assertEqual(3, exact_numeric_characteristic(card, data, other))
            card.counters["+1/+1"] = 1
            self.assertEqual(1, exact_numeric_characteristic(card, data, missing))
            for invalid in (None, "*", False, "unknown"):
                raw = {**base, missing: invalid}
                self.assertIsNone(exact_numeric_characteristic(card, raw, missing))
            self.assertIsNone(exact_numeric_characteristic(card, {"type_line": "Creature"}, missing))
            card.counters.clear()
