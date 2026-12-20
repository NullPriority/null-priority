"""Unit tests for P2 Stage B batch ``p2-sb-217`` (``p2-b5-37``).

Cards covered:
1. Day's Undoing (``810a6cf5-e9f4-48e1-8e06-3e0af85633ce``)
2. Metamorphose (``77d6c141-5670-4120-9346-dc2fdcb66e50``)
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
    DAYS_UNDOING_NAME,
    DAYS_UNDOING_OP,
    DAYS_UNDOING_ORACLE_ID,
    METAMORPHOSE_NAME,
    METAMORPHOSE_OP,
    METAMORPHOSE_ORACLE_ID,
    METAMORPHOSE_PUT_OP,
    P2_B5_37_INTENT_TYPES,
    P2_B5_37_OPS,
    DaysUndoingIntent,
    MetamorphoseIntent,
    MetamorphosePutIntent,
    bind_p2_b5_37_effect,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_37.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
                turn_sequence=self.state.turn_history.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    *,
    active_player: str = "p1",
    phase: str = "main1",
    step: str = "main",
    seed: int = 12345,
) -> GameState:
    players: dict[str, PlayerState] = {}
    for seat in seats:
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
        game_id="test-p2-sb-217",
        config=GameConfig(seed=seed),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        active_player=active_player,
        priority_player=active_player,
        phase=phase,
        step=step,
        stack=[],
        events=[],
        turn_history=TurnHistory(turn_sequence=1),
        current_turn=None,
        last_normal_turn_player=None,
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
    marked_damage: int = 0,
    position: str = "bottom",
) -> CardInstance:
    ctrl = owner if controller is None else controller
    annotations = {"type_line": type_line} if type_line else {}
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_seat = ctrl if zone == "battlefield" else owner
    if zone in state.players[zone_seat].zones:
        target_list = state.players[zone_seat].zones[zone]
        if position == "top":
            target_list.insert(0, object_id)
        else:
            target_list.append(object_id)
    return card


def _add_library_cards(
    state: GameState,
    owner: str,
    prefix: str,
    count: int,
) -> list[str]:
    ids: list[str] = []
    for i in range(count):
        oid = f"{prefix}_{i}"
        _add_card(
            state,
            object_id=oid,
            ref=f"ref_{oid}",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name=f"Library Card {i}",
            zone="library",
            owner=owner,
            type_line="Land",
        )
        ids.append(oid)
    return ids


class TestP2SB217(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_217(self) -> None:
        self.assertTrue(WIRE_SPEC_PATH.exists())
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {DAYS_UNDOING_NAME, METAMORPHOSE_NAME})

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertNotIn("(", node["match"]["exact_material"])

        registry = default_semantic_choice_registry()
        for op in P2_B5_37_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_37_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_db_oracle_ids_p2_sb_217(self) -> None:
        days = self.card_db.lookup(DAYS_UNDOING_NAME)
        meta = self.card_db.lookup(METAMORPHOSE_NAME)
        self.assertIsNotNone(days)
        self.assertIsNotNone(meta)
        self.assertEqual(days.oracle_id, DAYS_UNDOING_ORACLE_ID)
        self.assertEqual(meta.oracle_id, METAMORPHOSE_ORACLE_ID)

    def test_stack_effect_binding_p2_sb_217(self) -> None:
        state = _make_state()
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label=METAMORPHOSE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="meta_1",
            context={"target_ref": "opp_perm", "effects": [{"op": METAMORPHOSE_OP}]},
        )
        bound = bind_p2_b5_37_effect(state, item, {"op": METAMORPHOSE_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "meta_1")
        self.assertEqual(bound["target_ref"], "opp_perm")

    def test_days_undoing_own_turn_ends_turn_p2_sb_217(self) -> None:
        state = _make_state(active_player="p1", phase="main1", step="main")
        sink = _FakeSink(state, self.card_db)

        _add_library_cards(state, "p1", "p1_lib", 10)
        _add_library_cards(state, "p2", "p2_lib", 10)
        _add_card(
            state,
            object_id="p1_h1",
            ref="ref_p1_h1",
            oracle_id=DAYS_UNDOING_ORACLE_ID,
            printed_name="HandCard1",
            zone="hand",
            owner="p1",
            type_line="Instant",
        )
        _add_card(
            state,
            object_id="p1_g1",
            ref="ref_p1_g1",
            oracle_id=DAYS_UNDOING_ORACLE_ID,
            printed_name="GyCard1",
            zone="graveyard",
            owner="p1",
            type_line="Sorcery",
        )
        _add_card(
            state,
            object_id="p2_g1",
            ref="ref_p2_g1",
            oracle_id=METAMORPHOSE_ORACLE_ID,
            printed_name="GyCard2",
            zone="graveyard",
            owner="p2",
            type_line="Instant",
        )
        creature = _add_card(
            state,
            object_id="bf_c1",
            ref="ref_bf_c1",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Damaged Bear",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            marked_damage=3,
        )
        spell_card = _add_card(
            state,
            object_id="days_stack",
            ref="ref_days_stack",
            oracle_id=DAYS_UNDOING_ORACLE_ID,
            printed_name=DAYS_UNDOING_NAME,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
        )
        state.stack.append(
            StackItem(
                ref="stk_days",
                stack_id="10",
                label=DAYS_UNDOING_NAME,
                kind="spell",
                controller="p1",
                source_object_id="days_stack",
                card_object_id="days_stack",
                context={"effects": [{"op": DAYS_UNDOING_OP}]},
            )
        )
        state.stack.append(
            StackItem(
                ref="stk_trig",
                stack_id="11",
                label="Pending Trigger",
                kind="trigger",
                controller="p2",
                source_object_id="bf_c1",
                card_object_id=None,
                context={"effects": []},
            )
        )

        handler = default_semantic_choice_registry().handler_for_operation(DAYS_UNDOING_OP)
        prep = handler.prepare(
            {"op": DAYS_UNDOING_OP, "_actor": "p1", "_source_ref": "days_stack"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        comp = handler.complete(
            {"op": DAYS_UNDOING_OP, "_actor": "p1", "_source_ref": "days_stack"},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], DaysUndoingIntent)

        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["is_your_turn"])
        self.assertTrue(details["ended_turn"])
        self.assertEqual(details["shuffled_counts"]["p1"], 2)
        self.assertEqual(details["shuffled_counts"]["p2"], 1)
        self.assertEqual(details["drawn_counts"]["p1"], 7)
        self.assertEqual(details["drawn_counts"]["p2"], 7)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 7)
        self.assertEqual(len(state.players["p2"].zones["hand"]), 7)
        self.assertEqual(len(state.players["p1"].zones["graveyard"]), 0)
        self.assertEqual(len(state.players["p2"].zones["graveyard"]), 0)
        self.assertEqual(len(state.stack), 0)
        self.assertEqual(spell_card.zone, "exile")
        self.assertIn("days_stack", state.players["p1"].zones["exile"])
        self.assertEqual(creature.marked_damage, 0)
        self.assertEqual(state.phase, "ending")
        self.assertEqual(state.step, "cleanup")

    def test_days_undoing_opponent_turn_does_not_end_turn_p2_sb_217(self) -> None:
        state = _make_state(active_player="p2", phase="main1", step="main")
        sink = _FakeSink(state, self.card_db)

        _add_library_cards(state, "p1", "p1_lib", 10)
        _add_library_cards(state, "p2", "p2_lib", 10)
        creature = _add_card(
            state,
            object_id="bf_c1",
            ref="ref_bf_c1",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Damaged Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            marked_damage=2,
        )
        state.stack.append(
            StackItem(
                ref="stk_trig",
                stack_id="12",
                label="Other Trigger",
                kind="trigger",
                controller="p2",
                source_object_id="bf_c1",
                card_object_id=None,
                context={"effects": []},
            )
        )

        _, details = execute_creation_intent(
            sink,
            DaysUndoingIntent(actor="p1", source_ref="days_flash", turn_sequence=1),
        )
        self.assertFalse(details["is_your_turn"])
        self.assertFalse(details["ended_turn"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 7)
        self.assertEqual(len(state.players["p2"].zones["hand"]), 7)
        self.assertEqual(len(state.stack), 1)
        self.assertEqual(creature.marked_damage, 2)
        self.assertEqual(state.phase, "main1")
        self.assertEqual(state.step, "main")

    def test_days_undoing_short_library_records_empty_draw_p2_sb_217(self) -> None:
        state = _make_state(active_player="p2")
        sink = _FakeSink(state, self.card_db)
        _add_library_cards(state, "p1", "p1_lib", 3)
        _add_library_cards(state, "p2", "p2_lib", 8)

        _, details = execute_creation_intent(
            sink,
            DaysUndoingIntent(actor="p1", source_ref="days_short", turn_sequence=1),
        )
        self.assertEqual(details["drawn_counts"]["p1"], 3)
        self.assertEqual(details["drawn_counts"]["p2"], 7)
        self.assertIn("p1", details["empty_draw_seats"])

    def test_metamorphose_tuck_and_opponent_puts_creature_p2_sb_217(self) -> None:
        state = _make_state(active_player="p1")
        sink = _FakeSink(state, self.card_db)

        _add_library_cards(state, "p2", "p2_lib", 3)
        target = _add_card(
            state,
            object_id="opp_art",
            ref="ref_opp_art",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Sol Ring",
            zone="battlefield",
            owner="p2",
            type_line="Artifact",
        )
        hand_creature = _add_card(
            state,
            object_id="opp_hand_cr",
            ref="ref_opp_hand_cr",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Big Creature",
            zone="hand",
            owner="p2",
            type_line="Creature — Leviathan",
        )
        _add_card(
            state,
            object_id="opp_hand_inst",
            ref="ref_opp_hand_inst",
            oracle_id="00000000-0000-0000-0000-000000000005",
            printed_name="Counterspell",
            zone="hand",
            owner="p2",
            type_line="Instant",
        )

        registry = default_semantic_choice_registry()
        tuck_handler = registry.handler_for_operation(METAMORPHOSE_OP)
        effect = {"op": METAMORPHOSE_OP, "_actor": "p1", "_source_ref": "meta_1"}
        prep = tuck_handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["controller"], "p1")
        self.assertEqual(prep.request.choice.legal_refs, ("ref_opp_art",))

        comp = tuck_handler.complete(effect, sink, "ref_opp_art")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], MetamorphoseIntent)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], METAMORPHOSE_PUT_OP)

        _, tuck_details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(tuck_details["tucked"])
        self.assertEqual(target.zone, "library")
        # Top of owner's library is index 0.
        self.assertEqual(state.players["p2"].zones["library"][0], "opp_art")

        put_handler = registry.handler_for_operation(METAMORPHOSE_PUT_OP)
        put_effect = comp.prepend_effects[0]
        put_prep = put_handler.prepare(put_effect, sink)
        self.assertIsNotNone(put_prep.request)
        self.assertEqual(put_prep.request.public_context["opponent"], "p2")
        self.assertEqual(put_prep.request.choice.minimum, 0)
        self.assertEqual(put_prep.request.choice.maximum, 1)
        # Instant must NOT be an eligible candidate.
        self.assertEqual(put_prep.request.choice.legal_refs, ("ref_opp_hand_cr",))

        with self.assertRaises(SemanticChoiceError):
            put_handler.complete(put_effect, sink, "ref_opp_hand_inst")

        put_comp = put_handler.complete(put_effect, sink, "ref_opp_hand_cr")
        self.assertEqual(len(put_comp.intents), 1)
        self.assertIsInstance(put_comp.intents[0], MetamorphosePutIntent)
        _, put_details = execute_creation_intent(sink, put_comp.intents[0])
        self.assertEqual(put_details["put_card_ref"], "ref_opp_hand_cr")
        self.assertFalse(put_details["declined"])
        self.assertEqual(hand_creature.zone, "battlefield")
        self.assertEqual(hand_creature.controller, "p2")

    def test_metamorphose_opponent_may_decline_p2_sb_217(self) -> None:
        state = _make_state(active_player="p1")
        sink = _FakeSink(state, self.card_db)

        _add_card(
            state,
            object_id="opp_ench",
            ref="ref_opp_ench",
            oracle_id="00000000-0000-0000-0000-000000000006",
            printed_name="Rhystic Study",
            zone="battlefield",
            owner="p2",
            type_line="Enchantment",
        )
        hand_land = _add_card(
            state,
            object_id="opp_land",
            ref="ref_opp_land",
            oracle_id="00000000-0000-0000-0000-000000000007",
            printed_name="Island",
            zone="hand",
            owner="p2",
            type_line="Basic Land — Island",
        )

        execute_creation_intent(
            sink,
            MetamorphoseIntent(
                actor="p1",
                source_ref="meta_2",
                target_ref="ref_opp_ench",
                opponent="p2",
                turn_sequence=1,
            ),
        )
        put_handler = default_semantic_choice_registry().handler_for_operation(
            METAMORPHOSE_PUT_OP
        )
        put_effect = {
            "op": METAMORPHOSE_PUT_OP,
            "_actor": "p2",
            "_source_ref": "meta_2",
            "caster": "p1",
            "opponent": "p2",
            "target_ref": "ref_opp_ench",
        }
        put_comp = put_handler.complete(put_effect, sink, "")
        _, details = execute_creation_intent(sink, put_comp.intents[0])
        self.assertTrue(details["declined"])
        self.assertEqual(details["put_card_ref"], "")
        self.assertEqual(hand_land.zone, "hand")

    def test_metamorphose_illegal_target_skips_put_p2_sb_217(self) -> None:
        state = _make_state(active_player="p1")
        sink = _FakeSink(state, self.card_db)

        _add_card(
            state,
            object_id="opp_land",
            ref="ref_opp_land",
            oracle_id="00000000-0000-0000-0000-000000000007",
            printed_name="Forest",
            zone="hand",
            owner="p2",
            type_line="Basic Land — Forest",
        )
        # Target is already gone before resolution.
        _, tuck_details = execute_creation_intent(
            sink,
            MetamorphoseIntent(
                actor="p1",
                source_ref="meta_3",
                target_ref="ref_gone",
                opponent="p2",
                turn_sequence=1,
            ),
        )
        self.assertFalse(tuck_details["tucked"])

        put_handler = default_semantic_choice_registry().handler_for_operation(
            METAMORPHOSE_PUT_OP
        )
        put_effect = {
            "op": METAMORPHOSE_PUT_OP,
            "_actor": "p2",
            "_source_ref": "meta_3",
            "caster": "p1",
            "opponent": "p2",
            "target_ref": "ref_gone",
        }
        prep = put_handler.prepare(put_effect, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_metamorphose_no_legal_targets_auto_continues_p2_sb_217(self) -> None:
        state = _make_state(active_player="p1")
        sink = _FakeSink(state, self.card_db)

        # Only controller's own permanent is on the battlefield.
        _add_card(
            state,
            object_id="p1_art",
            ref="ref_p1_art",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Own Sol Ring",
            zone="battlefield",
            owner="p1",
            type_line="Artifact",
        )

        handler = default_semantic_choice_registry().handler_for_operation(METAMORPHOSE_OP)
        prep = handler.prepare(
            {"op": METAMORPHOSE_OP, "_actor": "p1", "_source_ref": "meta_4"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)


if __name__ == "__main__":
    unittest.main()
