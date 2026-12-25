"""Tests for P2 Stage B batch ``p2-sb-244`` (bundle ``p2-b6-04``).

Covers:
1. Dragon's Fire (``7237d607-2613-4786-96d6-55792c2e02b9``)
   - No Dragon chosen -> deals 3 damage to target creature or planeswalker.
   - Reveal Dragon card from hand -> deals damage equal to that card's power.
   - Choose Dragon you control -> uses current power at resolution (CR 608.2b).
   - Chosen Dragon leaves battlefield before resolution -> uses LKI power (CR 608.2h).
   - Non-Dragon card with "Dragon" in its name is NOT a legal Dragon choice.
   - Target becomes illegal -> fizzles with no damage dealt.
2. Pigment Storm (``89abdf4c-ba9d-4602-ae50-cf79c68ea08d``)
   - Deals 5 damage to target creature; excess beyond toughness dealt to controller.
   - Already marked damage reduces lethal damage needed (more excess to controller).
   - Toughness >= 5 -> all 5 damage marked on creature, 0 excess to controller.
   - Target becomes illegal -> fizzles with no damage dealt to any player.
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_dragon_pigment_runtime import (
    DRAGONS_FIRE_CAPABILITY,
    DRAGONS_FIRE_EVENT,
    DRAGONS_FIRE_NAME,
    DRAGONS_FIRE_OP,
    DRAGONS_FIRE_OPTION_NONE,
    DRAGONS_FIRE_ORACLE_ID,
    DRAGONS_FIRE_TARGET_OP,
    PIGMENT_STORM_CAPABILITY,
    PIGMENT_STORM_EVENT,
    PIGMENT_STORM_NAME,
    PIGMENT_STORM_OP,
    PIGMENT_STORM_ORACLE_ID,
    DragonsFireIntent,
    PigmentStormIntent,
    bind_p2_b6_04_effect,
    legal_dragon_creatures,
    legal_dragon_hand_cards,
    legal_dragons_fire_dragon_options,
    legal_dragons_fire_targets,
    legal_pigment_storm_targets,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from stack_item_support import make_effect_stack_item

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_04.json"


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.card_db = None
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
                phase=self.state.phase or "main1",
                step=self.state.step or "main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True, life=40)
    p2 = PlayerState(seat="p2", name="p2", in_game=True, life=40)
    state = GameState(
        game_id="test-p2-sb-244",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "deck1", "p2": "deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = 1
    state.active_player = "p1"
    state.phase = "main1"
    state.step = "main"
    return state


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
    type_line: str,
    power: int | None = None,
    toughness: int | None = None,
    loyalty: int | None = None,
    marked_damage: int = 0,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if loyalty is not None:
        ann["loyalty"] = loyalty
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    pstate = state.players[controller if zone == "battlefield" else owner]
    zone_list = pstate.zones.setdefault(zone, [])
    if object_id not in zone_list:
        zone_list.append(object_id)
    return card


def _make_stack_item(
    ref: str,
    label: str,
    controller: str,
    op: str,
    source_object_id: str = "src-1",
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack-{ref}",
        label=label,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
    )


class TestP2SB244(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_244(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertNotIn("oracle_id", node)

        registry = default_semantic_choice_registry()
        for op in (DRAGONS_FIRE_OP, DRAGONS_FIRE_TARGET_OP, PIGMENT_STORM_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        state = _make_state()
        sink = _FakeSink(state)
        item = _make_stack_item("df-stack", DRAGONS_FIRE_NAME, "p1", DRAGONS_FIRE_OP)
        bound = bind_p2_b6_04_effect(sink, item, {"op": DRAGONS_FIRE_OP})
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "df-stack")

        orig_item, orig_effect = _bind_original_occurrence_result(
            sink,
            item,
            {"op": PIGMENT_STORM_OP},
        )
        self.assertIs(orig_item, item)
        self.assertEqual(orig_effect["op"], PIGMENT_STORM_OP)
        self.assertEqual(orig_effect["controller"], "p1")

    def test_dragons_fire_base_3_damage_creature_and_planeswalker_p2_sb_244(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target_c = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id="00000000-0000-0000-0000-000000000001",
            name="Hill Giant",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Giant",
            power=3,
            toughness=3,
        )
        target_pw = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id="00000000-0000-0000-0000-000000000002",
            name="Sample Walker",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Legendary Planeswalker — Test",
            loyalty=5,
            counters={"loyalty": 5},
        )
        # Spell with "Dragon" only in name should NOT appear as a Dragon card option.
        _add_card(
            state,
            object_id="3",
            ref="obj:3",
            oracle_id=DRAGONS_FIRE_ORACLE_ID,
            name=DRAGONS_FIRE_NAME,
            zone="hand",
            owner="p1",
            controller="p1",
            type_line="Instant",
        )
        self.assertEqual(legal_dragon_hand_cards(sink, "p1"), ())
        self.assertEqual(legal_dragon_creatures(sink, "p1"), ())
        self.assertEqual(legal_dragons_fire_dragon_options(sink, "p1"), (DRAGONS_FIRE_OPTION_NONE,))
        self.assertEqual(legal_dragons_fire_targets(sink), ("obj:1", "obj:2"))

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(DRAGONS_FIRE_OP)
        h2 = registry.handler_for_operation(DRAGONS_FIRE_TARGET_OP)
        item = _make_stack_item("df-1", DRAGONS_FIRE_NAME, "p1", DRAGONS_FIRE_OP)

        prep1 = h1.prepare(sink, item, {"op": DRAGONS_FIRE_OP, "controller": "p1", "source_ref": "df-1"})
        comp1 = h1.complete(sink, item, {"op": DRAGONS_FIRE_OP, "controller": "p1", "source_ref": "df-1"}, prep1.request, DRAGONS_FIRE_OPTION_NONE)
        eff2 = comp1.prepend_effects[0]

        prep2 = h2.prepare(sink, item, eff2)
        comp2 = h2.complete(sink, item, eff2, prep2.request, "obj:1")
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(target_c.marked_damage, 3)

        # Also test planeswalker damage
        intent_pw = DragonsFireIntent(
            controller="p1",
            source_ref="df-2",
            target_ref="obj:2",
        )
        execute_creation_intent(sink, intent_pw)
        self.assertEqual(target_pw.counters["loyalty"], 2)
        self.assertEqual(state.events[-1].code, DRAGONS_FIRE_EVENT)
        self.assertEqual(state.events[-1].details["damage"], 3)

    def test_dragons_fire_reveal_hand_dragon_p2_sb_244(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="10",
            ref="obj:10",
            oracle_id="00000000-0000-0000-0000-000000000010",
            name="Elder Dragon",
            zone="hand",
            owner="p1",
            controller="p1",
            type_line="Creature — Dragon",
            power=7,
            toughness=7,
        )
        target = _add_card(
            state,
            object_id="11",
            ref="obj:11",
            oracle_id="00000000-0000-0000-0000-000000000011",
            name="Wall",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Wall",
            power=0,
            toughness=8,
        )
        self.assertEqual(legal_dragon_hand_cards(sink, "p1"), ("obj:10",))
        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(DRAGONS_FIRE_OP)
        h2 = registry.handler_for_operation(DRAGONS_FIRE_TARGET_OP)
        item = _make_stack_item("df-hand", DRAGONS_FIRE_NAME, "p1", DRAGONS_FIRE_OP)
        prep1 = h1.prepare(sink, item, {"op": DRAGONS_FIRE_OP, "controller": "p1", "source_ref": "df-hand"})
        comp1 = h1.complete(sink, item, {"op": DRAGONS_FIRE_OP, "controller": "p1", "source_ref": "df-hand"}, prep1.request, "hand:obj:10")
        eff2 = comp1.prepend_effects[0]
        self.assertEqual(eff2["recorded_power"], 7)

        prep2 = h2.prepare(sink, item, eff2)
        comp2 = h2.complete(sink, item, eff2, prep2.request, "obj:11")
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(target.marked_damage, 7)
        self.assertEqual(state.events[-1].details["damage"], 7)
        self.assertFalse(state.events[-1].details["used_lki"])

    def test_dragons_fire_battlefield_dragon_current_power_and_lki_p2_sb_244(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        dragon = _add_card(
            state,
            object_id="20",
            ref="obj:20",
            oracle_id="00000000-0000-0000-0000-000000000020",
            name="Shivan Dragon",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Creature — Dragon",
            power=5,
            toughness=5,
            counters={"+1/+1": 0},
        )
        target = _add_card(
            state,
            object_id="21",
            ref="obj:21",
            oracle_id="00000000-0000-0000-0000-000000000021",
            name="Behemoth",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Beast",
            power=6,
            toughness=8,
        )
        # Dragon gets +2/+2 before resolution -> uses CURRENT power 7 (not recorded 5).
        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(DRAGONS_FIRE_OP)
        h2 = registry.handler_for_operation(DRAGONS_FIRE_TARGET_OP)
        item = _make_stack_item("df-bf", DRAGONS_FIRE_NAME, "p1", DRAGONS_FIRE_OP)
        prep1 = h1.prepare(sink, item, {"op": DRAGONS_FIRE_OP, "controller": "p1", "source_ref": "df-bf"})
        comp1 = h1.complete(sink, item, {"op": DRAGONS_FIRE_OP, "controller": "p1", "source_ref": "df-bf"}, prep1.request, "battlefield:obj:20")
        eff2 = comp1.prepend_effects[0]

        dragon.counters["+1/+1"] = 2
        prep2 = h2.prepare(sink, item, eff2)
        comp2 = h2.complete(sink, item, eff2, prep2.request, "obj:21")
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(target.marked_damage, 7)
        self.assertFalse(state.events[-1].details["used_lki"])

        # Now Dragon leaves battlefield -> uses recorded LKI power 5.
        dragon.zone = "graveyard"
        target.marked_damage = 0
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(target.marked_damage, 5)
        self.assertTrue(state.events[-1].details["used_lki"])

    def test_dragons_fire_fizzle_on_illegal_target_p2_sb_244(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="30",
            ref="obj:30",
            oracle_id="00000000-0000-0000-0000-000000000030",
            name="Bear",
            zone="graveyard",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        execute_creation_intent(
            sink,
            DragonsFireIntent(controller="p1", source_ref="df-fizzle", target_ref="obj:30"),
        )
        self.assertEqual(target.marked_damage, 0)
        self.assertTrue(state.events[-1].details["fizzled"])

    def test_pigment_storm_excess_damage_and_marked_damage_p2_sb_244(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        small = _add_card(
            state,
            object_id="40",
            ref="obj:40",
            oracle_id="00000000-0000-0000-0000-000000000040",
            name="Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Goblin",
            power=2,
            toughness=2,
        )
        big = _add_card(
            state,
            object_id="41",
            ref="obj:41",
            oracle_id="00000000-0000-0000-0000-000000000041",
            name="Colossus",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Giant",
            power=6,
            toughness=6,
        )
        damaged = _add_card(
            state,
            object_id="42",
            ref="obj:42",
            oracle_id="00000000-0000-0000-0000-000000000042",
            name="Ogre",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Ogre",
            power=4,
            toughness=4,
            marked_damage=2,
        )
        self.assertEqual(legal_pigment_storm_targets(sink), ("obj:40", "obj:41", "obj:42"))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PIGMENT_STORM_OP)
        item = _make_stack_item("ps-1", PIGMENT_STORM_NAME, "p1", PIGMENT_STORM_OP)

        # Case 1: 5 damage to 2/2 -> 2 to creature, 3 excess to p2 (40 -> 37).
        prep = handler.prepare(sink, item, {"op": PIGMENT_STORM_OP, "controller": "p1", "source_ref": "ps-1"})
        comp = handler.complete(sink, item, {"op": PIGMENT_STORM_OP, "controller": "p1", "source_ref": "ps-1"}, prep.request, "obj:40")
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(small.marked_damage, 2)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertEqual(state.events[-1].code, PIGMENT_STORM_EVENT)
        self.assertEqual(state.events[-1].details["excess_damage"], 3)

        # Case 2: 5 damage to 6/6 -> 5 to creature, 0 excess to p2 (still 37).
        execute_creation_intent(
            sink,
            PigmentStormIntent(controller="p1", source_ref="ps-2", target_ref="obj:41"),
        )
        self.assertEqual(big.marked_damage, 5)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertEqual(state.events[-1].details["excess_damage"], 0)

        # Case 3: 5 damage to 4/4 with 2 already marked -> 2 to creature (total 4), 3 excess to p2 (37 -> 34).
        execute_creation_intent(
            sink,
            PigmentStormIntent(controller="p1", source_ref="ps-3", target_ref="obj:42"),
        )
        self.assertEqual(damaged.marked_damage, 4)
        self.assertEqual(state.players["p2"].life, 34)
        self.assertEqual(state.events[-1].details["damage_to_creature"], 2)
        self.assertEqual(state.events[-1].details["excess_damage"], 3)

    def test_pigment_storm_fizzle_no_player_damage_p2_sb_244(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="50",
            ref="obj:50",
            oracle_id=PIGMENT_STORM_ORACLE_ID,
            name="Removed Creature",
            zone="exile",
            owner="p2",
            controller="p2",
            type_line="Creature — Elf",
            power=1,
            toughness=1,
        )
        execute_creation_intent(
            sink,
            PigmentStormIntent(controller="p1", source_ref="ps-fizzle", target_ref="obj:50"),
        )
        self.assertEqual(target.marked_damage, 0)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertTrue(state.events[-1].details["fizzled"])


if __name__ == "__main__":
    unittest.main()
