"""Tests for P2 Stage B batch ``p2-sb-310`` (bundle ``p2-b7-10``):
- Emergent Sequence
- Exponential Growth
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import _load_spec_file
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_emergent_exponential_runtime import (
    EMERGENT_SEQUENCE_ANIM_KEY,
    EMERGENT_SEQUENCE_CAPABILITY,
    EMERGENT_SEQUENCE_EVENT,
    EMERGENT_SEQUENCE_OP,
    EMERGENT_SEQUENCE_STATS_KEY,
    EXPONENTIAL_GROWTH_BONUS_KEY,
    EXPONENTIAL_GROWTH_CAPABILITY,
    EXPONENTIAL_GROWTH_EVENT,
    EXPONENTIAL_GROWTH_OP,
    EXPONENTIAL_GROWTH_STATS_KEY,
    EmergentSequenceResolveIntent,
    ExponentialGrowthResolveIntent,
    _creature_current_power,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

EMERGENT_SEQUENCE_OID = "dc859ce2-a267-481f-80d5-2cc38935baa0"
EXPONENTIAL_GROWTH_OID = "18616f70-e30c-4ff7-b62a-55939a96ca1b"
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
MOUNTAIN_OID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
COMMAND_TOWER_OID = "0895c9b7-ae7d-4bb3-af17-3b75deb50a25"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_10.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(
    *,
    turn_sequence: int = 3,
    seats: tuple[str, ...] = ("p1", "p2"),
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        p.zones.setdefault("library", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("exile", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-310",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=seats[0],
        last_normal_turn_player=seats[0],
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str = "p1",
    controller: str | None = None,
    entered_battlefield_turn_sequence: int = 0,
    annotations: dict | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
        entered_battlefield_turn_sequence=entered_battlefield_turn_sequence,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[str(object_id)] = card
    state.players[owner if zone in ("library", "hand", "graveyard") else ctrl].zones.setdefault(zone, []).append(str(object_id))
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    x_value: int | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id=str(stack_id), label=label, controller=controller,
        source_object_id=str(source_object_id), x_value=x_value,
        op=op, effect_fields={"p2_b7_10_version": 1, "player": "$controller"},
    )


class TestP2Sb310(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_wiring_p2_sb_310(self) -> None:
        handlers = _load_spec_file(
            WIRE_SPEC_PATH,
            seen_handler_ids={},
            seen_card_names={},
            seen_face_names={},
            existing_face_owners={},
        )
        self.assertEqual(len(handlers), 2)
        names = {name for h in handlers for name in h.face_names}
        self.assertEqual(names, {"Emergent Sequence", "Exponential Growth"})

        oid_by_name = {
            "Emergent Sequence": EMERGENT_SEQUENCE_OID,
            "Exponential Growth": EXPONENTIAL_GROWTH_OID,
        }
        raw = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            card_entry = self.card_db.by_oracle_id(oid_by_name[handler["card_name"]])
            self.assertIsNotNone(card_entry)
            node = handler["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], card_entry.oracle_text)

        em_handler = self.registry.handler_for_operation(EMERGENT_SEQUENCE_OP)
        ex_handler = self.registry.handler_for_operation(EXPONENTIAL_GROWTH_OP)
        self.assertIsNotNone(em_handler)
        self.assertIsNotNone(ex_handler)
        self.assertEqual(em_handler.capability, EMERGENT_SEQUENCE_CAPABILITY)
        self.assertEqual(ex_handler.capability, EXPONENTIAL_GROWTH_CAPABILITY)

    def test_emergent_sequence_searches_animates_and_counts_lands_p2_sb_310(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _FakeSink(state, self.card_db)

        # Prior land that entered this turn under p1's control.
        _add_card(
            state,
            object_id="101",
            ref="obj_forest_bf",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p1",
            entered_battlefield_turn_sequence=4,
        )
        # Prior land that entered on an earlier turn (must NOT be counted).
        _add_card(
            state,
            object_id="102",
            ref="obj_mountain_old",
            oracle_id=MOUNTAIN_OID,
            printed_name="Mountain",
            zone="battlefield",
            owner="p1",
            entered_battlefield_turn_sequence=2,
        )
        # Opponent land that entered this turn (must NOT be counted).
        _add_card(
            state,
            object_id="103",
            ref="obj_p2_forest",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            controller="p2",
            entered_battlefield_turn_sequence=4,
        )
        # Library: 1 basic Island, 1 nonbasic Command Tower, 1 Sol Ring.
        island = _add_card(
            state,
            object_id="201",
            ref="obj_island_lib",
            oracle_id=ISLAND_OID,
            printed_name="Island",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="202",
            ref="obj_command_tower_lib",
            oracle_id=COMMAND_TOWER_OID,
            printed_name="Command Tower",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="203",
            ref="obj_sol_ring_lib",
            oracle_id=SOL_RING_OID,
            printed_name="Sol Ring",
            zone="library",
            owner="p1",
        )

        item = _make_stack_item(
            stack_id="300",
            ref="stack_em",
            label="Emergent Sequence",
            controller="p1",
            source_object_id="300",
            op=EMERGENT_SEQUENCE_OP,
        )
        raw_effect = {"op": EMERGENT_SEQUENCE_OP, "p2_b7_10_version": 1, "player": "$controller"}
        _bound_item, bound_effect = _bind_original_occurrence_result(sink, item, raw_effect)
        handler = self.registry.handler_for_operation(EMERGENT_SEQUENCE_OP)
        prep = handler.prepare(sink, item, bound_effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_island_lib",))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound_effect, prep.request, "obj_command_tower_lib")

        completion = handler.complete(sink, item, bound_effect, prep.request, "obj_island_lib")
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], EmergentSequenceResolveIntent)

        actor, record = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(island.zone, "battlefield")
        self.assertTrue(island.tapped)
        self.assertEqual(island.entered_battlefield_turn_sequence, 4)
        self.assertEqual(island.annotations["colors"], ["G", "U"])
        self.assertEqual(island.annotations["p2_b7_10_base_power"], 0)
        self.assertEqual(island.annotations["p2_b7_10_base_toughness"], 0)
        self.assertIn("Land", island.annotations["type_line"])
        self.assertIn("Creature", island.annotations["type_line"])
        self.assertIn("Fractal", island.annotations["type_line"])
        self.assertTrue(island.annotations[EMERGENT_SEQUENCE_ANIM_KEY]["still_a_land"])
        self.assertEqual(island.counters["+1/+1"], 2)
        self.assertEqual(record["counters_added"], 2)
        self.assertEqual(len(state.players["p1"].stats[EMERGENT_SEQUENCE_STATS_KEY]), 1)
        self.assertTrue(any(code == EMERGENT_SEQUENCE_EVENT for _, code, _, _ in sink.logs))

    def test_emergent_sequence_fail_to_find_and_empty_library_p2_sb_310(self) -> None:
        # Case 1: basic land exists, player chooses to fail to find.
        state1 = _make_state(turn_sequence=2)
        sink1 = _FakeSink(state1, self.card_db)
        forest = _add_card(
            state1,
            object_id="401",
            ref="obj_forest_lib",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="library",
            owner="p1",
        )
        item1 = _make_stack_item(
            stack_id="402",
            ref="stack_em1",
            label="Emergent Sequence",
            controller="p1",
            source_object_id="402",
            op=EMERGENT_SEQUENCE_OP,
        )
        raw_effect = {"op": EMERGENT_SEQUENCE_OP, "p2_b7_10_version": 1, "player": "$controller"}
        _, bound1 = _bind_original_occurrence_result(sink1, item1, raw_effect)
        handler = self.registry.handler_for_operation(EMERGENT_SEQUENCE_OP)
        prep1 = handler.prepare(sink1, item1, bound1)
        comp1 = handler.complete(sink1, item1, bound1, prep1.request, None)
        _, rec1 = execute_creation_intent(sink1, comp1.intents[0])
        self.assertEqual(forest.zone, "library")
        self.assertIsNone(rec1["selected_ref"])
        self.assertEqual(rec1["counters_added"], 0)

        # Case 2: no basic land in library -> auto-continue with shuffle intent.
        state2 = _make_state(turn_sequence=2)
        sink2 = _FakeSink(state2, self.card_db)
        _add_card(
            state2,
            object_id="403",
            ref="obj_nonbasic_lib",
            oracle_id=COMMAND_TOWER_OID,
            printed_name="Command Tower",
            zone="library",
            owner="p1",
        )
        item2 = _make_stack_item(
            stack_id="404",
            ref="stack_em2",
            label="Emergent Sequence",
            controller="p1",
            source_object_id="404",
            op=EMERGENT_SEQUENCE_OP,
        )
        _, bound2 = _bind_original_occurrence_result(sink2, item2, raw_effect)
        prep2 = handler.prepare(sink2, item2, bound2)
        self.assertIsNone(prep2.request)
        self.assertIsNotNone(prep2.auto_continue)
        self.assertEqual(len(prep2.preparation_intents), 1)
        _, rec2 = execute_creation_intent(sink2, prep2.preparation_intents[0])
        self.assertIsNone(rec2["selected_ref"])
        self.assertEqual(len(state2.players["p1"].stats[EMERGENT_SEQUENCE_STATS_KEY]), 1)

    def test_exponential_growth_doubles_power_x_times_p2_sb_310(self) -> None:
        state = _make_state(turn_sequence=5)
        sink = _FakeSink(state, self.card_db)
        bear = _add_card(
            state,
            object_id="501",
            ref="obj_bear",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            counters={"+1/+1": 1},  # effective power 3
        )
        item = _make_stack_item(
            stack_id="502",
            ref="stack_ex",
            label="Exponential Growth",
            controller="p1",
            source_object_id="502",
            op=EXPONENTIAL_GROWTH_OP,
            x_value=2,
        )
        raw_effect = {"op": EXPONENTIAL_GROWTH_OP, "p2_b7_10_version": 1, "player": "$controller"}
        _, bound = _bind_original_occurrence_result(sink, item, raw_effect)
        handler = self.registry.handler_for_operation(EXPONENTIAL_GROWTH_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_bear",))

        comp = handler.complete(sink, item, bound, prep.request, "obj_bear")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], ExponentialGrowthResolveIntent)
        actor, rec = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        # Power 3 doubled twice: 3 -> 6 -> 12 (+9/+0)
        self.assertEqual(rec["starting_power"], 3)
        self.assertEqual(rec["power_bonus_added"], 9)
        self.assertEqual(rec["final_power"], 12)
        self.assertEqual(bear.annotations[EXPONENTIAL_GROWTH_BONUS_KEY], 9)
        self.assertEqual(_creature_current_power(sink, bear), 12)
        self.assertEqual(len(state.players["p1"].stats[EXPONENTIAL_GROWTH_STATS_KEY]), 1)
        self.assertTrue(any(code == EXPONENTIAL_GROWTH_EVENT for _, code, _, _ in sink.logs))

    def test_exponential_growth_x_zero_negative_power_and_no_targets_p2_sb_310(self) -> None:
        state = _make_state(turn_sequence=5)
        sink = _FakeSink(state, self.card_db)
        handler = self.registry.handler_for_operation(EXPONENTIAL_GROWTH_OP)

        # No creatures on battlefield -> auto_continue.
        item_empty = _make_stack_item(
            stack_id="600",
            ref="stack_ex_empty",
            label="Exponential Growth",
            controller="p1",
            source_object_id="600",
            op=EXPONENTIAL_GROWTH_OP,
            x_value=2,
        )
        raw_effect = {"op": EXPONENTIAL_GROWTH_OP, "p2_b7_10_version": 1, "player": "$controller"}
        _, bound_empty = _bind_original_occurrence_result(sink, item_empty, raw_effect)
        prep_empty = handler.prepare(sink, item_empty, bound_empty)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        # X = 0 -> power unchanged (+0/+0).
        bear = _add_card(
            state,
            object_id="601",
            ref="obj_bear_zero",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        _, rec_zero = execute_creation_intent(
            sink,
            ExponentialGrowthResolveIntent(
                controller="p1",
                source_ref="stack_ex_zero",
                target_ref="obj_bear_zero",
                x_value=0,
            ),
        )
        self.assertEqual(rec_zero["power_bonus_added"], 0)
        self.assertEqual(rec_zero["final_power"], 2)
        self.assertEqual(_creature_current_power(sink, bear), 2)

        # Negative power (-2) doubled twice -> -8 (bonus -6).
        neg_bear = _add_card(
            state,
            object_id="602",
            ref="obj_bear_neg",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            counters={"-1/-1": 4},  # 2 - 4 = -2
        )
        _, rec_neg = execute_creation_intent(
            sink,
            ExponentialGrowthResolveIntent(
                controller="p1",
                source_ref="stack_ex_neg",
                target_ref="obj_bear_neg",
                x_value=2,
            ),
        )
        self.assertEqual(rec_neg["starting_power"], -2)
        self.assertEqual(rec_neg["power_bonus_added"], -6)
        self.assertEqual(rec_neg["final_power"], -8)
        self.assertEqual(_creature_current_power(sink, neg_bear), -8)


if __name__ == "__main__":
    unittest.main()
