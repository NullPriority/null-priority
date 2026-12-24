"""Tests for P2 Batch 7 ``p2-sb-325`` (``p2-b7-25``):
- Flames of the Raze-Boar
- Homing Lightning
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_flames_homing_runtime import (
    FLAMES_OF_THE_RAZE_BOAR_CAPABILITY,
    FLAMES_OF_THE_RAZE_BOAR_EVENT,
    FLAMES_OF_THE_RAZE_BOAR_OP,
    FLAMES_OF_THE_RAZE_BOAR_STATS_KEY,
    HOMING_LIGHTNING_CAPABILITY,
    HOMING_LIGHTNING_EVENT,
    HOMING_LIGHTNING_OP,
    HOMING_LIGHTNING_STATS_KEY,
    bind_p2_b7_25_effect,
)

FLAMES_OID = "da8dd2ee-0ce3-4ce6-abb9-7444cefcbe83"
HOMING_OID = "6e7f8e25-49a9-49a0-9bf4-129439344550"
BEAR_OID = "00000000-0000-0000-0000-000000000101"
BEAST_OID = "00000000-0000-0000-0000-000000000102"
GOBLIN_OID = "00000000-0000-0000-0000-000000000103"


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in seats
    }
    return GameState(
        game_id="test-p2-sb-325",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str,
    type_line: str = "Creature — Bear",
    power: str | None = "2",
    toughness: str | None = "2",
    extra_annotations: dict | None = None,
) -> CardInstance:
    annotations: dict = {"type_line": type_line, "name": name}
    if power is not None:
        annotations["power"] = power
    if toughness is not None:
        annotations["toughness"] = toughness
    if extra_annotations:
        annotations.update(extra_annotations)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra: dict | None = None,
) -> StackItem:
    effect = {"op": op, "p2_b7_25_version": 1, "player": "$controller"}
    if extra:
        effect.update(extra)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context={"effects": [effect]},
    )


class TestP2Sb325(unittest.TestCase):
    def test_registry_and_binding_p2_sb_325(self) -> None:
        registry = default_semantic_choice_registry()
        flames_handler = registry.handler_for_operation(FLAMES_OF_THE_RAZE_BOAR_OP)
        homing_handler = registry.handler_for_operation(HOMING_LIGHTNING_OP)

        self.assertEqual(flames_handler.capability, FLAMES_OF_THE_RAZE_BOAR_CAPABILITY)
        self.assertEqual(flames_handler.schema_version, 1)
        self.assertTrue(flames_handler.rule_references)
        self.assertEqual(homing_handler.capability, HOMING_LIGHTNING_CAPABILITY)
        self.assertEqual(homing_handler.schema_version, 1)
        self.assertTrue(homing_handler.rule_references)

        state = _make_state()
        item = _make_stack_item(
            ref="stk-1",
            stack_id="1",
            label="Flames of the Raze-Boar",
            controller="p1",
            source_object_id="flames-1",
            op=FLAMES_OF_THE_RAZE_BOAR_OP,
        )
        bound = bind_p2_b7_25_effect(
            SimpleNamespace(state=state),
            item,
            item.context["effects"][0],
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stk-1")

    def test_flames_without_ferocious_deals_only_4_to_target_p2_sb_325(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="c-p1-bear",
            ref="ref-p1-bear",
            oracle_id=BEAR_OID,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power="2",
        )
        p2_target = _add_card(
            state,
            object_id="c-p2-a",
            ref="ref-p2-a",
            oracle_id=BEAR_OID,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="2",
        )
        p2_other = _add_card(
            state,
            object_id="c-p2-b",
            ref="ref-p2-b",
            oracle_id=GOBLIN_OID,
            name="Raging Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FLAMES_OF_THE_RAZE_BOAR_OP)
        item = _make_stack_item(
            ref="stk-flames",
            stack_id="10",
            label="Flames of the Raze-Boar",
            controller="p1",
            source_object_id="flames-10",
            op=FLAMES_OF_THE_RAZE_BOAR_OP,
        )
        effect = bind_p2_b7_25_effect(sink, item, item.context["effects"][0])
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertNotIn("ref-p1-bear", prep.request.choice.legal_refs)
        self.assertIn("ref-p2-a", prep.request.choice.legal_refs)
        self.assertIn("ref-p2-b", prep.request.choice.legal_refs)

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, "ref-p2-a")
        self.assertEqual(len(completion.intents), 1)
        execute_creation_intent(sink, completion.intents[0])

        self.assertEqual(p2_target.marked_damage, 4)
        self.assertEqual(p2_other.marked_damage, 0)
        self.assertEqual(state.players["p1"].stats[FLAMES_OF_THE_RAZE_BOAR_STATS_KEY][0]["ferocious_active"], False)
        self.assertEqual(sink.logs[-1][1], FLAMES_OF_THE_RAZE_BOAR_EVENT)

    def test_flames_with_ferocious_damages_only_same_opponent_other_creatures_p2_sb_325(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        p1_beast = _add_card(
            state,
            object_id="c-p1-beast",
            ref="ref-p1-beast",
            oracle_id=BEAST_OID,
            name="Ravenous Baloth",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power="4",
            toughness="4",
        )
        p2_target = _add_card(
            state,
            object_id="c-p2-a",
            ref="ref-p2-a",
            oracle_id=BEAR_OID,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="2",
        )
        p2_other = _add_card(
            state,
            object_id="c-p2-b",
            ref="ref-p2-b",
            oracle_id=GOBLIN_OID,
            name="Raging Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="1",
        )
        p3_creature = _add_card(
            state,
            object_id="c-p3-a",
            ref="ref-p3-a",
            oracle_id=GOBLIN_OID,
            name="Raging Goblin",
            zone="battlefield",
            owner="p3",
            controller="p3",
            power="1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FLAMES_OF_THE_RAZE_BOAR_OP)
        item = _make_stack_item(
            ref="stk-flames-2",
            stack_id="11",
            label="Flames of the Raze-Boar",
            controller="p1",
            source_object_id="flames-11",
            op=FLAMES_OF_THE_RAZE_BOAR_OP,
        )
        effect = bind_p2_b7_25_effect(sink, item, item.context["effects"][0])
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, "ref-p1-beast")

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, "ref-p2-a")
        execute_creation_intent(sink, completion.intents[0])

        self.assertEqual(p2_target.marked_damage, 4)
        self.assertEqual(p2_other.marked_damage, 2)
        self.assertEqual(p3_creature.marked_damage, 0)
        self.assertEqual(p1_beast.marked_damage, 0)
        record = state.players["p1"].stats[FLAMES_OF_THE_RAZE_BOAR_STATS_KEY][0]
        self.assertTrue(record["ferocious_active"])
        self.assertEqual(record["total_damage_dealt"], 6)

    def test_flames_no_legal_target_auto_continues_p2_sb_325(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FLAMES_OF_THE_RAZE_BOAR_OP)
        item = _make_stack_item(
            ref="stk-flames-empty",
            stack_id="12",
            label="Flames of the Raze-Boar",
            controller="p1",
            source_object_id="flames-12",
            op=FLAMES_OF_THE_RAZE_BOAR_OP,
        )
        effect = bind_p2_b7_25_effect(sink, item, item.context["effects"][0])
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        completion = handler.complete(sink, item, prep.continuation_effect, None, None)
        execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(state.players["p1"].stats[FLAMES_OF_THE_RAZE_BOAR_STATS_KEY][0]["total_damage_dealt"], 0)

    def test_homing_lightning_damages_all_same_name_creatures_p2_sb_325(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        p1_goblin = _add_card(
            state,
            object_id="c-p1-g",
            ref="ref-p1-g",
            oracle_id=GOBLIN_OID,
            name="Raging Goblin",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power="1",
        )
        p2_goblin_1 = _add_card(
            state,
            object_id="c-p2-g1",
            ref="ref-p2-g1",
            oracle_id=GOBLIN_OID,
            name="Raging Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="1",
        )
        p3_goblin = _add_card(
            state,
            object_id="c-p3-g",
            ref="ref-p3-g",
            oracle_id=GOBLIN_OID,
            name="Raging Goblin",
            zone="battlefield",
            owner="p3",
            controller="p3",
            power="1",
        )
        p2_bear = _add_card(
            state,
            object_id="c-p2-bear",
            ref="ref-p2-bear",
            oracle_id=BEAR_OID,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="2",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(HOMING_LIGHTNING_OP)
        item = _make_stack_item(
            ref="stk-homing",
            stack_id="20",
            label="Homing Lightning",
            controller="p1",
            source_object_id="homing-20",
            op=HOMING_LIGHTNING_OP,
        )
        effect = bind_p2_b7_25_effect(sink, item, item.context["effects"][0])
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, "ref-p2-g1")
        execute_creation_intent(sink, completion.intents[0])

        self.assertEqual(p2_goblin_1.marked_damage, 4)
        self.assertEqual(p1_goblin.marked_damage, 4)
        self.assertEqual(p3_goblin.marked_damage, 4)
        self.assertEqual(p2_bear.marked_damage, 0)
        record = state.players["p1"].stats[HOMING_LIGHTNING_STATS_KEY][0]
        self.assertEqual(record["total_damage_dealt"], 12)
        self.assertEqual(sink.logs[-1][1], HOMING_LIGHTNING_EVENT)

    def test_homing_lightning_nameless_face_down_does_not_splash_p2_sb_325(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        fd_1 = _add_card(
            state,
            object_id="c-fd-1",
            ref="ref-fd-1",
            oracle_id=BEAR_OID,
            name="",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="2",
            extra_annotations={"face_down": True},
        )
        fd_2 = _add_card(
            state,
            object_id="c-fd-2",
            ref="ref-fd-2",
            oracle_id=BEAR_OID,
            name="",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power="2",
            extra_annotations={"face_down": True},
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(HOMING_LIGHTNING_OP)
        item = _make_stack_item(
            ref="stk-homing-fd",
            stack_id="21",
            label="Homing Lightning",
            controller="p1",
            source_object_id="homing-21",
            op=HOMING_LIGHTNING_OP,
            extra={"target_ref": "ref-fd-1"},
        )
        effect = bind_p2_b7_25_effect(sink, item, item.context["effects"][0])
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        completion = handler.complete(sink, item, prep.continuation_effect, None, None)
        execute_creation_intent(sink, completion.intents[0])

        self.assertEqual(fd_1.marked_damage, 4)
        self.assertEqual(fd_2.marked_damage, 0)


if __name__ == "__main__":
    unittest.main()
