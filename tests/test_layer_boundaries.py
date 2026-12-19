import unittest
from unittest.mock import patch

from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousOperation, Layer,
    evaluate_continuous_effects,
)


def effect(key, stage, timestamp, op, value=None, **kwargs):
    return ContinuousEffect(
        key, "source", Layer(int(stage[0])), stage, timestamp,
        (ContinuousOperation(op, value),), **kwargs,
    )


class LayerBoundaryTests(unittest.TestCase):
    def evaluate(self, effects):
        from quorune import continuous_native

        def fresh():
            return CharacteristicState("Printed", controller="p1", loyalty=8, defense=9)

        actual = evaluate_continuous_effects(fresh(), effects)
        for plan in (effects, effects[::-1]):
            # Copy-only plans have one owner. For each supported tail, require
            # an actual Rust result so two fallback runs cannot pass as parity.
            if any(item.layer != Layer.COPY for item in plan):
                native = continuous_native.evaluate_static_layers(
                    fresh(), plan, {}, (), track_temporary_pt=False,
                )
                self.assertIsNotNone(native)
                self.assertEqual(actual, native)
            # Keep mandatory Rust ordering active in the per-operation path.
            with patch.object(continuous_native, "evaluate_static_layers", return_value=None) as bulk:
                reference = evaluate_continuous_effects(fresh(), plan)
                bulk.assert_called_once()
            self.assertEqual(actual, reference)
        return actual

    def test_face_down_replaces_copy_history_before_later_layers(self):
        # 613.1, 613.1a-g, 613.2, 613.2a-c
        early = effect("early", "1a", 21, "copy_values", {"name": "Secret A"})
        late = effect("late", "1a", 22, "copy_values", {"name": "Secret B"})
        mask = effect("mask", "1b", 1, "face_down", {})
        tail = (
            effect("control", "2", 9, "set_controller", "p4"),
            effect("rename", "3", 8, "set_name", "Public"),
            effect("type", "4", 7, "add_types", ["Artifact"]),
            effect("color", "5", 6, "set_colors", ["U"]),
            effect("grant", "6", 5, "add_ability", "flying"),
            effect("boost", "7c", 4, "modify_power_toughness", [3, 1]),
        )
        result = self.evaluate((late, mask, early, *tail))
        self.assertEqual(result.applied_effects, (
            "early", "late", "mask", "control", "rename", "type", "color", "grant", "boost",
        ))
        view = result.characteristics
        self.assertNotIn("Secret", repr(view))
        self.assertEqual((view["controller"], view["name"]), ("p4", "Public"))
        self.assertEqual(view["card_types"], ["Artifact", "Creature"])
        self.assertEqual((view["colors"], view["abilities"]), (["U"], ["flying"]))
        self.assertEqual((view["power"], view["toughness"]), (5, 3))
        copy = view["copiable_values"]
        self.assertEqual(copy, self.evaluate((mask,)).characteristics["copiable_values"])
        self.assertEqual((copy["name"], copy["power"], copy["toughness"]), ("", 2, 2))
        self.assertEqual((copy["loyalty"], copy["defense"]), (None, None))
        self.assertEqual((copy["colors"], copy["abilities"]), ([], []))
        restored = self.evaluate((late, early)).characteristics
        self.assertEqual(restored["copiable_values"]["name"], "Secret B")
        self.assertEqual(restored["copiable_values"]["copiable_values"], {})
        self.assertEqual((restored["loyalty"], restored["defense"]), (8, 9))
        self.assertNotIn("Secret A", repr(restored))

    def test_single_copy_preserves_flat_legacy_snapshot_and_masks_embedded_history(self):
        plain = effect("plain", "1a", 1, "copy_values", {"name": "Visible"})
        legacy = effect("legacy", "1a", 1, "copy_values", {
            "name": "Visible", "copiable_values": {"name": "Hidden"},
        })
        expected = CharacteristicState("Visible", controller="p1", loyalty=8, defense=9).snapshot()
        for operation in (plain, legacy):
            view = self.evaluate((operation,)).characteristics
            self.assertEqual(view["copiable_values"], expected)
            self.assertNotIn("Hidden", repr(view))
        masked = self.evaluate((legacy, effect("mask", "1b", 2, "face_down", {})))
        self.assertNotIn("Visible", repr(masked.characteristics))
        self.assertNotIn("Hidden", repr(masked.characteristics))

    def test_custom_mask_hides_copied_text_and_history_across_controller_change(self):
        hidden = effect("copy", "1a", 9, "copy_values", {
            "name": "Secret", "mana_cost": "{5}{R}", "mana_value": 6,
            "text": "Secret text", "executable_text": "Secret command",
            "abilities": ["haste"], "colors": ["R"], "supertypes": ["Legendary"],
            "card_types": ["Creature"], "subtypes": ["Dragon"],
            "power": 8, "toughness": 7, "copiable_values": {"name": "Secret prior"},
        })
        mask = effect("mask", "1b", 1, "face_down", {
            "card_types": ["Creature"], "abilities": ["defender"], "power": 0, "toughness": 4,
        })
        control = effect("control", "2", 2, "set_controller", "p3")
        grant = effect("grant", "6", 3, "add_ability", "flying")
        result = self.evaluate((grant, hidden, control, mask))
        self.assertEqual(result.applied_effects, ("copy", "mask", "control", "grant"))
        public = CharacteristicState(
            "", controller="p1", card_types={"Creature"}, abilities=["defender"],
            power=0, toughness=4,
        )
        public.copiable_values = public.snapshot()
        public.controller = "p3"
        public.abilities.append("flying")
        self.assertEqual(result.characteristics, public.snapshot())
        self.assertEqual(result, self.evaluate((
            control, mask, grant, effect("copy", "1a", 9, "copy_values", {"name": "Other"}),
        )))
        exposed = self.evaluate((grant, control, hidden)).characteristics
        self.assertEqual(exposed["executable_text"], "Secret command")
        self.assertEqual(exposed["copiable_values"]["abilities"], ["haste"])
        self.assertEqual(exposed["copiable_values"]["copiable_values"], {})

    def test_second_copy_keeps_unmodified_fields_before_later_layers(self):
        first = effect("first", "1a", 3, "copy_values", {
            "name": "Initial", "power": 4, "toughness": 6, "colors": ["B"],
            "text": "Old text", "executable_text": "Old command",
        })
        second = effect("second", "1a", 4, "copy_values", {
            "name": "Final", "text": "New text", "power": 1,
        })
        paint = effect("paint", "5", 2, "set_colors", ["G"])
        switch = effect("switch", "7d", 1, "switch_power_toughness")
        result = self.evaluate((switch, second, paint, first))
        self.assertEqual(result.applied_effects, ("first", "second", "paint", "switch"))
        self.assertEqual(result.base_power, 1)
        expected = CharacteristicState(
            "Final", controller="p1", loyalty=8, defense=9, colors={"B"},
            text="New text", executable_text="New text", power=1, toughness=6,
        )
        expected.copiable_values = expected.snapshot()
        expected.colors = {"G"}
        expected.power, expected.toughness = 6, 1
        self.assertEqual(result.characteristics, expected.snapshot())


    def test_definition_before_timestamp_and_dependency(self):
        # 613.3
        definition = effect("define", "5", 50, "set_colors", ["G"], characteristic_defining=True)
        red = effect("red", "5", 2, "set_colors", ["R"])
        blue = effect("blue", "5", 1, "set_colors", ["U"], depends_on=("red",))
        self.assertEqual(self.evaluate((red, definition)).characteristics["colors"], ["R"])
        result = self.evaluate((blue, red, definition))
        self.assertEqual(result.applied_effects, ("define", "red", "blue"))
        self.assertEqual(result.characteristics["colors"], ["U"])

    def test_base_and_modifiers_precede_switch(self):
        # 613.4, 613.4a-d
        definition = effect("define", "7a", 10, "set_power_toughness", [1, 2],
                            characteristic_defining=True)
        setting = effect("set", "7b", 9, "set_power_toughness", [3, 7])
        boost = effect("add", "7c", 8, "modify_power_toughness", [2, -1])
        switch = effect("switch", "7d", 7, "switch_power_toughness")
        result = self.evaluate((switch, boost, setting, definition))
        self.assertEqual(result.applied_effects, ("define", "set", "add", "switch"))
        self.assertEqual(result.base_power, 3)
        self.assertEqual((result.characteristics["power"], result.characteristics["toughness"]), (6, 5))
        contrary = self.evaluate((boost, definition, switch))
        self.assertEqual(contrary.base_power, 1)
        self.assertEqual((contrary.characteristics["power"], contrary.characteristics["toughness"]), (1, 3))
