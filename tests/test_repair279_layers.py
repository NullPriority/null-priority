import unittest
from dataclasses import replace

from quorune.continuous_effect_model import ContinuousEffectOrigin
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.object_query import ObjectQuerySpec
from quorune.target_numeric import (
    TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison,
)
from tests.test_layer_boundaries import effect


def threshold(n):
    return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                           numeric_characteristic=TargetNumericCharacteristicSpec(
                               TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, n))


def evaluate(*plan):
    return evaluate_continuous_effects(
        CharacteristicState("Body", controller="p1", power=2, toughness=2, card_types={"Creature"}),
        plan,
    )


class LayerTests(unittest.TestCase):
    def test_repair279_layers_LayerTests_prohibition(self):
        grant = effect("static", "6", 2, "add_ability", "flying",
                       origin=ContinuousEffectOrigin.STATIC_ABILITY)
        counter = effect("counter", "6", 3, "add_ability", "flying")
        bonus = effect("bonus", "7c", 4, "modify_power_toughness", [1, 0])
        for stamp in (1, 5):
            deny = effect("deny", "6", stamp, "prohibit_ability", "flying")
            view = evaluate(grant, deny, counter, bonus).characteristics
            self.assertEqual((view["abilities"], view["power"]), ([], 3))
            restored = evaluate(grant, replace(deny, source_present=False), counter)
            self.assertIn("flying", restored.characteristics["abilities"])

    def test_vanilla(self):
        bonus = effect("bonus", "7c", 1, "modify_power_toughness_if_no_abilities", [1, 0],
                       origin=ContinuousEffectOrigin.STATIC_ABILITY, applies=threshold(2))
        red = effect("red", "5", 2, "set_colors", ["R"])
        grant = effect("grant", "6", 3, "add_ability", "flying")
        reset = effect("reset", "6", 4, "remove_all_abilities")
        self.assertEqual(evaluate(red, grant, bonus).characteristics["power"], 2)
        view = evaluate(red, grant, reset, bonus).characteristics
        self.assertEqual((view["colors"], view["power"]), (["R"], 3))

    def test_repair279_layers_LayerTests_copy(self):
        first = effect("base", "1a", 1, "copy_values", {"power": 4, "abilities": ["haste"]})
        next_copy = effect("next", "1a", 2, "copy_values", {"toughness": 5})
        local = effect("local", "7c", 3, "modify_power_toughness", [2, 0], applies=threshold(4))
        view = evaluate(local, next_copy, first).characteristics
        copied = view["copiable_values"]
        self.assertEqual((copied["power"], copied["toughness"], copied["abilities"]), (4, 5, ["haste"]))
        self.assertEqual(view["power"], 6)

    def test_restore(self):
        red = effect("red", "5", 1, "set_colors", ["R"])
        blue = effect("blue", "5", 2, "set_colors", ["U"])
        bonus = effect("bonus", "7c", 3, "modify_power_toughness", [2, 0],
                       applies=replace(threshold(2), colors_all=("R",)))
        before = evaluate(red, blue, bonus)
        self.assertEqual(before.characteristics["power"], 2)
        self.assertEqual(evaluate(red, bonus).characteristics["power"], 4)
        self.assertEqual(evaluate(red, blue, bonus), before)

    def test_enable(self):
        check = effect("bonus", "7c", 1, "modify_power_toughness", [0, 2], applies=threshold(3))
        gate = effect("gate", "7c", 8, "modify_power_toughness", [1, 0])
        self.assertFalse(evaluate(check).applied_effects)
        for plan in ((gate, check), (check, gate)):
            self.assertEqual(evaluate(*plan).applied_effects, ("gate", "bonus"))

    def test_cycle(self):
        gate = effect("gate", "7c", 9, "modify_power_toughness", [1, 0])
        a = effect("a", "7c", 1, "modify_power_toughness", [0, 2], applies=threshold(3),
                   depends_on=("b",))
        b = effect("b", "7c", 2, "modify_power_toughness", [0, 1], depends_on=("a",))
        for plan in ((gate, a, b), (b, a, gate)):
            result = evaluate(*plan)
            self.assertEqual(result.applied_effects, ("gate", "a", "b"))
            self.assertEqual(len(result.dependency_cycles), 1)

    def test_repair279_layers_LayerTests_release(self):
        check = effect("bonus", "7c", 1, "modify_power_toughness", [0, 2], applies=threshold(3))
        a = effect("a", "7c", 2, "modify_power_toughness", [1, 0])
        b = effect("b", "7c", 3, "modify_power_toughness", [1, 0])
        for plan in ((a, b, check), (check, b, a)):
            self.assertEqual(evaluate(*plan).applied_effects, ("a", "bonus", "b"))
        drop = replace(a, operations=effect("x", "7c", 2, "modify_power_toughness", [-1, 0]).operations)
        self.assertEqual(evaluate(replace(check, applies=threshold(2)), drop).applied_effects, ("a",))
