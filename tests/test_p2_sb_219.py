"""Unit tests for P2 Stage B batch ``p2-sb-219`` (``p2-b5-39``).

Cards covered:
1. Donnie & April, Adorkable Duo (``7b33368f-0668-4233-8bbf-725c66c771cb``)
2. Leo's Guidance (``f386bca6-a08e-462b-b1d9-c3b03929c68d``)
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
from quorune.semantic_runtime.p2_static_control_12_runtime import (
    DONNIE_APRIL_MODE_DRAW,
    DONNIE_APRIL_MODE_RETURN,
    DONNIE_APRIL_NAME,
    DONNIE_APRIL_OP,
    DONNIE_APRIL_ORACLE_ID,
    DONNIE_APRIL_RETURN_OP,
    LEOS_GUIDANCE_NAME,
    LEOS_GUIDANCE_OP,
    LEOS_GUIDANCE_ORACLE_ID,
    P2_B5_39_INTENT_TYPES,
    P2_B5_39_OPS,
    DonnieAprilDrawIntent,
    DonnieAprilReturnIntent,
    LeosGuidanceIntent,
    bind_p2_b5_39_effect,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_39.json"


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
        game_id="test-p2-sb-219",
        config=GameConfig(seed=219),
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
    name: str,
    oracle_id: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    annotations: dict[str, object] = {}
    if type_line:
        annotations["type_line"] = type_line
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    zone_seat = owner if zone in {"library", "hand", "graveyard", "exile", "command"} else ctrl
    pstate = state.players.get(zone_seat)
    if pstate is not None:
        pstate.zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb219(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_219(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_cards = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_cards, {DONNIE_APRIL_NAME, LEOS_GUIDANCE_NAME})

        for h in spec["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        registry = default_semantic_choice_registry()
        for op in P2_B5_39_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_39_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        db = CardDatabase(resolve_pinned_card_db())
        da_rec = db.lookup(DONNIE_APRIL_NAME)
        lg_rec = db.lookup(LEOS_GUIDANCE_NAME)
        self.assertIsNotNone(da_rec)
        self.assertIsNotNone(lg_rec)
        self.assertEqual(da_rec.oracle_id, DONNIE_APRIL_ORACLE_ID)
        self.assertEqual(lg_rec.oracle_id, LEOS_GUIDANCE_ORACLE_ID)

    def test_donnie_april_both_modes_different_players_p2_sb_219(self) -> None:
        state = _make_state("p1", "p2", "p3")
        _add_card(
            state,
            object_id="obj_da",
            ref="ref_da",
            name=DONNIE_APRIL_NAME,
            oracle_id=DONNIE_APRIL_ORACLE_ID,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Mutant Ninja Human Turtle",
        )
        _add_card(
            state,
            object_id="obj_lib1",
            ref="ref_lib1",
            name="Island",
            oracle_id="00000000-0000-0000-0000-000000000001",
            zone="library",
            owner="p1",
            type_line="Basic Land — Island",
        )
        _add_card(
            state,
            object_id="obj_lib2",
            ref="ref_lib2",
            name="Island",
            oracle_id="00000000-0000-0000-0000-000000000001",
            zone="library",
            owner="p1",
            type_line="Basic Land — Island",
        )
        _add_card(
            state,
            object_id="obj_gy_art",
            ref="ref_gy_art",
            name="Sol Ring",
            oracle_id="00000000-0000-0000-0000-000000000002",
            zone="graveyard",
            owner="p2",
            type_line="Artifact",
        )
        _add_card(
            state,
            object_id="obj_gy_cr",
            ref="ref_gy_cr",
            name="Grizzly Bears",
            oracle_id="00000000-0000-0000-0000-000000000003",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Bear",
        )

        sink = _FakeSink(state)
        item = StackItem(
            ref="stk_da",
            stack_id="1",
            label=DONNIE_APRIL_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="obj_da",
            card_object_id=None,
            context={
                "effects": [
                    {
                        "op": DONNIE_APRIL_OP,
                        "p2_b5_39_version": 1,
                        "player": "$controller",
                    }
                ]
            },
        )
        bound = bind_p2_b5_39_effect(sink, item, item.context["effects"][0])
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref_da")

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DONNIE_APRIL_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)

        # Reject same player for both modes
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {
                    "modes": [DONNIE_APRIL_MODE_DRAW, DONNIE_APRIL_MODE_RETURN],
                    "draw_target": "p1",
                    "return_target": "p1",
                },
                sink,
            )

        # Reject zero modes
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"modes": []}, sink)

        comp = handler.complete(
            prep.continuation_effect,
            {
                "modes": [DONNIE_APRIL_MODE_DRAW, DONNIE_APRIL_MODE_RETURN],
                "draw_target": "p1",
                "return_target": "p2",
            },
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], DonnieAprilDrawIntent)
        self.assertEqual(len(comp.prepend_effects), 1)
        followup = comp.prepend_effects[0]
        self.assertEqual(followup["op"], DONNIE_APRIL_RETURN_OP)
        self.assertEqual(followup["target_player"], "p2")

        # Execute draw intent
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(len(state.players["p1"].zones["library"]), 0)

        # Return followup asks p2 to choose from artifact/instant/sorcery only
        ret_handler = registry.handler_for_operation(DONNIE_APRIL_RETURN_OP)
        ret_prep = ret_handler.prepare(followup, sink)
        self.assertIsNotNone(ret_prep.request)
        self.assertEqual(ret_prep.request.choice.legal_refs, ("ref_gy_art",))

        with self.assertRaises(SemanticChoiceError):
            ret_handler.complete(ret_prep.continuation_effect, {"return_card_ref": "ref_gy_cr"}, sink)

        ret_comp = ret_handler.complete(
            ret_prep.continuation_effect,
            {"return_card_ref": "ref_gy_art"},
            sink,
        )
        self.assertIsInstance(ret_comp.intents[0], DonnieAprilReturnIntent)
        execute_creation_intent(sink, ret_comp.intents[0])
        self.assertEqual(state.cards["obj_gy_art"].zone, "hand")
        self.assertIn("obj_gy_art", state.players["p2"].zones["hand"])

    def test_donnie_april_single_mode_and_empty_graveyard_p2_sb_219(self) -> None:
        state = _make_state("p1", "p2")
        _add_card(
            state,
            object_id="obj_da",
            ref="ref_da",
            name=DONNIE_APRIL_NAME,
            oracle_id=DONNIE_APRIL_ORACLE_ID,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Mutant Ninja Human Turtle",
        )
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DONNIE_APRIL_OP)
        prep = handler.prepare(
            {
                "op": DONNIE_APRIL_OP,
                "p2_b5_39_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_da",
                "modes": [DONNIE_APRIL_MODE_RETURN],
                "return_target": "p2",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)

        ret_handler = registry.handler_for_operation(DONNIE_APRIL_RETURN_OP)
        ret_prep = ret_handler.prepare(prep.auto_continue.prepend_effects[0], sink)
        self.assertIsNone(ret_prep.request)
        self.assertEqual(ret_prep.auto_continue.reason, "no_legal_targets")

    def test_leos_guidance_counters_and_untap_p2_sb_219(self) -> None:
        state = _make_state("p1", "p2")
        _add_card(
            state,
            object_id="obj_c1",
            ref="ref_c1",
            name="Turtle A",
            oracle_id="00000000-0000-0000-0000-000000000011",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Turtle",
            tapped=True,
        )
        _add_card(
            state,
            object_id="obj_c2",
            ref="ref_c2",
            name="Turtle B",
            oracle_id="00000000-0000-0000-0000-000000000012",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Turtle",
            tapped=True,
        )
        _add_card(
            state,
            object_id="obj_c3",
            ref="ref_c3",
            name="Turtle C",
            oracle_id="00000000-0000-0000-0000-000000000013",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Turtle",
            tapped=False,
        )
        _add_card(
            state,
            object_id="obj_c4",
            ref="ref_c4",
            name="Turtle D",
            oracle_id="00000000-0000-0000-0000-000000000014",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Turtle",
            tapped=True,
        )
        _add_card(
            state,
            object_id="obj_art",
            ref="ref_art",
            name="Sol Ring",
            oracle_id="00000000-0000-0000-0000-000000000002",
            zone="battlefield",
            owner="p1",
            type_line="Artifact",
            tapped=True,
        )

        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LEOS_GUIDANCE_OP)
        prep = handler.prepare(
            {
                "op": LEOS_GUIDANCE_OP,
                "p2_b5_39_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_lg",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.maximum, 3)
        self.assertEqual(
            prep.request.choice.legal_refs,
            ("ref_c1", "ref_c2", "ref_c3", "ref_c4"),
        )

        # Reject 4 targets
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"target_refs": ["ref_c1", "ref_c2", "ref_c3", "ref_c4"]},
                sink,
            )

        # Reject duplicate targets
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"target_refs": ["ref_c1", "ref_c1"]},
                sink,
            )

        # Reject non-creature
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"target_refs": ["ref_art"]},
                sink,
            )

        comp = handler.complete(
            prep.continuation_effect,
            {"target_refs": ["ref_c1", "ref_c2", "ref_c3"]},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], LeosGuidanceIntent)

        execute_creation_intent(sink, comp.intents[0])
        for oid in ("obj_c1", "obj_c2", "obj_c3"):
            self.assertEqual(state.cards[oid].counters.get("+1/+1"), 1)
            self.assertFalse(state.cards[oid].tapped)
        # Untargeted creature remains tapped with no counter
        self.assertEqual(state.cards["obj_c4"].counters.get("+1/+1", 0), 0)
        self.assertTrue(state.cards["obj_c4"].tapped)

    def test_leos_guidance_no_legal_creatures_p2_sb_219(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LEOS_GUIDANCE_OP)
        prep = handler.prepare(
            {
                "op": LEOS_GUIDANCE_OP,
                "p2_b5_39_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_lg",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "no_legal_targets")


if __name__ == "__main__":
    unittest.main()
