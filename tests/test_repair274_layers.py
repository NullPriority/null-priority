import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune import maximum_hand_size as hand
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.object_predicate import ObjectQuerySpec
from tests.test_layer_boundaries import effect


class Layers(unittest.TestCase):
    def test_copy(self):
        grant = effect("grant", "1a", 8, "copy_values",
                       {"colors": ["R"], "abilities": ["flying"], "power": 3, "toughness": 4})
        enabled = effect("enabled", "1a", 2, "copy_values", {"name": "Secret"},
                         applies=ObjectQuerySpec(colors_all=("R",)))
        mask = effect("mask", "1b", 1, "face_down", {})
        pump = effect("pump", "7c", 1, "modify_power_toughness", [2, 2])
        for plan in ((grant, enabled), (enabled, grant)):
            result = evaluate_continuous_effects(CharacteristicState("X"), (*plan, pump))
            self.assertEqual(result.applied_effects, ("grant", "enabled", "pump"))
            copy = result.characteristics["copiable_values"]
            self.assertEqual((copy["name"], copy["abilities"], copy["power"]), ("Secret", ["flying"], 3))
            self.assertEqual(result.characteristics["power"], 5)
            hidden = evaluate_continuous_effects(CharacteristicState("X"), (mask, *plan))
            self.assertEqual(hidden.applied_effects, ("grant", "enabled", "mask"))
            self.assertNotIn("Secret", repr(hidden.characteristics))
        self.assertFalse(evaluate_continuous_effects(CharacteristicState("X"), (enabled,)).applied_effects)

    def test_repair274_layers_Layers_release(self):
        gate = effect("gate", "4", 9, "add_types", ["Creature"])
        query = ObjectQuerySpec(types_all=("creature",))
        a = effect("a", "4", 2, "add_types", ["Artifact"], applies=query)
        b = effect("b", "4", 3, "add_types", ["Enchantment"], applies=query)
        c = effect("c", "4", 1, "add_types", ["Land"], depends_on=("gate",),
                   applies=ObjectQuerySpec(types_all=("artifact",)))
        for plan in ((a, b, c, gate), (gate, c, b, a)):
            result = evaluate_continuous_effects(CharacteristicState("X"), plan)
            self.assertEqual(result.applied_effects, ("gate", "a", "c", "b"))
        self.assertFalse(evaluate_continuous_effects(CharacteristicState("X"), (a, b, c)).applied_effects)

    def test_stats(self):
        plan = (effect("switch", "7d", 1, "switch_power_toughness"),
                effect("modify", "7c", 2, "modify_power_toughness", [2, -1]),
                effect("set", "7b", 3, "set_power_toughness", [3, 7]),
                effect("define", "7a", 4, "set_power_toughness", [1, 2], characteristic_defining=True))
        view = evaluate_continuous_effects(CharacteristicState("X"), plan)
        self.assertEqual((view.base_power, view.base_toughness), (3, 7))
        self.assertEqual((view.characteristics["power"], view.characteristics["toughness"]), (6, 5))

    def test_color(self):
        anthem = effect("anthem", "7c", 1, "modify_power_toughness", [1, 1],
                        applies=ObjectQuerySpec(colors_all=("W",)))
        green = effect("green", "5", 9, "set_colors", ["G"], characteristic_defining=True)
        for color, expected in (("R", 2), ("W", 3)):
            plan = (anthem, green, effect("paint", "5", 2, "set_colors", [color]))
            view = evaluate_continuous_effects(CharacteristicState("X", power=2, toughness=2), plan)
            self.assertEqual(view.characteristics["colors"], [color])
            self.assertEqual((view.characteristics["power"], view.characteristics["toughness"]), (expected, expected))

    def test_renew(self):
        source = NS(oracle_id="fixture", zone="battlefield", phased_out=False, zone_timestamp=1, controller="p")
        fragments = [NS(semantic_key=str(i), schema_version=2, grant_timestamp=i) for i in (8, 3)]
        handler = next(k for k, v in hand._HAND_SIZE_SPECS.items() if v is hand.FixedHandSizeSettingSpec)
        programs = {str(i): NS(handlers=[dict(handler_id=handler, spec=hand.FixedHandSizeSettingSpec(i).to_dict())])
                    for i in (3, 8)}
        host = NS(state=NS(cards={"x": source}, players={"p": NS(max_hand_size=7)}, continuous_effects=[]),
                  semantics=NS(get=programs.get, programs_for_oracle=lambda oracle_id: ()),
                  semantic_program_is_current_trusted=lambda program: True,
                  _effective_ability_fragments=lambda card: fragments)
        with patch.object(hand, "StaticComponentSpec", NS), patch.object(hand, "copied_static_component_instances", return_value=()):
            for stamp in (1, 10):
                source.zone_timestamp = stamp
                self.assertEqual(hand.effective_maximum_hand_size(host, "p"), 8)
                self.assertEqual(hand.effective_maximum_hand_size(host, "p"), 8)
            source.phased_out = True
            self.assertEqual(hand.effective_maximum_hand_size(host, "p"), 7)
