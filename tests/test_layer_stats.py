"""Independent checks of live CR 208 characteristics and retained print."""

import unittest
from copy import deepcopy

from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.rules.cross_zone_characteristics import project_live_stats
from quorune.continuous_effects import ContinuousEffect, ContinuousOperation, Layer
from quorune.model import CardInstance
from quorune.object_query import exact_numeric_characteristic


def stat_effect(step, op, pair):
    return ContinuousEffect(
        effect_id=step, source_id="foreign", layer=Layer.POWER_TOUGHNESS,
        sublayer=step, timestamp=1, characteristic_defining=step == "7a",
        operations=(ContinuousOperation(op, pair),),
    )


class LayerStatsTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("vehicle", "ref", "oracle", "Test", "B", "C", "battlefield")
        self.printed = {
            "type_line": "Artifact — Vehicle", "power": "3", "toughness": "4",
            "colors": ["U"], "oracle_text": "Crew 1",
        }
        self.animation = ContinuousEffect(
            effect_id="animation", source_id="vehicle", layer=Layer.TYPE, sublayer="4", timestamp=2,
            operations=(ContinuousOperation("add_types", ("Creature",), field="card_types"),),
        )

    def read(self, *effects, include_base=True):
        seed = deepcopy(self.printed)
        result = evaluate_card_characteristics(
            self.card, self.printed, runtime_effects=effects, include_base_power=include_base,
        )
        project_live_stats(self.card.zone, result)
        self.assertEqual(seed, self.printed)
        self.assertEqual(["U"], result["colors"])
        return result

    def assertStats(self, result, base_power, effective):
        self.assertEqual(base_power, result["base_power"])
        self.assertEqual(effective, tuple(
            exact_numeric_characteristic(self.card, result, field)
            for field in ("power", "toughness")
        ))

    def test_printed_pair_survives_zone_changes_and_ability_numbers_do_not_count(self):
        self.card.zone = "hand"
        self.assertStats(self.read(), 3, (3, 4))
        self.card.zone = "battlefield"
        idle = self.read()
        self.assertStats(idle, None, (None, None))
        self.assertIsNone(idle["power"])
        self.assertIsNone(idle["toughness"])
        self.card.zone = "graveyard"
        self.assertStats(self.read(), 3, (3, 4))
        self.printed.update(type_line="Artifact", oracle_text="This artifact becomes a 9/8 creature.",
                            power=None, toughness=None)
        self.assertStats(self.read(), None, (None, None))

    def test_single_noncreature_value_is_not_a_printed_pair(self):
        self.card.zone = "hand"
        for power, toughness in (("9", None), (None, "8")):
            self.printed.update(type_line="Artifact", power=power, toughness=toughness)
            self.assertStats(self.read(), None, (None, None))

    def test_animation_restores_print_until_expiry_without_mutating_copy_values(self):
        self.assertStats(self.read(self.animation), 3, (3, 4))
        setter = stat_effect("7b", "set_power_toughness", [2, 3])
        pump = stat_effect("7c", "modify_power_toughness", [1, 1])
        self.assertStats(self.read(self.animation, setter), 2, (2, 3))
        self.assertStats(self.read(pump, self.animation, setter), 2, (3, 4))
        self.assertStats(self.read(setter, pump), None, (None, None))
        copied = evaluate_card_characteristics(self.card, self.printed, maximum_layer=Layer.COPY)
        self.assertEqual(("3", "4"), (copied["power"], copied["toughness"]))

    def test_dormant_bonus_applies_only_during_animation(self):
        pump = stat_effect("7c", "modify_power_toughness", [2, 2])
        self.assertStats(self.read(pump), None, (None, None))
        live = self.read(pump, self.animation)
        self.assertStats(live, 3, (5, 6))
        self.assertEqual(live, self.read(self.animation, pump))
        ordinary = self.read(self.animation, pump, include_base=False)
        self.assertEqual(("5", "6"), (ordinary["power"], ordinary["toughness"]))
        self.assertNotIn("base_power", ordinary)
        self.assertStats(self.read(pump), None, (None, None))

    def test_definition_then_setter_ignores_counter_and_switch_in_base_power(self):
        self.printed.update(type_line="Creature", power="*", toughness="*")
        definition = stat_effect("7a", "set_power_toughness", [3, 3])
        setter = stat_effect("7b", "set_power_toughness", [4, 5])
        switch = stat_effect("7d", "switch_power_toughness", None)
        self.assertStats(self.read(definition), 3, (3, 3))
        self.card.counters["+1/+1"] = 1
        self.assertStats(self.read(setter, definition), 4, (5, 6))
        self.assertStats(self.read(switch, definition, setter), 4, (6, 5))

    def test_type_loss_masks_even_active_counter_and_reappears_on_next_read(self):
        self.card.counters["+1/+1"] = 2
        self.assertStats(self.read(self.animation), 3, (5, 6))
        self.assertStats(self.read(), None, (None, None))
        self.assertEqual({"+1/+1": 2}, self.card.counters)
        self.assertStats(self.read(self.animation), 3, (5, 6))

    def test_missing_creature_values_default_independently_before_sba(self):
        for power, toughness, expected in (
            (None, "2", (0, 2)), ("-2", None, (-2, 0)), (None, None, (0, 0)),
        ):
            with self.subTest(expected=expected):
                self.printed.update(type_line="Creature", power=power, toughness=toughness)
                self.assertStats(self.read(), expected[0], expected)
        self.printed.update(type_line="Enchantment", power="5", toughness="6")
        self.assertStats(self.read(), None, (None, None))
