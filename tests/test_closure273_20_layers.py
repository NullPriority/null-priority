import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune import maximum_hand_size as hand
from quorune.continuous_effects import (
    CharacteristicState, evaluate_continuous_effects, order_continuous_effects,
)
from quorune.errors import GameRuleError
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import exact_numeric_characteristic
from quorune.transform_timestamp_order import select_transform_timestamp_cards
from tests.test_layer_boundaries import effect


class LayerTests(unittest.TestCase):
    def test_live(self):
        for stage, op, value, final, predicate, field in (
            ("5", "set_colors", ["R"], ["U"], ObjectQuerySpec(colors_all=("R",)), "colors"),
            ("2", "set_controller", "p2", "p4", ObjectQuerySpec(controller="p2"), "controller"),
        ):
            first = effect("first", stage, 3, op, value)
            last = effect("last", stage, 1, op, final, applies=predicate)
            for plan in ((last, first), (first, last)):
                result = evaluate_continuous_effects(CharacteristicState("X", controller="p1"), plan)
                self.assertEqual(result.applied_effects, ("first", "last"))
                self.assertEqual(result.characteristics[field], final)

    def test_release(self):
        def row(key, stamp, *edges):
            return effect(key, "5", stamp, "set_colors", ["R"], depends_on=edges)

        plan = (row("c", 4), row("a", 1, "b"), row("b", 3))
        for version, expected in (({}, "bac"), ({"dependency_order_version": None}, "bca")):
            ordered, loops = order_continuous_effects(plan, **version)
            self.assertEqual("".join(item.effect_id for item in ordered), expected)
            self.assertFalse(loops)
        ordered, loops = order_continuous_effects((row("b", 2, "a"), row("a", 1, "b", "c"), row("c", 3)))
        self.assertEqual([item.effect_id for item in ordered], ["c", "a", "b"])
        self.assertEqual(loops, [("a", "b")])

    def test_definition(self):
        for stage, op, value in (("2", "set_controller", "p1"), ("3", "set_name", "X"),
                                 ("4", "add_types", ["Artifact"]), ("5", "set_colors", ["G"]),
                                 ("6", "add_ability", "flying")):
            ordinary = effect("o", stage, 1, op, value)
            definition = effect("d", stage, 2, op, value, characteristic_defining=True, depends_on=("o",))
            ordered, _ = order_continuous_effects((ordinary, definition))
            self.assertEqual(ordered, [definition, ordinary])

    def test_maximum(self):
        host = SimpleNamespace(state=SimpleNamespace(players={"p": SimpleNamespace(max_hand_size=7)}))
        for stamp, expected in ((1, 4), (3, None)):
            rows = ((2, hand.FixedHandSizeSettingSpec(4)), (stamp, hand.NoMaximumHandSizeSpec()))
            with patch.object(hand, "_current_hand_size_rules", return_value=rows):
                self.assertEqual(hand.effective_maximum_hand_size(host, "p"), expected)

    def test_modifier(self):
        boost = effect("boost", "7c", 1, "modify_power_toughness", [4, 4])
        result = evaluate_continuous_effects(CharacteristicState("X", power=0, toughness=1), (boost,))
        for counts, expected in (({"+1/+1": 1}, (5, 6)), ({}, (4, 5))):
            card = SimpleNamespace(annotations={}, counters=counts)
            self.assertEqual(tuple(exact_numeric_characteristic(card, result.characteristics, stat)
                                   for stat in ("power", "toughness")), expected)

    def test_invalid_batch(self):
        cards = [SimpleNamespace(object_id=seat, controller=seat) for seat in ("p4", "p1")]
        host = SimpleNamespace(apnap_order=lambda: ("p1", "p2", "p3", "p4"))
        for batch in (cards, cards[:1] * 2):
            with self.assertRaises(GameRuleError):
                select_transform_timestamp_cards(host, batch, reason="test", day_night_instruction=False,
                                                 expected_counts={})
