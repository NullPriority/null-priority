"""Stage B tests for P2 Batch 6 ``p2-sb-285`` (``p2-b6-45``).

Cards covered:
1. Feast on the Fallen (``8ce9afd9-0c96-42a2-a534-d92ae04f0151``)
2. Rampaging Growth (``acd81d2c-e438-44db-86eb-32fc9cb3fd8f``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_09_runtime import (
    FEAST_ON_THE_FALLEN_CAPABILITY,
    FEAST_ON_THE_FALLEN_EVENT,
    FEAST_ON_THE_FALLEN_NAME,
    FEAST_ON_THE_FALLEN_OP,
    FEAST_ON_THE_FALLEN_ORACLE_ID,
    FeastOnTheFallenIntent,
    RAMPAGING_GROWTH_CAPABILITY,
    RAMPAGING_GROWTH_EVENT,
    RAMPAGING_GROWTH_NAME,
    RAMPAGING_GROWTH_OP,
    RAMPAGING_GROWTH_ORACLE_ID,
    RAMPAGING_OPTION_DECLINE,
    RampagingGrowthIntent,
    cleanup_rampaging_growth_riders,
    get_rampaging_growth_animation,
    legal_basic_lands_in_library,
    opponent_lost_life_last_turn,
    record_life_loss,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
SWAMP_OID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"
COMMAND_TOWER_OID = "0895c9b7-ae7d-4bb3-af17-3b75deb50a25"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._next_event_id = len(state.events) + 1
        self.shuffle_calls: list[str] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=self._next_event_id,
            revision=self._next_event_id,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self._next_event_id += 1
        self.state.events.append(ev)


def _make_state(turn_sequence: int = 3, active_player: str = "p1", seed: int = 285) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_285",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = active_player
    state.phase = "beginning"
    state.step = "upkeep"
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[owner if zone == "library" else controller].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effect: dict,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id=stack_id, label=label, kind=kind, controller=controller,
        source_object_id=source_object_id, effect=effect,
    )


class TestP2Sb285(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.repo_root = Path(__file__).resolve().parent.parent

    def test_wire_spec_and_registry_p2_sb_285(self) -> None:
        spec_path = self.repo_root / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_45.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        for name, oid in (
            (FEAST_ON_THE_FALLEN_NAME, FEAST_ON_THE_FALLEN_ORACLE_ID),
            (RAMPAGING_GROWTH_NAME, RAMPAGING_GROWTH_ORACLE_ID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.name, name)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)

        registry = default_semantic_choice_registry()
        feast_h = registry.handler_for_operation(FEAST_ON_THE_FALLEN_OP)
        ramp_h = registry.handler_for_operation(RAMPAGING_GROWTH_OP)
        self.assertEqual(feast_h.capability, FEAST_ON_THE_FALLEN_CAPABILITY)
        self.assertEqual(ramp_h.capability, RAMPAGING_GROWTH_CAPABILITY)
        self.assertIn(FEAST_ON_THE_FALLEN_OP, registry.operations)
        self.assertIn(RAMPAGING_GROWTH_OP, registry.operations)

    def test_feast_intervening_if_false_cases_p2_sb_285(self) -> None:
        state = _make_state(turn_sequence=4, active_player="p1")
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="10",
            ref="obj:feast",
            oracle_id=FEAST_ON_THE_FALLEN_ORACLE_ID,
            printed_name=FEAST_ON_THE_FALLEN_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        _add_card(
            state,
            object_id="11",
            ref="obj:bear",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            controller="p1",
        )

        # Controller lost life last turn, opponent did not -> false
        record_life_loss(state, "p1", 3, turn_sequence=3)
        # Opponent lost life THIS turn, not last turn -> false
        record_life_loss(state, "p2", 2, turn_sequence=4)

        self.assertFalse(opponent_lost_life_last_turn(sink, "p1"))

        raw = {"op": FEAST_ON_THE_FALLEN_OP, "player": "$controller"}
        item = _make_stack_item(
            ref="stk:1",
            stack_id="1",
            label=FEAST_ON_THE_FALLEN_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="10",
            effect=raw,
        )
        _, bound = _bind_original_occurrence_result(sink, item, raw)
        handler = default_semantic_choice_registry().handler_for_operation(FEAST_ON_THE_FALLEN_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "no_opponent_lost_life_last_turn")

    def test_feast_triggers_on_opponent_upkeep_and_places_counter_p2_sb_285(self) -> None:
        state = _make_state(turn_sequence=5, active_player="p2")
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="20",
            ref="obj:feast",
            oracle_id=FEAST_ON_THE_FALLEN_ORACLE_ID,
            printed_name=FEAST_ON_THE_FALLEN_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        bear = _add_card(
            state,
            object_id="21",
            ref="obj:bear",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            controller="p1",
            counters={"+1/+1": 1},
        )
        opp_elf = _add_card(
            state,
            object_id="22",
            ref="obj:opp_elf",
            oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves",
            zone="battlefield",
            owner="p2",
            controller="p2",
        )

        # Record life loss via state.events fallback during turn 4
        state.events.append(
            Event(
                event_id=1,
                revision=1,
                turn_sequence=4,
                active_player="p1",
                phase="combat",
                step="damage",
                actor="p2",
                code="life.lost",
                summary="p2 lost 2 life",
                details={"player": "p2", "amount": 2},
            )
        )
        self.assertTrue(opponent_lost_life_last_turn(sink, "p1"))

        raw = {"op": FEAST_ON_THE_FALLEN_OP, "player": "$controller"}
        item = _make_stack_item(
            ref="stk:2",
            stack_id="2",
            label=FEAST_ON_THE_FALLEN_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="20",
            effect=raw,
        )
        _, bound = _bind_original_occurrence_result(sink, item, raw)
        handler = default_semantic_choice_registry().handler_for_operation(FEAST_ON_THE_FALLEN_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:bear",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, prep.request, {"target_ref": opp_elf.ref})

        completion = handler.complete(sink, item, bound, prep.request, {"target_ref": bear.ref})
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], FeastOnTheFallenIntent)

        _, result = execute_creation_intent(sink, completion.intents[0])
        self.assertFalse(result["fizzled"])
        self.assertEqual(result["counters_added"], 1)
        self.assertEqual(bear.counters["+1/+1"], 2)
        self.assertEqual(state.events[-1].code, FEAST_ON_THE_FALLEN_EVENT)

    def test_feast_fizzles_on_illegal_target_at_resolution_p2_sb_285(self) -> None:
        state = _make_state(turn_sequence=5, active_player="p1")
        sink = _FakeSink(state, self.card_db)
        record_life_loss(state, "p2", 4, turn_sequence=4)
        bear = _add_card(
            state,
            object_id="30",
            ref="obj:bear_gone",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            controller="p1",
        )
        intent = FeastOnTheFallenIntent(
            controller="p1",
            source_ref="obj:feast",
            target_ref=bear.ref,
            turn_sequence=5,
            last_turn_sequence=4,
        )
        _, result = execute_creation_intent(sink, intent)
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["reason"], "illegal_target")
        self.assertEqual(result["counters_added"], 0)

    def test_rampaging_growth_searches_basic_shuffles_and_animates_p2_sb_285(self) -> None:
        state = _make_state(turn_sequence=6, active_player="p1", seed=4242)
        sink = _FakeSink(state, self.card_db)
        forest = _add_card(
            state,
            object_id="40",
            ref="obj:forest",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="library",
            owner="p1",
            controller="p1",
        )
        swamp = _add_card(
            state,
            object_id="41",
            ref="obj:swamp",
            oracle_id=SWAMP_OID,
            printed_name="Swamp",
            zone="library",
            owner="p1",
            controller="p1",
        )
        tower = _add_card(
            state,
            object_id="42",
            ref="obj:tower",
            oracle_id=COMMAND_TOWER_OID,
            printed_name="Command Tower",
            zone="library",
            owner="p1",
            controller="p1",
        )
        _add_card(
            state,
            object_id="43",
            ref="obj:bear_lib",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="library",
            owner="p1",
            controller="p1",
        )

        self.assertEqual(legal_basic_lands_in_library(sink, "p1"), (forest.ref, swamp.ref))

        raw = {"op": RAMPAGING_GROWTH_OP, "player": "$controller"}
        item = _make_stack_item(
            ref="stk:3",
            stack_id="3",
            label=RAMPAGING_GROWTH_NAME,
            kind="spell",
            controller="p1",
            source_object_id="49",
            effect=raw,
        )
        _, bound = _bind_original_occurrence_result(sink, item, raw)
        handler = default_semantic_choice_registry().handler_for_operation(RAMPAGING_GROWTH_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            prep.request.choice.legal_values,
            (RAMPAGING_OPTION_DECLINE, forest.ref, swamp.ref),
        )
        # Hidden-info check: public_context must not leak library card refs
        pub = dict(prep.request.public_context)
        self.assertNotIn(forest.ref, str(pub))
        self.assertNotIn(swamp.ref, str(pub))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, prep.request, {"land_ref": tower.ref})

        completion = handler.complete(sink, item, bound, prep.request, {"land_ref": forest.ref})
        self.assertIsInstance(completion.intents[0], RampagingGrowthIntent)
        _, result = execute_creation_intent(sink, completion.intents[0])

        self.assertTrue(result["shuffled"])
        self.assertTrue(result["animated"])
        self.assertFalse(result["declined"])
        self.assertEqual(forest.zone, "battlefield")
        self.assertEqual(forest.controller, "p1")
        self.assertFalse(forest.tapped)
        self.assertNotIn("40", state.players["p1"].zones["library"])
        self.assertIn("40", state.players["p1"].zones["battlefield"])
        self.assertEqual(state.events[-1].code, RAMPAGING_GROWTH_EVENT)

        rider = get_rampaging_growth_animation(sink, forest)
        self.assertIsNotNone(rider)
        self.assertEqual(rider["base_power"], 4)
        self.assertEqual(rider["base_toughness"], 3)
        self.assertEqual(rider["added_types"], ["creature"])
        self.assertEqual(rider["added_subtypes"], ["insect"])
        self.assertEqual(rider["granted_keywords"], ["reach", "haste"])
        self.assertTrue(rider["still_a_land"])

        # Expired on next turn
        self.assertIsNone(get_rampaging_growth_animation(sink, forest, turn_sequence=7))
        removed = cleanup_rampaging_growth_riders(state, expired_turn_sequence=6)
        self.assertGreaterEqual(removed, 1)

    def test_rampaging_growth_fail_to_find_still_shuffles_p2_sb_285(self) -> None:
        state = _make_state(turn_sequence=2, active_player="p1", seed=99)
        sink = _FakeSink(state, self.card_db)
        for i in range(6):
            _add_card(
                state,
                object_id=str(100 + i),
                ref=f"obj:lib_{i}",
                oracle_id=FOREST_OID if i == 0 else GRIZZLY_BEARS_OID,
                printed_name="Forest" if i == 0 else "Grizzly Bears",
                zone="library",
                owner="p1",
                controller="p1",
            )
        before_order = list(state.players["p1"].zones["library"])

        raw = {"op": RAMPAGING_GROWTH_OP, "player": "$controller"}
        item = _make_stack_item(
            ref="stk:4",
            stack_id="4",
            label=RAMPAGING_GROWTH_NAME,
            kind="spell",
            controller="p1",
            source_object_id="199",
            effect=raw,
        )
        _, bound = _bind_original_occurrence_result(sink, item, raw)
        handler = default_semantic_choice_registry().handler_for_operation(RAMPAGING_GROWTH_OP)
        prep = handler.prepare(sink, item, bound)
        completion = handler.complete(
            sink, item, bound, prep.request, {"land_ref": RAMPAGING_OPTION_DECLINE}
        )
        _, result = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(result["declined"])
        self.assertFalse(result["animated"])
        self.assertTrue(result["shuffled"])
        after_order = list(state.players["p1"].zones["library"])
        self.assertEqual(sorted(after_order), sorted(before_order))
        self.assertNotEqual(after_order, before_order)


if __name__ == "__main__":
    unittest.main()
