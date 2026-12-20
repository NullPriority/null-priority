"""Unit tests for P2 Stage B batch ``p2-sb-336`` (``p2-b7-36``):
1. Burning-Tree Shaman
2. Jagged Poppet
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_damage_removal_10_runtime import (
    BURNING_TREE_SHAMAN_EVENT,
    BURNING_TREE_SHAMAN_OP,
    BURNING_TREE_SHAMAN_STATS_KEY,
    JAGGED_POPPET_DEALT_DAMAGE_EVENT,
    JAGGED_POPPET_DEALT_DAMAGE_OP,
    JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY,
    JAGGED_POPPET_HELLBENT_EVENT,
    JAGGED_POPPET_HELLBENT_OP,
    JAGGED_POPPET_HELLBENT_STATS_KEY,
    JaggedPoppetHellbentDiscardIntent,
    is_hellbent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

BURNING_TREE_SHAMAN_OID = "8593e899-8e6f-4d40-96ab-98788b3d9486"
JAGGED_POPPET_OID = "4beec1a6-a9c6-471f-b6fa-c754a42ad227"
MOUNTAIN_OID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
SWAMP_OID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_36.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 42,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-p2-sb-336",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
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
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    context: dict,
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context=dict(context),
    )


class TestP2Sb336(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_p2_sb_336(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        bts_rec = self.card_db.by_oracle_id(BURNING_TREE_SHAMAN_OID)
        poppet_rec = self.card_db.by_oracle_id(JAGGED_POPPET_OID)
        self.assertIsNotNone(bts_rec)
        self.assertIsNotNone(poppet_rec)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertNotIn("oracle_id", by_name["Burning-Tree Shaman"])
        self.assertNotIn("oracle_text_hash", by_name["Burning-Tree Shaman"])
        self.assertNotIn("oracle_id", by_name["Jagged Poppet"])
        self.assertNotIn("oracle_text_hash", by_name["Jagged Poppet"])

        bts_material = by_name["Burning-Tree Shaman"]["nodes"][0]["match"]["exact_material"]
        self.assertEqual(bts_material, bts_rec.oracle_text.strip())

        poppet_lines = [line.strip() for line in poppet_rec.oracle_text.splitlines() if line.strip()]
        poppet_materials = [node["match"]["exact_material"] for node in by_name["Jagged Poppet"]["nodes"]]
        self.assertEqual(poppet_materials, poppet_lines)

    def test_burning_tree_shaman_non_mana_ability_deals_damage_p2_sb_336(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        shaman = _add_card(
            state,
            object_id="1",
            ref="obj_shaman",
            oracle_id=BURNING_TREE_SHAMAN_OID,
            printed_name="Burning-Tree Shaman",
            zone="battlefield",
            owner="p1",
        )
        p2_before = state.players["p2"].life
        item = _make_stack_item(
            stack_id="10",
            ref="stk_bts",
            label="Burning-Tree Shaman",
            controller="p1",
            source_object_id=shaman.object_id,
            context={
                "activating_player": "p2",
                "is_mana_ability": False,
                "effects": [{"op": BURNING_TREE_SHAMAN_OP}],
            },
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": BURNING_TREE_SHAMAN_OP})
        handler = self.registry.handler_for_operation(BURNING_TREE_SHAMAN_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(state.players["p2"].life, p2_before - 1)
        self.assertEqual(state.players["p1"].stats[BURNING_TREE_SHAMAN_STATS_KEY][-1]["damage_dealt"], 1)
        self.assertEqual(state.events[-1].code, BURNING_TREE_SHAMAN_EVENT)

    def test_burning_tree_shaman_ignores_mana_ability_p2_sb_336(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        shaman = _add_card(
            state,
            object_id="1",
            ref="obj_shaman",
            oracle_id=BURNING_TREE_SHAMAN_OID,
            printed_name="Burning-Tree Shaman",
            zone="battlefield",
            owner="p1",
        )
        p2_before = state.players["p2"].life
        item = _make_stack_item(
            stack_id="11",
            ref="stk_bts_mana",
            label="Burning-Tree Shaman",
            controller="p1",
            source_object_id=shaman.object_id,
            context={
                "activating_player": "p2",
                "ability_kind": "mana",
                "effects": [{"op": BURNING_TREE_SHAMAN_OP}],
            },
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": BURNING_TREE_SHAMAN_OP})
        handler = self.registry.handler_for_operation(BURNING_TREE_SHAMAN_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(state.players["p2"].life, p2_before)
        self.assertEqual(state.players["p1"].stats[BURNING_TREE_SHAMAN_STATS_KEY][-1]["reason"], "mana_ability_ignored")

    def test_jagged_poppet_dealt_damage_interactive_discard_p2_sb_336(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        poppet = _add_card(
            state,
            object_id="1",
            ref="obj_poppet",
            oracle_id=JAGGED_POPPET_OID,
            printed_name="Jagged Poppet",
            zone="battlefield",
            owner="p1",
        )
        c1 = _add_card(state, object_id="2", ref="h1", oracle_id=MOUNTAIN_OID, printed_name="Mountain", zone="hand", owner="p1")
        c2 = _add_card(state, object_id="3", ref="h2", oracle_id=SWAMP_OID, printed_name="Swamp", zone="hand", owner="p1")
        c3 = _add_card(state, object_id="4", ref="h3", oracle_id=FOREST_OID, printed_name="Forest", zone="hand", owner="p1")

        item = _make_stack_item(
            stack_id="20",
            ref="stk_poppet_dmg",
            label="Jagged Poppet",
            controller="p1",
            source_object_id=poppet.object_id,
            context={"damage_amount": 2, "effects": [{"op": JAGGED_POPPET_DEALT_DAMAGE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": JAGGED_POPPET_DEALT_DAMAGE_OP})
        handler = self.registry.handler_for_operation(JAGGED_POPPET_DEALT_DAMAGE_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertEqual(prep.request.choice.zones, ("hand",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"discard_refs": ["h1"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"discard_refs": ["h1", "h1"]})

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, {"discard_refs": ["h1", "h3"]})
        execute_creation_intent(sink, completion.intents[0])

        self.assertEqual(c1.zone, "graveyard")
        self.assertEqual(c2.zone, "hand")
        self.assertEqual(c3.zone, "graveyard")
        self.assertEqual(state.players["p1"].stats[JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY][-1]["discard_count"], 2)
        self.assertEqual(state.events[-1].code, JAGGED_POPPET_DEALT_DAMAGE_EVENT)

    def test_jagged_poppet_dealt_damage_auto_discards_entire_hand_p2_sb_336(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        poppet = _add_card(
            state,
            object_id="1",
            ref="obj_poppet",
            oracle_id=JAGGED_POPPET_OID,
            printed_name="Jagged Poppet",
            zone="battlefield",
            owner="p1",
        )
        c1 = _add_card(state, object_id="2", ref="h1", oracle_id=MOUNTAIN_OID, printed_name="Mountain", zone="hand", owner="p1")
        item = _make_stack_item(
            stack_id="21",
            ref="stk_poppet_dmg_all",
            label="Jagged Poppet",
            controller="p1",
            source_object_id=poppet.object_id,
            context={"damage_amount": 3, "effects": [{"op": JAGGED_POPPET_DEALT_DAMAGE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": JAGGED_POPPET_DEALT_DAMAGE_OP})
        handler = self.registry.handler_for_operation(JAGGED_POPPET_DEALT_DAMAGE_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(c1.zone, "graveyard")
        self.assertEqual(state.players["p1"].stats[JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY][-1]["discard_count"], 1)

    def test_jagged_poppet_hellbent_requires_empty_hand_p2_sb_336(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        poppet = _add_card(
            state,
            object_id="1",
            ref="obj_poppet",
            oracle_id=JAGGED_POPPET_OID,
            printed_name="Jagged Poppet",
            zone="battlefield",
            owner="p1",
        )
        _add_card(state, object_id="2", ref="p1_h1", oracle_id=MOUNTAIN_OID, printed_name="Mountain", zone="hand", owner="p1")
        p2_c1 = _add_card(state, object_id="3", ref="p2_h1", oracle_id=SWAMP_OID, printed_name="Swamp", zone="hand", owner="p2")

        self.assertFalse(is_hellbent(sink, "p1"))
        item = _make_stack_item(
            stack_id="30",
            ref="stk_poppet_hb_fail",
            label="Jagged Poppet",
            controller="p1",
            source_object_id=poppet.object_id,
            context={
                "damaged_player": "p2",
                "damage_amount": 3,
                "is_combat_damage": True,
                "effects": [{"op": JAGGED_POPPET_HELLBENT_OP}],
            },
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": JAGGED_POPPET_HELLBENT_OP})
        handler = self.registry.handler_for_operation(JAGGED_POPPET_HELLBENT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(p2_c1.zone, "hand")
        self.assertEqual(state.players["p1"].stats[JAGGED_POPPET_HELLBENT_STATS_KEY][-1]["reason"], "hellbent_not_met")

    def test_jagged_poppet_hellbent_interactive_and_resolution_recheck_p2_sb_336(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        poppet = _add_card(
            state,
            object_id="1",
            ref="obj_poppet",
            oracle_id=JAGGED_POPPET_OID,
            printed_name="Jagged Poppet",
            zone="battlefield",
            owner="p1",
        )
        p2_c1 = _add_card(state, object_id="2", ref="p2_h1", oracle_id=SWAMP_OID, printed_name="Swamp", zone="hand", owner="p2")
        p2_c2 = _add_card(state, object_id="3", ref="p2_h2", oracle_id=FOREST_OID, printed_name="Forest", zone="hand", owner="p2")
        p2_c3 = _add_card(state, object_id="4", ref="p2_h3", oracle_id=GRIZZLY_BEARS_OID, printed_name="Grizzly Bears", zone="hand", owner="p2")

        self.assertTrue(is_hellbent(sink, "p1"))
        item = _make_stack_item(
            stack_id="31",
            ref="stk_poppet_hb_ok",
            label="Jagged Poppet",
            controller="p1",
            source_object_id=poppet.object_id,
            context={
                "damaged_player": "p2",
                "damage_amount": 2,
                "is_combat_damage": True,
                "effects": [{"op": JAGGED_POPPET_HELLBENT_OP}],
            },
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": JAGGED_POPPET_HELLBENT_OP})
        handler = self.registry.handler_for_operation(JAGGED_POPPET_HELLBENT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, {"discard_refs": ["p2_h1", "p2_h3"]})
        execute_creation_intent(sink, completion.intents[0])

        self.assertEqual(p2_c1.zone, "graveyard")
        self.assertEqual(p2_c2.zone, "hand")
        self.assertEqual(p2_c3.zone, "graveyard")
        self.assertEqual(state.events[-1].code, JAGGED_POPPET_HELLBENT_EVENT)

        # Execution-time intervening-if recheck: draw a card into p1's hand before resolving.
        _add_card(state, object_id="5", ref="p1_draw", oracle_id=MOUNTAIN_OID, printed_name="Mountain", zone="hand", owner="p1")
        execute_creation_intent(
            sink,
            JaggedPoppetHellbentDiscardIntent(
                controller="p1",
                source_ref="obj_poppet",
                damaged_player="p2",
                damage_amount=1,
                discard_refs=("p2_h2",),
                is_combat_damage=True,
            ),
        )
        self.assertEqual(p2_c2.zone, "hand")
        self.assertEqual(state.players["p1"].stats[JAGGED_POPPET_HELLBENT_STATS_KEY][-1]["reason"], "hellbent_not_met")


if __name__ == "__main__":
    unittest.main()
