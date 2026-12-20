"""Unit tests for P2 Stage B batch ``p2-sb-267`` (bundle ``p2-b6-27``).

Covers:
1. Elrond, Lord of Rivendell (``099ae8f2-5c84-43ab-aaa1-ea69f2bba784``)
   - Trigger matches self and other controlled creatures, ignores lands / opponent creatures
   - Scry 1 top vs bottom, and empty library auto-continue
   - Per-source, per-turn resolution counter:
     * 1st resolution: scries 1, Ring does NOT tempt
     * 2nd resolution: scries 1, Ring tempts and chooses a Ring-bearer
     * 3rd resolution: scries 1, Ring does NOT tempt again
     * Next turn resets count; new source object ref (CR 400.7) resets count
   - Illegal scry placement and illegal Ring-bearer raise ``SemanticChoiceError``

2. Fear, Fire, Foes! (``35a0e085-df04-454d-b4d3-42db387bbad0``)
   - Marks damage as unpreventable for the current turn (and not other turns)
   - Deals X damage to target creature and 1 damage to each other creature
     controlled by the same controller (leaving other players' creatures untouched)
   - X = 0 still blocks damage prevention and deals 1 splash damage to siblings
   - Fizzles cleanly if target left battlefield before resolution
   - Auto-continues when no creatures exist on battlefield; rejects illegal target
   - Wire spec matches pinned card DB oracle text verbatim
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_elrond_fear_runtime import (
    ELROND_CAPABILITY,
    ELROND_EVENT,
    ELROND_NAME,
    ELROND_OP,
    ELROND_RING_BEARER_OP,
    ELROND_SCRY_BOTTOM,
    ELROND_SCRY_TOP,
    FEAR_FIRE_FOES_CAPABILITY,
    FEAR_FIRE_FOES_EVENT,
    FEAR_FIRE_FOES_NAME,
    FEAR_FIRE_FOES_OP,
    ElrondLordOfRivendellIntent,
    FearFireFoesIntent,
    elrond_resolution_count,
    elrond_ring_state,
    elrond_trigger_matches,
    is_damage_prevention_blocked,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

ELROND_OID = "099ae8f2-5c84-43ab-aaa1-ea69f2bba784"
FEAR_FIRE_FOES_OID = "35a0e085-df04-454d-b4d3-42db387bbad0"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"
LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
MOUNTAIN_OID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"


class _MockSink:
    """Lightweight host/sink wrapper around a real ``GameState``."""

    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        idx = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=idx,
                revision=idx,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for zone_name in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
            p.zones.setdefault(zone_name, [])
    return GameState(
        game_id="test_p2_sb_267",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    oracle_id: str,
    name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=object_id,
        ref=f"obj:{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effects: list[dict[str, Any]],
    context_extra: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {"effects": effects}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=f"stack:{stack_id}",
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context=ctx,
    )


class TestP2Sb267(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_p2_sb_267(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b6_27.json")
        self.assertTrue(spec_path.exists())
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        by_name = {h["card_name"]: h for h in data["handlers"]}
        self.assertEqual(set(by_name), {ELROND_NAME, FEAR_FIRE_FOES_NAME})

        elrond_rec = self.db.by_oracle_id(ELROND_OID)
        self.assertIsNotNone(elrond_rec)
        self.assertEqual(elrond_rec.name, ELROND_NAME)
        self.assertEqual(
            by_name[ELROND_NAME]["nodes"][0]["match"]["exact_material"],
            elrond_rec.oracle_text,
        )

        fff_rec = self.db.by_oracle_id(FEAR_FIRE_FOES_OID)
        self.assertIsNotNone(fff_rec)
        self.assertEqual(fff_rec.name, FEAR_FIRE_FOES_NAME)
        self.assertEqual(
            by_name[FEAR_FIRE_FOES_NAME]["nodes"][0]["match"]["exact_material"],
            fff_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        for op in (ELROND_OP, ELROND_RING_BEARER_OP, FEAR_FIRE_FOES_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_elrond_trigger_matches_only_self_and_controlled_creatures_p2_sb_267(self) -> None:
        state = _make_state(turn_sequence=1)
        elrond = _add_card(
            state,
            object_id="elrond_1",
            oracle_id=ELROND_OID,
            name=ELROND_NAME,
            type_line="Legendary Creature — Elf Noble",
            zone="battlefield",
            owner="p1",
        )
        bear = _add_card(
            state,
            object_id="bear_1",
            oracle_id=GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
        )
        land = _add_card(
            state,
            object_id="island_1",
            oracle_id=ISLAND_OID,
            name="Island",
            type_line="Basic Land — Island",
            zone="battlefield",
            owner="p1",
        )
        opp_bear = _add_card(
            state,
            object_id="opp_bear_1",
            oracle_id=GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        sink = _MockSink(state, self.db)
        self.assertTrue(elrond_trigger_matches(sink, "p1", elrond.ref, elrond))
        self.assertTrue(elrond_trigger_matches(sink, "p1", elrond.ref, bear))
        self.assertFalse(elrond_trigger_matches(sink, "p1", elrond.ref, land))
        self.assertFalse(elrond_trigger_matches(sink, "p1", elrond.ref, opp_bear))

    def test_elrond_scry_and_second_resolution_ring_tempts_p2_sb_267(self) -> None:
        state = _make_state(turn_sequence=1)
        elrond = _add_card(
            state,
            object_id="elrond_1",
            oracle_id=ELROND_OID,
            name=ELROND_NAME,
            type_line="Legendary Creature — Elf Noble",
            zone="battlefield",
            owner="p1",
        )
        elf = _add_card(
            state,
            object_id="elf_1",
            oracle_id=LLANOWAR_ELVES_OID,
            name="Llanowar Elves",
            type_line="Creature — Elf Druid",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="lib_1",
            oracle_id=ISLAND_OID,
            name="Island",
            type_line="Basic Land — Island",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="lib_2",
            oracle_id=MOUNTAIN_OID,
            name="Mountain",
            type_line="Basic Land — Mountain",
            zone="library",
            owner="p1",
        )
        sink = _MockSink(state, self.db)
        registry = default_semantic_choice_registry()
        scry_handler = registry.handler_for_operation(ELROND_OP)
        ring_handler = registry.handler_for_operation(ELROND_RING_BEARER_OP)

        item = _make_stack_item(
            stack_id="elrond_trig_1",
            label=ELROND_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id=elrond.object_id,
            effects=[{"op": ELROND_OP, "player": "$controller"}],
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": ELROND_OP, "controller": "p1", "source_ref": elrond.ref}
        )

        # 1st resolution: scry bottom, NO Ring temptation
        prep1 = scry_handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        comp1 = scry_handler.complete(sink, item, prep1.continuation_effect, prep1.request, ELROND_SCRY_BOTTOM)
        self.assertEqual(len(comp1.intents), 1)
        actor1, det1 = execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(actor1, "p1")
        self.assertEqual(state.players["p1"].zones["library"], ["lib_2", "lib_1"])
        self.assertEqual(det1["resolution_count"], 1)
        self.assertFalse(det1["ring_tempted"])
        self.assertEqual(elrond_ring_state(sink, "p1")["temptation_count"], 0)

        # 2nd resolution: scry top, Ring tempts and prompts for Ring-bearer
        prep2 = scry_handler.prepare(sink, item, bound)
        comp2 = scry_handler.complete(sink, item, prep2.continuation_effect, prep2.request, ELROND_SCRY_TOP)
        self.assertEqual(len(comp2.prepend_effects), 1)
        ring_eff = comp2.prepend_effects[0]
        self.assertEqual(ring_eff["op"], ELROND_RING_BEARER_OP)

        ring_prep = ring_handler.prepare(sink, item, ring_eff)
        self.assertIsNotNone(ring_prep.request)
        self.assertIn(elf.ref, ring_prep.request.choice.legal_refs)
        ring_comp = ring_handler.complete(
            sink, item, ring_prep.continuation_effect, ring_prep.request, elf.ref
        )
        self.assertEqual(len(ring_comp.intents), 1)
        _, det2 = execute_creation_intent(sink, ring_comp.intents[0])
        self.assertEqual(state.players["p1"].zones["library"], ["lib_2", "lib_1"])
        self.assertEqual(det2["resolution_count"], 2)
        self.assertTrue(det2["ring_tempted"])
        self.assertEqual(det2["temptation_count"], 1)
        self.assertEqual(det2["ring_bearer_ref"], elf.ref)
        self.assertEqual(elrond_ring_state(sink, "p1")["ring_bearer_ref"], elf.ref)
        self.assertEqual(state.events[-1].code, ELROND_EVENT)

        # 3rd resolution: scry top, Ring does NOT tempt again
        prep3 = scry_handler.prepare(sink, item, bound)
        comp3 = scry_handler.complete(sink, item, prep3.continuation_effect, prep3.request, ELROND_SCRY_TOP)
        self.assertEqual(len(comp3.intents), 1)
        _, det3 = execute_creation_intent(sink, comp3.intents[0])
        self.assertEqual(det3["resolution_count"], 3)
        self.assertFalse(det3["ring_tempted"])
        self.assertEqual(elrond_ring_state(sink, "p1")["temptation_count"], 1)

    def test_elrond_resets_across_turns_and_new_source_object_p2_sb_267(self) -> None:
        state = _make_state(turn_sequence=1)
        sink = _MockSink(state, self.db)
        execute_creation_intent(
            sink,
            ElrondLordOfRivendellIntent(controller="p1", source_ref="obj:elrond_a", turn_sequence=1),
        )
        self.assertEqual(elrond_resolution_count(sink, "p1", "obj:elrond_a", turn_sequence=1), 1)
        # New object after zone change (CR 400.7) starts at 0
        self.assertEqual(elrond_resolution_count(sink, "p1", "obj:elrond_b", turn_sequence=1), 0)
        # Next turn starts at 0
        state.turn_sequence = 2
        self.assertEqual(elrond_resolution_count(sink, "p1", "obj:elrond_a", turn_sequence=2), 0)

    def test_elrond_empty_library_and_illegal_choices_p2_sb_267(self) -> None:
        state = _make_state(turn_sequence=1)
        elrond = _add_card(
            state,
            object_id="elrond_1",
            oracle_id=ELROND_OID,
            name=ELROND_NAME,
            type_line="Legendary Creature — Elf Noble",
            zone="battlefield",
            owner="p1",
        )
        sink = _MockSink(state, self.db)
        registry = default_semantic_choice_registry()
        scry_handler = registry.handler_for_operation(ELROND_OP)
        ring_handler = registry.handler_for_operation(ELROND_RING_BEARER_OP)
        item = _make_stack_item(
            stack_id="elrond_trig_empty",
            label=ELROND_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id=elrond.object_id,
            effects=[{"op": ELROND_OP, "player": "$controller"}],
        )
        prep = scry_handler.prepare(sink, item, {"op": ELROND_OP, "controller": "p1", "source_ref": elrond.ref})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        with self.assertRaises(SemanticChoiceError):
            scry_handler.complete(
                sink,
                item,
                {"op": ELROND_OP, "controller": "p1", "source_ref": elrond.ref, "turn_sequence": 1},
                None,
                "middle",
            )
        with self.assertRaises(SemanticChoiceError):
            ring_handler.complete(
                sink,
                item,
                {"op": ELROND_RING_BEARER_OP, "controller": "p1", "source_ref": elrond.ref, "turn_sequence": 1},
                None,
                "obj:nonexistent",
            )

    def test_fear_fire_foes_damage_and_unpreventable_flag_p2_sb_267(self) -> None:
        state = _make_state(turn_sequence=3)
        target = _add_card(
            state,
            object_id="giant_1",
            oracle_id=HILL_GIANT_OID,
            name="Hill Giant",
            type_line="Creature — Giant",
            zone="battlefield",
            owner="p2",
        )
        sibling1 = _add_card(
            state,
            object_id="bear_p2_1",
            oracle_id=GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        sibling2 = _add_card(
            state,
            object_id="elf_p2_1",
            oracle_id=LLANOWAR_ELVES_OID,
            name="Llanowar Elves",
            type_line="Creature — Elf Druid",
            zone="battlefield",
            owner="p2",
        )
        own_creature = _add_card(
            state,
            object_id="bear_p1_1",
            oracle_id=GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
        )
        sink = _MockSink(state, self.db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FEAR_FIRE_FOES_OP)

        item = _make_stack_item(
            stack_id="fff_1",
            label=FEAR_FIRE_FOES_NAME,
            kind="spell",
            controller="p1",
            source_object_id="fff_src",
            effects=[{"op": FEAR_FIRE_FOES_OP, "player": "$controller"}],
            context_extra={"x_value": 4},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": FEAR_FIRE_FOES_OP, "controller": "p1", "source_ref": "obj:fff_src"}
        )
        self.assertEqual(bound["x_value"], 4)

        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn(target.ref, prep.request.choice.legal_refs)

        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, target.ref)
        self.assertEqual(len(comp.intents), 1)
        actor, det = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(det["fizzled"])
        self.assertTrue(det["damage_cant_be_prevented"])
        self.assertTrue(is_damage_prevention_blocked(sink, turn_sequence=3))
        self.assertFalse(is_damage_prevention_blocked(sink, turn_sequence=4))
        self.assertEqual(target.marked_damage, 4)
        self.assertEqual(sibling1.marked_damage, 1)
        self.assertEqual(sibling2.marked_damage, 1)
        self.assertEqual(own_creature.marked_damage, 0)
        self.assertEqual(det["total_damage_dealt"], 6)
        self.assertEqual(state.events[-1].code, FEAR_FIRE_FOES_EVENT)

    def test_fear_fire_foes_x_zero_and_fizzle_and_illegal_target_p2_sb_267(self) -> None:
        state = _make_state(turn_sequence=2)
        target = _add_card(
            state,
            object_id="bear_p2_a",
            oracle_id=GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        sibling = _add_card(
            state,
            object_id="bear_p2_b",
            oracle_id=GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        sink = _MockSink(state, self.db)

        # X = 0 still blocks damage prevention and deals 1 to each other creature with same controller
        _, det_zero = execute_creation_intent(
            sink,
            FearFireFoesIntent(
                controller="p1",
                source_ref="obj:fff_zero",
                target_creature_ref=target.ref,
                x_value=0,
                turn_sequence=2,
            ),
        )
        self.assertTrue(det_zero["damage_cant_be_prevented"])
        self.assertEqual(target.marked_damage, 0)
        self.assertEqual(sibling.marked_damage, 1)

        # Target moved to graveyard -> fizzles
        target.zone = "graveyard"
        _, det_fizz = execute_creation_intent(
            sink,
            FearFireFoesIntent(
                controller="p1",
                source_ref="obj:fff_fizz",
                target_creature_ref=target.ref,
                x_value=5,
                turn_sequence=2,
            ),
        )
        self.assertTrue(det_fizz["fizzled"])
        self.assertEqual(sibling.marked_damage, 1)

        # Illegal target rejected by choice handler
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FEAR_FIRE_FOES_OP)
        item = _make_stack_item(
            stack_id="fff_ill",
            label=FEAR_FIRE_FOES_NAME,
            kind="spell",
            controller="p1",
            source_object_id="fff_src",
            effects=[{"op": FEAR_FIRE_FOES_OP, "player": "$controller"}],
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                {"op": FEAR_FIRE_FOES_OP, "controller": "p1", "source_ref": "obj:fff_src", "x_value": 2, "turn_sequence": 2},
                None,
                "obj:missing",
            )


if __name__ == "__main__":
    unittest.main()
