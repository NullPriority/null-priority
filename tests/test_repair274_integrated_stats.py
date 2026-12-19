import unittest

from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import exact_numeric_characteristic
from tests.test_layer_boundaries import effect


class Stats(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("id", "X", "oracle", "X", "p1", "p1", "battlefield")
        self.card.counters["+1/+0"] = 1
        self.switch = effect("switch", "7d", 1, "switch_power_toughness")

    def pair(self, values):
        return tuple(exact_numeric_characteristic(self.card, values, axis)
                     for axis in ("power", "toughness"))

    def test_public(self):
        base = dict(name="X", type_line="Creature", power="1", toughness="2")
        other = effect("other", "7d", 2, "switch_power_toughness")
        skipped = effect("skip", "7d", 3, "switch_power_toughness",
                         applies=ObjectQuerySpec(controller="p2"))
        for plan, expected in (((self.switch, skipped), (2, 2)),
                               ((self.switch, other), (2, 2)),
                               ((skipped,), (2, 2))):
            for count in (1, 3):
                self.card.counters["+1/+0"] = count
                values = evaluate_card_characteristics(self.card, base, runtime_effects=plan)
                target = expected if count == 1 else ((2, 4) if skipped in plan and self.switch in plan else (4, 2))
                self.assertEqual(self.pair(dict(values)), target)
                self.assertEqual(self.card.counters, {"+1/+0": count})

    def test_layers(self):
        boost = effect("boost", "7c", 9, "modify_power_toughness", [1, -1])
        setter = effect("set", "7b", 10, "set_power_toughness", [3, 5])
        self.card.annotations["until_end_of_turn"] = {"toughness": 2}
        for plan in ((self.switch, boost, setter), (setter, boost, self.switch)):
            result = evaluate_continuous_effects(
                CharacteristicState("X", power=1, toughness=2), plan)
            self.assertEqual(self.pair(result.characteristics), (6, 5))
            self.card.counters["+1/+0"] = True
            self.assertEqual(self.pair(result.characteristics), (None, None))
            self.card.counters["+1/+0"] = 1
