"""Unit tests for P2 Stage B batch ``p2-sb-222`` (``p2-b5-42``).

Cards covered:
1. Turtle Tracks (``4921dac2-4adf-4ac4-b1f4-d53385afd802``)
2. Heartless Act (``3641d572-8335-4804-88ad-edf4dc67a8e4``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_08_runtime import (
    HEARTLESS_ACT_DESTROY_OP,
    HEARTLESS_ACT_MODE_DESTROY,
    HEARTLESS_ACT_MODE_REMOVE,
    HEARTLESS_ACT_NAME,
    HEARTLESS_ACT_OP,
    HEARTLESS_ACT_ORACLE_ID,
    HEARTLESS_ACT_REMOVE_OP,
    P2_B5_42_INTENT_TYPES,
    P2_B5_42_OPS,
    TURTLE_TRACKS_NAME,
    TURTLE_TRACKS_OP,
    TURTLE_TRACKS_ORACLE_ID,
    TURTLE_TRACKS_SEARCH_OP,
    HeartlessActDestroyIntent,
    HeartlessActRemoveCountersIntent,
    TurtleTracksSearchIntent,
    bind_p2_b5_42_effect,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_42.json"

FOREST_ORACLE_ID = "b34bb2dc-c1af-4d79-b0b1-a467102783c8"
SWAMP_ORACLE_ID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"
GRIZZLY_BEARS_ORACLE_ID = "42e819a2-f87f-4a7a-a8e5-30306332459a"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(*seats: str, active: str | None = None, turn_sequence: int = 1) -> GameState:
    seat_list = list(seats) if seats else ["p1", "p2", "p3"]
    active_seat = active or seat_list[0]
    players = {}
    for seat in seat_list:
        p = PlayerState(seat=seat, name=seat, in_game=True, life=40)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = p
    return GameState(
        game_id="test-p2-sb-222",
        config=GameConfig(seed=42),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seat_list},
        commander_oracle_ids={seat: [] for seat in seat_list},
        turn_order=list(seat_list),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=active_seat,
        priority_player=active_seat,
        phase="main",
        step="precombat_main",
        turn_sequence=turn_sequence,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    if type_line:
        ann["type_line"] = type_line
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
        counters=dict(counters or {}),
    )
    state.cards[object_id] = card
    zone_owner = owner if zone in ("library", "hand", "graveyard") else ctrl
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb222(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_222(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(TURTLE_TRACKS_NAME, handlers)
        self.assertIn(HEARTLESS_ACT_NAME, handlers)
        for h in handlers.values():
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        registry = default_semantic_choice_registry()
        for op in P2_B5_42_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_42_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_db_oracle_ids_p2_sb_222(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        tt = db.lookup(TURTLE_TRACKS_NAME)
        ha = db.lookup(HEARTLESS_ACT_NAME)
        self.assertEqual(tt.oracle_id, TURTLE_TRACKS_ORACLE_ID)
        self.assertEqual(ha.oracle_id, HEARTLESS_ACT_ORACLE_ID)

    def test_turtle_tracks_apnap_search_and_decline_p2_sb_222(self) -> None:
        state = _make_state("p1", "p2", "p3", active="p2")
        sink = _FakeSink(state)
        tt = _add_card(
            state,
            object_id="obj_tt",
            ref="ref_tt",
            oracle_id=TURTLE_TRACKS_ORACLE_ID,
            printed_name=TURTLE_TRACKS_NAME,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
        )
        f1 = _add_card(
            state,
            object_id="obj_f1",
            ref="ref_f1",
            oracle_id=FOREST_ORACLE_ID,
            printed_name="Forest",
            zone="library",
            owner="p2",
            type_line="Basic Land — Forest",
        )
        _add_card(
            state,
            object_id="obj_nb",
            ref="ref_nb",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Nonbasic Land",
            zone="library",
            owner="p2",
            type_line="Land",
        )
        _add_card(
            state,
            object_id="obj_f2",
            ref="ref_f2",
            oracle_id=SWAMP_ORACLE_ID,
            printed_name="Swamp",
            zone="library",
            owner="p3",
            type_line="Basic Land — Swamp",
        )
        item = StackItem(
            ref="stack_tt",
            stack_id="1",
            label=TURTLE_TRACKS_NAME,
            kind="spell",
            controller="p1",
            source_object_id=tt.object_id,
            context={"effects": [{"op": TURTLE_TRACKS_OP, "p2_b5_42_version": 1}]},
        )
        bound = bind_p2_b5_42_effect(sink, item, item.context["effects"][0])
        assert bound is not None

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TURTLE_TRACKS_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        # Active player p2 comes first in APNAP order
        self.assertEqual(prep.request.public_context["legal_players"], ("p2", "p3", "p1"))

        comp = handler.complete(bound, {"target_players": ["p3", "p2"]}, sink)
        self.assertEqual(len(comp.prepend_effects), 2)
        self.assertEqual(comp.prepend_effects[0]["player"], "p2")
        self.assertEqual(comp.prepend_effects[1]["player"], "p3")

        search_handler = registry.handler_for_operation(TURTLE_TRACKS_SEARCH_OP)
        # p2 searches and finds Forest (nonbasic is NOT offered)
        p2_prep = search_handler.prepare(comp.prepend_effects[0], sink)
        self.assertEqual(p2_prep.request.choice.legal_refs, ("ref_f1",))
        p2_comp = search_handler.complete(comp.prepend_effects[0], {"card_ref": "ref_f1"}, sink)
        for intent in p2_comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(f1.zone, "battlefield")
        self.assertEqual(f1.controller, "p2")

        # p3 declines to search (no shuffle)
        p3_comp = search_handler.complete(comp.prepend_effects[1], {"decline": True}, sink)
        self.assertIsInstance(p3_comp.intents[0], TurtleTracksSearchIntent)
        self.assertTrue(p3_comp.intents[0].decline)
        self.assertFalse(p3_comp.intents[0].shuffle)
        execute_creation_intent(sink, p3_comp.intents[0])
        self.assertEqual(state.cards["obj_f2"].zone, "library")

    def test_heartless_act_destroy_mode_and_legality_p2_sb_222(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        ha = _add_card(
            state,
            object_id="obj_ha",
            ref="ref_ha",
            oracle_id=HEARTLESS_ACT_ORACLE_ID,
            printed_name=HEARTLESS_ACT_NAME,
            zone="stack",
            owner="p1",
            type_line="Instant",
        )
        clean = _add_card(
            state,
            object_id="obj_clean",
            ref="ref_clean",
            oracle_id=GRIZZLY_BEARS_ORACLE_ID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        with_counter = _add_card(
            state,
            object_id="obj_cnt",
            ref="ref_cnt",
            oracle_id=GRIZZLY_BEARS_ORACLE_ID,
            printed_name="Countered Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            counters={"+1/+1": 2},
        )
        item = StackItem(
            ref="stack_ha",
            stack_id="2",
            label=HEARTLESS_ACT_NAME,
            kind="spell",
            controller="p1",
            source_object_id=ha.object_id,
            context={"effects": [{"op": HEARTLESS_ACT_OP, "p2_b5_42_version": 1}]},
        )
        bound = bind_p2_b5_42_effect(sink, item, item.context["effects"][0])
        assert bound is not None

        registry = default_semantic_choice_registry()
        modal_handler = registry.handler_for_operation(HEARTLESS_ACT_OP)
        comp = modal_handler.complete(bound, {"mode": HEARTLESS_ACT_MODE_DESTROY}, sink)
        self.assertEqual(comp.prepend_effects[0]["op"], HEARTLESS_ACT_DESTROY_OP)

        destroy_handler = registry.handler_for_operation(HEARTLESS_ACT_DESTROY_OP)
        d_prep = destroy_handler.prepare(comp.prepend_effects[0], sink)
        self.assertEqual(d_prep.request.choice.legal_refs, ("ref_clean",))

        with self.assertRaises(SemanticChoiceError):
            destroy_handler.complete(comp.prepend_effects[0], {"target_ref": "ref_cnt"}, sink)

        d_comp = destroy_handler.complete(comp.prepend_effects[0], {"target_ref": "ref_clean"}, sink)
        self.assertIsInstance(d_comp.intents[0], HeartlessActDestroyIntent)
        execute_creation_intent(sink, d_comp.intents[0])
        self.assertEqual(clean.zone, "graveyard")
        self.assertEqual(with_counter.zone, "battlefield")

    def test_heartless_act_destroy_fizzles_if_counter_added_p2_sb_222(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="obj_t",
            ref="ref_t",
            oracle_id=GRIZZLY_BEARS_ORACLE_ID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        # Gains a counter before resolution (CR 608.2b)
        target.counters["+1/+1"] = 1
        intent = HeartlessActDestroyIntent(
            actor="p1",
            source_ref="ref_ha",
            target_ref="ref_t",
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["destroyed"])
        self.assertEqual(details["reason"], "target_has_counters")
        self.assertEqual(target.zone, "battlefield")

    def test_heartless_act_remove_counters_mode_p2_sb_222(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        creature = _add_card(
            state,
            object_id="obj_c",
            ref="ref_c",
            oracle_id=GRIZZLY_BEARS_ORACLE_ID,
            printed_name="Counters Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            counters={"+1/+1": 2, "shield": 2},
        )
        registry = default_semantic_choice_registry()
        modal_handler = registry.handler_for_operation(HEARTLESS_ACT_OP)
        eff = {"op": HEARTLESS_ACT_OP, "p2_b5_42_version": 1, "_actor": "p1", "_source_ref": "ref_ha"}
        comp = modal_handler.complete(eff, {"mode": HEARTLESS_ACT_MODE_REMOVE}, sink)
        self.assertEqual(comp.prepend_effects[0]["op"], HEARTLESS_ACT_REMOVE_OP)

        remove_handler = registry.handler_for_operation(HEARTLESS_ACT_REMOVE_OP)
        # Reject removing more than 3 counters
        with self.assertRaises(SemanticChoiceError):
            remove_handler.complete(
                comp.prepend_effects[0],
                {"target_ref": "ref_c", "counters": {"+1/+1": 2, "shield": 2}},
                sink,
            )

        r_comp = remove_handler.complete(
            comp.prepend_effects[0],
            {"target_ref": "ref_c", "counters": {"+1/+1": 2, "shield": 1}},
            sink,
        )
        self.assertIsInstance(r_comp.intents[0], HeartlessActRemoveCountersIntent)
        _, details = execute_creation_intent(sink, r_comp.intents[0])
        self.assertEqual(details["total_removed"], 3)
        self.assertEqual(creature.counters, {"shield": 1})


if __name__ == "__main__":
    unittest.main()
