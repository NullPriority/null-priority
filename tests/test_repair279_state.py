import unittest
from types import SimpleNamespace

from quorune.errors import GameRuleError
from quorune.model import (
    CardInstance, GameState, OwnerControlledCommandCard, PlayerState, StackItem,
    _decode_cards_with_counter_times,
)
from quorune.stack_counter import (
    _original_ability_source, _validate_counter_category, counter_stack_item,
    stack_item_can_be_countered,
)


class StateTests(unittest.TestCase):
    def test_command_checkpoint(self):
        card = OwnerControlledCommandCard("o", "c", "id", "Avatar", "B", "B", "command")
        for copy in (True, False):
            wire = card.to_dict(copy_payload=copy)
            restored = CardInstance.from_dict(wire)
            self.assertEqual(CardInstance.controller_in_zone(restored, "command"), "B")
            with self.assertRaises(ValueError):
                CardInstance.from_dict(dict(wire, controller="C"))

    def test_counter_clock(self):
        card = CardInstance("o", "c", "id", "Card", "A", "A", "battlefield",
                            counters={"charge": 1}, keyword_counter_timestamps={"charge": 3})
        player = PlayerState("A", "Alice", poison=1, counter_timestamps={"poison": 4})
        players = {"A": PlayerState.from_dict(player.to_dict())}
        data = dict(cards={"o": card.to_dict()}, timestamp_sequence=4, keyword_counter_timestamp_version=2)
        self.assertEqual(_decode_cards_with_counter_times(data, players)["o"].keyword_counter_timestamps,
                         {"charge": 3})
        with self.assertRaises(ValueError):
            _decode_cards_with_counter_times(dict(data, timestamp_sequence=3), players)
        with self.assertRaises(ValueError):
            _decode_cards_with_counter_times(dict(data, keyword_counter_timestamp_version=1))
        with self.assertRaises(ValueError):
            PlayerState.from_dict(dict(player.to_dict(), poison=0))

    def test_variables(self):
        item = StackItem("s", "r", "spell", "A", "spell", x_value=2)
        self.assertNotIn("y_value", item.to_dict())
        for y in (3, 0):
            restored = StackItem.from_dict(dict(item.to_dict(), y_value=y))
            self.assertEqual((restored.x_value, restored.y_value), (2, y))
        for invalid in (True, -1, "3"):
            with self.assertRaises(ValueError):
                StackItem.from_dict(dict(item.to_dict(), y_value=invalid))

    def test_provider(self):
        from quorune.all_player_turn_rule_model import ResolvedTurnLandManaTrigger, TurnLandManaTriggerSpec

        effect = ResolvedTurnLandManaTrigger("id", "source", 1, TurnLandManaTriggerSpec("forest", "G"),
                                             controller="B")
        wire = [effect.to_dict()]
        self.assertEqual(GameState._continuous_effects_from_dict(wire, {"B": None}), [effect])
        with self.assertRaises(ValueError):
            GameState._continuous_effects_from_dict(wire, {"A": None})

    def test_repair279_state_StateTests_recipient(self):
        recipient = CardInstance("o", "c", "id", "Card", "B", "C", "battlefield")
        state = SimpleNamespace(cards={"o": recipient})
        trigger = StackItem("s", "r", "triggered_ability", "A", "trigger", source_object_id="o",
                            context={"source_logical_object_id": recipient.logical_object_id})
        restored = StackItem.from_dict(trigger.to_dict())
        self.assertIs(_original_ability_source(state, restored), recipient)
        recipient.zone_change_counter += 1
        self.assertIsNone(_original_ability_source(state, restored))
        self.assertEqual(restored.controller, "A")

    def test_entry_controller(self):
        from quorune.semantic_runtime.zone_replacement_inputs import prospective_destination_controller

        spell = CardInstance("o", "c", "id", "Card", "A", "B", "stack")
        restored = CardInstance.from_dict(spell.to_dict())
        self.assertEqual(prospective_destination_controller(restored, {}), "B")
        self.assertEqual(prospective_destination_controller(restored, {"o": "C"}), "C")
        restored.zone = "hand"
        self.assertEqual(prospective_destination_controller(restored, {}), "A")

    def test_categories(self):
        parent = StackItem("s", "r", "spell", "B", "counter", targets=["t"], semantic_key="counter",
                           context={"currently_resolving": True})
        target = StackItem("a", "t", "triggered_ability", "A", "trigger")
        schema = {"categories": ["spell"]}
        host = SimpleNamespace(state=SimpleNamespace(stack=[target, parent]), semantics={"counter": object()},
                               _stack_target_schema=lambda *_: schema)
        for kind in ("activated_ability", "triggered_ability", "activated_ability_copy", "triggered_ability_copy"):
            target.kind = kind
            with self.assertRaisesRegex(GameRuleError, "target kind"):
                counter_stack_item(host, "t")
            self.assertEqual(host.state.stack, [target, parent])
            schema["categories"] = ["ability"]
            _validate_counter_category(host, target)
            schema["categories"] = ["spell"]
        for kind in ("static_ability", "mana_ability", "unknown"):
            target.kind = kind
            self.assertFalse(stack_item_can_be_countered(host, target))
            with self.assertRaises(GameRuleError):
                counter_stack_item(host, "t", as_rule=True)
