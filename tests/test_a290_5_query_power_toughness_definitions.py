"""Recovered regression cases from test_query_power_toughness_definitions."""
from tests.test_query_power_toughness_definitions import (
    CardInstance,
    CharacteristicQuantityScope,
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
    definition_fragment,
    evaluate_card_characteristics,
    load_assets,
    unittest,
)
from native_database_fixture import native_database_teardown


class QueryPowerToughnessDefinitionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_base_power_tracks_definition_and_setting_before_modifiers(self):
        from quorune.object_query import exact_numeric_characteristic

        card = CardInstance(
            object_id="base-source", ref="base-source-ref", oracle_id="custom-token:base",
            printed_name="Base Source", owner="A", controller="A", zone="battlefield",
        )
        card.counters["+1/+1"] = 2
        base = {
            "name": "Base Source", "type_line": "Creature", "power": "*", "toughness": "*",
            "ability_fragments": [definition_fragment(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE, types_all=("artifact",),
            )],
        }

        def effect(layer, operation, pair):
            return ContinuousEffect(
                effect_id=operation, source_id=operation, layer=Layer.POWER_TOUGHNESS,
                sublayer=layer, timestamp=1, operations=(ContinuousOperation(operation, pair),),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )

        modify = effect("7c", "modify_power_toughness", [2, 1])
        setting = effect("7b", "set_power_toughness", [6, 8])
        for effects, expected in (((modify,), (3, 7, 6)), ((modify, setting), (6, 10, 11))):
            data = evaluate_card_characteristics(
                card, base, runtime_effects=effects, include_base_power=True,
                query_count_resolver=lambda _quantity: 3,
            )
            self.assertEqual(expected, (
                data["base_power"], exact_numeric_characteristic(card, data, "power"),
                exact_numeric_characteristic(card, data, "toughness"),
            ))
