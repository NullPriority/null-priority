"""Independent boundary expectations for the retained semantic reader contracts."""
from __future__ import annotations

from collections import UserDict
from types import MappingProxyType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock
from unittest.mock import patch

from quorune.semantic_runtime.attack_bounce_cost_and_heroic_land_animation import (
    _card_type_parts as card_type_parts,
    _current_turn_sequence as current_turn_sequence,
    _iter_state_cards as state_cards,
)
from quorune.semantic_runtime.empires_scaled_burn_and_soldier_token_swarm import (
    _active_seats as active_seats,
    _current_turn_sequence as optional_turn_sequence,
    _player_state as player_state,
)
from quorune.semantic_runtime.end_step_bolster_and_toughness_fight import (
    _card_type_line_and_parts as reordered_card_type_parts,
)
from quorune.semantic_runtime.exile_gy_power_burn_and_death_slime_token import (
    _player_state as exile_player_state,
)
from quorune.semantic_runtime.graveyard_regrow_power_burn_and_combat_mass_bounce import (
    _iter_state_cards as sequence_state_cards,
)
from quorune.semantic_runtime.indulge_excess import _player_state as abc_player_state
from quorune.semantic_runtime.modal_charm_and_graveyard_exile_growth import (
    _player_in_game as player_in_game,
)
from quorune.semantic_runtime.nonhuman_protection_and_split_bounce_regrow_discard import (
    _player_state as nonhuman_player_state,
)
from quorune.semantic_runtime.protection_choice_and_phyrexian_cast_burn import (
    _player_state as protection_player_state,
)
from quorune.semantic_runtime.regrow_creature_edict_and_paired_pump_eot import (
    _player_state as regrow_player_state,
)
from quorune.semantic_runtime.block_burn_and_escalate_modes import (
    ASSEMBLED_ALPHAS_OP,
    bind_block_burn_or_escalate_effect as bind_controller_source,
)
from quorune.semantic_runtime.combat_triggers_19_runtime import (
    SOKENZAN_SMELTER_OP,
    bind_p2_b6_47_effect as bind_controller_source_object,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.combat_triggers_11_runtime import execute_mr_house_roll_dice_intent
from quorune.semantic_runtime.combat_triggers_04_runtime import (
    _require_resolving_item as require_combat_resolving_item,
)
from quorune.semantic_runtime.tokens_counters_02_runtime import (
    _require_resolving_item as require_counter_resolving_item,
)


_TYPING_PLAYER_READERS = {
    "existing": player_state,
    "exile": exile_player_state,
    "nonhuman": nonhuman_player_state,
    "protection": protection_player_state,
    "regrow": regrow_player_state,
}


class SemanticReaderContractTests(unittest.TestCase):
    def test_typing_collection_checks_reject_spec_mocks(self):
        mapping = Mock(spec=dict)
        mapping.values.return_value = ["spoofed"]
        mapping.keys.return_value = ["spoofed"]
        self.assertEqual(state_cards(SimpleNamespace(cards=mapping)), [])
        self.assertEqual(sequence_state_cards(SimpleNamespace(cards=mapping)), [])
        self.assertEqual(active_seats(SimpleNamespace(players=mapping)), ())
        sequence = MagicMock(spec=list)
        sequence.__iter__.return_value = iter(["spoofed"])
        self.assertEqual(sequence_state_cards(SimpleNamespace(cards=sequence)), [])

    def test_player_readers_preserve_the_original_typing_vs_abc_difference(self):
        player = object()
        mapping = Mock(spec=dict)
        mapping.get.return_value = player
        state = SimpleNamespace(players=mapping)
        for family, reader in _TYPING_PLAYER_READERS.items():
            with self.subTest(family=family):
                self.assertIsNone(reader(state, "p1"))
        mapping.get.assert_not_called()
        self.assertIs(abc_player_state(state, "p1"), player)
        mapping.get.assert_called_once_with("p1")

    def test_player_readers_preserve_state_identity_and_missing_values(self):
        player = object()
        players = MappingProxyType({"p1": player, "": object()})
        state = SimpleNamespace(players=players)
        host = SimpleNamespace(state=state, players={"p1": object()})
        missing_state = SimpleNamespace(state=None, players=players)
        for family, reader in _TYPING_PLAYER_READERS.items():
            with self.subTest(family=family):
                self.assertIs(reader(host_or_query=state, seat="p1"), player)
                self.assertIs(reader(host, "p1"), player)
                self.assertIsNone(reader(host, ""))
                self.assertIsNone(reader(host, "missing"))
                self.assertIsNone(reader(missing_state, "p1"))

    def test_typing_annotation_checks_reject_spec_mock_annotation_sets(self):
        annotations = Mock(spec=dict)
        annotations.get.side_effect = {"types": ["CREATURE"]}.get
        card = SimpleNamespace(annotations=annotations)
        self.assertEqual(card_type_parts(None, card), (set(), set(), set()))
        self.assertEqual(reordered_card_type_parts(None, card), (set(), set(), set()))

    def test_card_collections_keep_order_identity_and_copy_the_container(self):
        first, second = object(), object()
        for collection in (UserDict(second=second, first=first), [second, first], (second, first)):
            state = SimpleNamespace(cards=collection)
            for reader in (state_cards, sequence_state_cards):
                with self.subTest(collection=type(collection).__name__, reader=reader.__name__):
                    result = reader(SimpleNamespace(state=state))
                    self.assertEqual(result, [second, first])
                    self.assertIs(result[0], second)
                    self.assertIsNot(result, collection)
                    result.clear()
                    self.assertEqual(len(collection), 2)

    def test_card_collection_variants_keep_distinct_sequence_boundaries(self):
        state = SimpleNamespace(cards=range(3))
        self.assertEqual(state_cards(state), [])
        self.assertEqual(sequence_state_cards(state), [0, 1, 2])
        state.cards = bytearray((1, 2))
        self.assertEqual(state_cards(state), [])
        self.assertEqual(sequence_state_cards(state), [1, 2])
        for value in (None, "ab", b"ab", {"a", "b"}):
            for reader in (state_cards, sequence_state_cards):
                self.assertEqual(reader(SimpleNamespace(cards=value)), [])
                self.assertEqual(reader(None), [])

    def test_default_turn_reader_keeps_explicit_conversion_and_field_order(self):
        state = SimpleNamespace(turn_sequence=False, turn_number=0, turn=7)
        self.assertEqual(current_turn_sequence(state), 7)
        self.assertEqual(current_turn_sequence(state, explicit="4"), 4)
        self.assertEqual(current_turn_sequence(state, explicit=False), 0)
        self.assertEqual(current_turn_sequence(state, explicit=-2), -2)
        self.assertEqual(current_turn_sequence(None), 1)
        state.turn_sequence = 3
        self.assertEqual(current_turn_sequence(SimpleNamespace(state=state)), 3)
        with self.assertRaises(ValueError):
            current_turn_sequence(state, explicit="unknown")

    def test_nullable_turn_reader_keeps_zero_negative_and_missing_values(self):
        state = SimpleNamespace(turn_sequence=0, turn_number=9)
        self.assertEqual(optional_turn_sequence(state), 0)
        self.assertEqual(optional_turn_sequence(state, fallback=-2), -2)
        self.assertEqual(optional_turn_sequence(state, fallback=True), 0)
        state.turn_sequence = False
        self.assertIsNone(optional_turn_sequence(state))
        self.assertIsNone(optional_turn_sequence(state, fallback="4"))
        self.assertIsNone(optional_turn_sequence(None))

    def test_player_lookup_requires_a_mapping_and_returns_the_live_identity(self):
        player = SimpleNamespace(in_game=True)
        state = SimpleNamespace(players=MappingProxyType({"p1": player}))
        self.assertIs(player_state(SimpleNamespace(state=state), "p1"), player)
        self.assertIsNone(player_state(state, ""))
        self.assertIsNone(player_state(state, "missing"))
        self.assertIsNone(player_state(SimpleNamespace(players=[player]), "p1"))
        self.assertIsNone(player_state(None, "p1"))

    def test_active_seat_enumeration_preserves_precedence_and_empty_fallback(self):
        state = SimpleNamespace(turn_order=("p2", "p1"), players={"p1": object(), "p2": object()})
        host = SimpleNamespace(state=state, active_seats=("p3", 4))
        self.assertEqual(active_seats(host), ("p3", "4"))
        host.active_seats = ()
        self.assertEqual(active_seats(host), ("p2", "p1"))
        state.turn_order = ()
        self.assertEqual(active_seats(host), ("p1", "p2"))
        state.players = []
        self.assertEqual(active_seats(host), ())
        self.assertEqual(active_seats(None), ())

    def test_in_game_reader_treats_an_explicit_empty_active_set_as_exclusion(self):
        player = SimpleNamespace()
        host = SimpleNamespace(state=SimpleNamespace(players={"p1": player}))
        self.assertTrue(player_in_game(host, "p1"))
        host.active_seats = ()
        self.assertFalse(player_in_game(host, "p1"))
        host.active_seats = ("p1",)
        self.assertTrue(player_in_game(host, "p1"))
        player.eliminated = True
        self.assertFalse(player_in_game(host, "p1"))
        player.eliminated = False
        player.in_game = False
        self.assertFalse(player_in_game(host, "p1"))
        self.assertFalse(player_in_game(host, "missing"))

    def test_characteristic_readers_preserve_their_different_tuple_orders(self):
        card = SimpleNamespace(type_line="Legendary Creature — Human", annotations={})
        self.assertEqual(card_type_parts(None, card), ({"creature"}, {"human"}, {"legendary"}))
        self.assertEqual(reordered_card_type_parts(None, card), ({"legendary"}, {"creature"}, {"human"}))
        self.assertTrue(all(isinstance(part, frozenset) for part in card_type_parts(None, card)))
        self.assertTrue(all(isinstance(part, frozenset) for part in reordered_card_type_parts(None, card)))

    def test_type_line_precedence_remains_printed_then_annotation_then_record(self):
        record = SimpleNamespace(type_line="Sorcery")
        host = SimpleNamespace(card_db=SimpleNamespace(lookup=lambda name: record))
        card = SimpleNamespace(type_line="Creature — Elf", annotations={"type_line": "Artifact"}, printed_name="Sample")
        self.assertEqual(card_type_parts(host, card), ({"creature"}, {"elf"}, set()))
        card.type_line = ""
        self.assertEqual(card_type_parts(host, card), ({"artifact"}, set(), set()))
        card.annotations = {}
        self.assertEqual(card_type_parts(host, card), ({"sorcery"}, set(), set()))
        card.type_line = " "
        self.assertEqual(card_type_parts(host, card), (set(), set(), set()))

    def test_annotation_fallback_keeps_distinct_falsy_member_rules(self):
        card = SimpleNamespace(annotations={
            "types": (None, "", 0, "CREATURE"),
            "subtypes": (0, "ELF"),
            "supertypes": (False, "LEGENDARY"),
        })
        self.assertEqual(card_type_parts(None, card), ({"creature"}, {"elf"}, {"legendary"}))
        self.assertEqual(reordered_card_type_parts(None, card), (
            {"false", "legendary"}, {"none", "", "0", "creature"}, {"0", "elf"},
        ))

    def test_missing_record_fallback_retains_lookup_order_and_repetition(self):
        calls = []

        def by_oracle_id(value):
            calls.append(("id", value))
            return None

        def lookup(value):
            calls.append(("name", value))
            return None

        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=by_oracle_id, lookup=lookup))
        card = SimpleNamespace(oracle_id="oracle", printed_name="Sample", annotations={})
        self.assertEqual(card_type_parts(host, card), (set(), set(), set()))
        self.assertEqual(calls, [("id", "oracle"), ("name", "Sample")] * 2)
        self.assertEqual(card_type_parts(host, None), (set(), set(), set()))


class _TracedBindingEffect(UserDict):
    def __init__(self, values, events):
        super().__init__(values)
        self.events = events

    def get(self, key, default=None):
        self.events.append(("get", key))
        return self.data.get(key, default)

    def keys(self):
        self.events.append(("copy",))
        return self.data.keys()


class _TracedBindingItem(SimpleNamespace):
    def __getattribute__(self, name):
        if name in {"controller", "ref", "source_object_id", "context"}:
            object.__getattribute__(self, "events").append(("item", name))
        return super().__getattribute__(name)


class SemanticStackBindingContractTests(unittest.TestCase):
    cases = (
        (bind_controller_source, ASSEMBLED_ALPHAS_OP, False),
        (bind_controller_source_object, SOKENZAN_SMELTER_OP, True),
    )

    def test_unknown_operations_do_not_read_the_stack_item(self):
        for binder, _, _ in self.cases:
            with self.subTest(binder=binder.__name__):
                events = []
                raw = _TracedBindingEffect({"op": "unsupported:binding"}, events)
                item = _TracedBindingItem(events=events)
                self.assertIsNone(binder(None, item, raw))
                self.assertEqual(events, [("get", "op")])

    def test_missing_controller_fails_before_source_reads_or_copy(self):
        for binder, op, _ in self.cases:
            with self.subTest(binder=binder.__name__):
                events = []
                raw = _TracedBindingEffect({"op": op, "controller": False}, events)
                item = _TracedBindingItem(events=events, controller=0)
                with self.assertRaisesRegex(SemanticNodeError, f"^Missing controller for {op}$") as raised:
                    binder(None, item, raw)
                self.assertIs(type(raised.exception), SemanticNodeError)
                self.assertEqual(events, [("get", "op"), ("get", "controller"), ("item", "controller")])

    def test_fallback_read_order_precedes_the_shallow_copy(self):
        for binder, op, includes_object in self.cases:
            with self.subTest(binder=binder.__name__):
                events, payload = [], []
                original = {"op": op, "payload": payload, "controller": 0, "source_ref": None}
                raw = _TracedBindingEffect(original, events)
                item = _TracedBindingItem(events=events, controller="p2", ref="source:public",
                                          source_object_id="source:physical", context=None)
                result = binder(None, item, raw)
                expected = [("get", "op"), ("get", "controller"), ("item", "controller"),
                            ("get", "source_ref"), ("item", "ref")]
                if includes_object:
                    expected += [("get", "source_object_id"), ("item", "source_object_id")]
                expected += [("copy",)]
                if not includes_object:
                    expected += [("item", "context")]
                self.assertEqual(events, expected)
                self.assertEqual(result["controller"], "p2")
                self.assertEqual(result["source_ref"], "source:public")
                self.assertIs(result["payload"], payload)
                self.assertEqual(raw.data, original)
                self.assertIsNot(result, raw.data)
                self.assertEqual(list(result), list(original) + (["source_object_id"] if includes_object else []))
                if includes_object:
                    self.assertEqual(result["source_object_id"], "source:physical")

    def test_explicit_fields_avoid_fallback_and_keep_conversion_order(self):
        for binder, op, includes_object in self.cases:
            with self.subTest(binder=binder.__name__):
                events = []
                raw = _TracedBindingEffect({"op": op, "controller": 7, "source_ref": 8,
                                           "source_object_id": 9}, events)
                result = binder(None, _TracedBindingItem(events=events, context=None), raw)
                expected = [("get", "op"), ("get", "controller"), ("get", "source_ref")]
                if includes_object:
                    expected += [("get", "source_object_id")]
                expected += [("copy",)]
                if not includes_object:
                    expected += [("item", "context")]
                self.assertEqual(events, expected)
                self.assertEqual((result["controller"], result["source_ref"]), ("7", "8"))
                self.assertEqual(result["source_object_id"], "9" if includes_object else 9)

    def test_empty_source_object_does_not_insert_or_overwrite_a_raw_value(self):
        item = SimpleNamespace(controller="p1", ref="source", source_object_id="")
        for explicit in ({}, {"source_object_id": False}, {"source_object_id": None}):
            with self.subTest(explicit=explicit):
                raw = {"op": SOKENZAN_SMELTER_OP, **explicit}
                result = bind_controller_source_object(None, item, raw)
                if explicit:
                    self.assertIs(result["source_object_id"], explicit["source_object_id"])
                else:
                    self.assertNotIn("source_object_id", result)

    def test_family_context_still_fills_only_supported_missing_fields(self):
        modes = []
        raw = {"op": ASSEMBLED_ALPHAS_OP, "modes": modes}
        item = SimpleNamespace(controller="p1", ref="source", context={
            "modes": ("replacement",), "target_player": "p2", "unrelated": "private",
        })
        result = bind_controller_source(None, item, raw)
        self.assertIs(result["modes"], modes)
        self.assertEqual(result["target_player"], "p2")
        self.assertNotIn("unrelated", result)
        self.assertEqual(raw, {"op": ASSEMBLED_ALPHAS_OP, "modes": []})

    def test_copy_failures_propagate_the_original_exception(self):
        for binder, op, _ in self.cases:
            with self.subTest(binder=binder.__name__):
                error = RuntimeError("mapping copy failed")
                raw = _TracedBindingEffect({"op": op}, [])
                raw.keys = Mock(side_effect=error)
                item = SimpleNamespace(controller="p1", ref="source", source_object_id="object")
                with self.assertRaises(RuntimeError) as raised:
                    binder(None, item, raw)
                self.assertIs(raised.exception, error)


class _ChangingResolutionStack:
    def __init__(self, *stacks):
        self.stacks = iter(stacks)
        self.reads = 0

    @property
    def state(self):
        self.reads += 1
        return SimpleNamespace(stack=next(self.stacks))


class ResolvingStackContractTests(unittest.TestCase):
    message = "Mr. House die-roll ability requires its current resolving stack item"

    def _execute(self, sink, intent):
        from quorune.rules import retained_die_roll

        occurrence = SimpleNamespace(results=[2, 5])
        with patch.object(retained_die_roll, "plan_replaced_game_die", return_value=occurrence) as plan, \
                patch.object(retained_die_roll, "publish_replaced_game_die") as publish:
            result = execute_mr_house_roll_dice_intent(sink, intent)
        return result, occurrence, plan, publish

    def test_nonempty_stack_is_read_twice_and_selected_item_identity_is_retained(self):
        ignored = SimpleNamespace(ref="first-read-only")
        context = SimpleNamespace(get=Mock(return_value=True))
        selected = SimpleNamespace(ref="stack-ref", controller="p1", context=context)
        sink = _ChangingResolutionStack([ignored], [selected])
        intent = SimpleNamespace(stack_ref="stack-ref", actor="p1", dice_count=2)
        result, occurrence, plan, publish = self._execute(sink, intent)
        self.assertEqual(sink.reads, 2)
        self.assertEqual(result, (2, 5))
        self.assertIs(plan.call_args.args[1], selected)
        self.assertIs(publish.call_args.args[1], selected)
        plan.assert_called_once_with(sink, selected, sides=6, instruction_pointer=0, count=2)
        publish.assert_called_once_with(sink, selected, occurrence, instruction_pointer=0)
        context.get.assert_called_once_with("currently_resolving")

    def test_empty_or_null_top_stops_before_reading_intent_attributes(self):
        for stack, reads in (([], 1), ([None], 2)):
            with self.subTest(stack=stack):
                sink = _ChangingResolutionStack(stack, stack)
                with self.assertRaises(SemanticNodeError) as caught:
                    self._execute(sink, object())
                self.assertIs(type(caught.exception), SemanticNodeError)
                self.assertEqual(str(caught.exception), self.message)
                self.assertEqual(sink.reads, reads)

    def test_ref_and_controller_failures_skip_later_attributes_and_lower_items(self):
        lower = SimpleNamespace(ref="expected", controller="p1", context={"currently_resolving": True})
        cases = (
            (SimpleNamespace(ref="wrong"), SimpleNamespace(stack_ref="expected")),
            (SimpleNamespace(ref="expected", controller="wrong"),
             SimpleNamespace(stack_ref="expected", actor="p1")),
        )
        for top, intent in cases:
            with self.subTest(top=top):
                stack = [lower, top]
                sink = _ChangingResolutionStack(stack, stack)
                with self.assertRaises(SemanticNodeError) as caught:
                    self._execute(sink, intent)
                self.assertEqual(str(caught.exception), self.message)
                self.assertEqual(sink.reads, 2)

    def test_currently_resolving_requires_true_identity(self):
        intent = SimpleNamespace(stack_ref="stack", actor="p1", dice_count=1)
        for flag in (None, False, 1, "yes"):
            with self.subTest(flag=flag):
                item = SimpleNamespace(ref="stack", controller="p1", context={"currently_resolving": flag})
                sink = _ChangingResolutionStack([item], [item])
                with self.assertRaises(SemanticNodeError) as caught:
                    self._execute(sink, intent)
                self.assertEqual(str(caught.exception), self.message)

    def test_context_protocol_error_propagates_without_replacement(self):
        error = RuntimeError("context read failed")
        item = SimpleNamespace(ref="stack", controller="p1", context=SimpleNamespace(get=Mock(side_effect=error)))
        sink = _ChangingResolutionStack([item], [item])
        intent = SimpleNamespace(stack_ref="stack", actor="p1", dice_count=1)
        with self.assertRaises(RuntimeError) as caught:
            self._execute(sink, intent)
        self.assertIs(caught.exception, error)
        self.assertEqual(sink.reads, 2)


class MatchingResolvingStackContractTests(unittest.TestCase):
    readers = (require_combat_resolving_item, require_counter_resolving_item)

    def test_highest_matching_item_can_be_below_the_top(self):
        lower = SimpleNamespace(ref="stack:1", controller="p1", context={"currently_resolving": True})
        selected = SimpleNamespace(ref="stack:1", controller="p1", context={"currently_resolving": True})
        nonboolean = SimpleNamespace(ref="stack:1", controller="p1", context={"currently_resolving": 1})
        wrong_actor = SimpleNamespace(ref="stack:1", controller="p2")
        wrong_ref = SimpleNamespace(ref="stack:2")
        for reader in self.readers:
            sink = _ChangingResolutionStack([lower, selected, nonboolean, wrong_actor, wrong_ref])
            self.assertIs(reader(sink, "stack:1", "p1", "Counter effect"), selected)
            self.assertEqual(sink.reads, 1)

    def test_no_match_raises_the_existing_error(self):
        inactive = SimpleNamespace(ref="stack:1", controller="p1", context={"currently_resolving": False})
        for reader in self.readers:
            sink = _ChangingResolutionStack([inactive])
            with self.assertRaises(SemanticNodeError) as caught:
                reader(sink, "stack:1", "p1", "Counter effect")
            self.assertIs(type(caught.exception), SemanticNodeError)
            self.assertEqual(str(caught.exception), "Counter effect requires its current resolving stack item")


if __name__ == "__main__":
    unittest.main()
