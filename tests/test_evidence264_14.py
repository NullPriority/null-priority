import unittest

import test_aggregated_zone_event_triggers as combat
import test_layer_boundaries as layers


class LayerClockTests(unittest.TestCase):
    def test_maro_growth_then_scale_up_separates_cast_and_creation(self):
        fixture = combat.CombatSourcePowerNativeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        witness = fixture()
        game = witness.session(61326414)
        maro = witness.add_attacker(game, "Maro", ref="dynamic")
        pump = witness.add(game.engine, "Giant Growth", zone="hand")
        scale = witness.add(game.engine, "Scale Up", zone="hand")
        observer = witness.add(game.engine, "Kutzil, Malamet Exemplar")
        for card in (maro, pump, scale):
            witness.assert_closed(game, card)
        witness.ready_observer(game, observer)

        def check(base, power, toughness):
            data = game.engine._effective_card_data(maro, include_base_power=True)
            self.assertEqual(base, data["base_power"])
            self.assertEqual((power, toughness), tuple(
                game.engine._numeric_stat(maro.object_id, axis)
                for axis in ("power", "toughness")
            ))

        hand = len(game.state.players["A"].zones["hand"])
        check(hand, hand, hand)
        witness.cast(game, "A", pump, [maro.ref])
        check(hand - 1, hand - 1, hand - 1)
        self.assertIsNone(witness.resolve(game))
        check(hand - 1, hand + 2, hand + 2)
        prior = tuple(game.state.continuous_effects)
        original = scale.zone_timestamp
        witness.cast(game, "A", scale, [maro.ref])
        stacked = game.state.cards[scale.object_id]
        self.assertEqual("stack", stacked.zone)
        stack_stamp = stacked.zone_timestamp
        self.assertGreater(stack_stamp, original)
        self.assertEqual(prior, tuple(game.state.continuous_effects))
        check(hand - 2, hand + 1, hand + 1)
        before_resolution = game.state.timestamp_sequence
        self.assertIsNone(witness.resolve(game))
        departed = game.state.cards[scale.object_id]
        self.assertEqual("graveyard", departed.zone)
        parts = tuple(game.state.continuous_effects)[len(prior):]
        self.assertCountEqual(["4", "5", "7b"], [part.sublayer for part in parts])
        stamp, = {part.timestamp for part in parts}
        self.assertGreater(stamp, before_resolution)
        self.assertLess(stamp, departed.zone_timestamp)
        check(6, 9, 7)
        witness.replay(game, load=True)

    def test_one_axis_override_and_two_switches(self):
        effect = layers.effect
        evaluate = layers.LayerBoundaryTests().evaluate
        base = effect("base", "7a", 8, "set_power_toughness", [1, 3],
                      characteristic_defining=True)
        override = effect("override", "7b", 7, "set_toughness", 5)
        pump = effect("pump", "7c", 6, "modify_power_toughness", [0, 1])
        first = effect("first", "7d", 1, "switch_power_toughness")
        second = effect("second", "7d", 2, "switch_power_toughness")
        for plan, expected in (
            ((first, base), (3, 1)),
            ((first, pump, base), (4, 1)),
            ((first, pump, override, base), (6, 1)),
            ((second, first, pump, override, base), (1, 6)),
        ):
            with self.subTest(expected=expected):
                result = evaluate(plan)
                self.assertEqual(1, result.base_power)
                self.assertEqual(expected, tuple(
                    result.characteristics[key] for key in ("power", "toughness")
                ))

    def test_independent_colors_ignore_id_and_input_order(self):
        evaluate = layers.LayerBoundaryTests().evaluate
        for red_stamp, blue_stamp, order, final in (
            (9, 2, ("z", "a"), "R"),
            (2, 9, ("a", "z"), "U"),
        ):
            red = layers.effect("a", "5", red_stamp, "set_colors", ["R"])
            blue = layers.effect("z", "5", blue_stamp, "set_colors", ["U"])
            result = evaluate((blue, red))
            self.assertEqual(order, result.applied_effects)
            self.assertEqual([final], result.characteristics["colors"])
