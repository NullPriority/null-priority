"""Unit tests for P2 Stage B batch ``p2-sb-334`` (``p2-b7-34``):
1. Invert // Invent (split Instant // Instant)
2. Rakdos Roustabout (Creature — Ogre Warrior)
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
from quorune.semantic_runtime.p2_draw_library_10_runtime import (
    INVENT_EVENT,
    INVENT_OP,
    INVENT_STATS_KEY,
    INVERT_EVENT,
    INVERT_OP,
    INVERT_STATS_KEY,
    RAKDOS_ROUSTABOUT_EVENT,
    RAKDOS_ROUSTABOUT_OP,
    RAKDOS_ROUSTABOUT_STATS_KEY,
    InventIntent,
    InvertIntent,
    RakdosRoustaboutBlockedIntent,
    is_pt_switched,
    should_trigger_becomes_blocked_once,
    switched_power_toughness,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

INVERT_INVENT_OID = "9a378964-2c04-4d60-a905-c819d37ed4c3"
RAKDOS_ROUSTABOUT_OID = "c696d82e-6dee-4766-bc08-33af00f61717"
INSTANT_OID = "008c92bc-3022-4d34-aa04-584576ff8f8e"  # Deem Worthy
SORCERY_OID = "008011e2-7b82-4962-af6e-be627112f37f"  # Theft of Dreams
PLANESWALKER_OID = "021b4745-4a15-462c-a6b0-2dee1dc9d196"  # Tamiyo, Compleated Sage

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_34.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.shuffled_seats: list[str] = []

    def shuffle_library(self, seat: str) -> None:
        self.shuffled_seats.append(seat)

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
        game_id="test-p2-sb-334",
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
    kind: str,
    controller: str,
    source_object_id: str,
    op: str,
    context: dict | None = None,
) -> StackItem:
    ctx = {"effects": [{"op": op, "p2_b7_34_version": 1, "player": "$controller"}]}
    if context:
        ctx.update(context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None if kind == "trigger" else source_object_id,
        context=ctx,
    )


class TestP2Sb334(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_334(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b7-34-invert", "p2-b7-34-invent", "p2-b7-34-rakdos-roustabout"},
        )
        for op in (INVERT_OP, INVENT_OP, RAKDOS_ROUSTABOUT_OP):
            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

        invert_invent_rec = self.card_db.by_oracle_id(INVERT_INVENT_OID)
        self.assertIsNotNone(invert_invent_rec)
        roustabout_rec = self.card_db.by_oracle_id(RAKDOS_ROUSTABOUT_OID)
        self.assertIsNotNone(roustabout_rec)
        self.assertIn(
            spec["handlers"][2]["nodes"][0]["match"]["exact_material"],
            roustabout_rec.oracle_text,
        )

    def test_invert_switch_two_creatures_and_double_switch_p2_sb_334(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=RAKDOS_ROUSTABOUT_OID,
            printed_name="Rakdos Roustabout",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=RAKDOS_ROUSTABOUT_OID,
            printed_name="Rakdos Roustabout",
            zone="battlefield",
            owner="p2",
        )
        item = _make_stack_item(
            stack_id="10",
            ref="stk:10",
            label="Invert",
            kind="spell",
            controller="p1",
            source_object_id="10",
            op=INVERT_OP,
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": INVERT_OP})
        handler = self.registry.handler_for_operation(INVERT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)

        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, ["obj:1", "obj:2"])
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], InvertIntent)
        execute_creation_intent(sink, comp.intents[0])

        self.assertTrue(is_pt_switched(sink, "obj:1"))
        self.assertTrue(is_pt_switched(sink, "obj:2"))
        self.assertEqual(switched_power_toughness(3, 2, switched=True), (2, 3))
        self.assertEqual(state.players["p1"].stats[INVERT_STATS_KEY][-1]["switched_refs"], ["obj:1", "obj:2"])
        self.assertTrue(any(e.code == INVERT_EVENT for e in state.events))

        # Switching a second time returns power/toughness to normal.
        execute_creation_intent(
            sink,
            InvertIntent(controller="p1", source_ref="stk:11", target_refs=("obj:1",)),
        )
        self.assertFalse(is_pt_switched(sink, "obj:1"))
        self.assertTrue(is_pt_switched(sink, "obj:2"))

    def test_invert_no_targets_and_validation_p2_sb_334(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="12",
            ref="stk:12",
            label="Invert",
            kind="spell",
            controller="p1",
            source_object_id="12",
            op=INVERT_OP,
        )
        handler = self.registry.handler_for_operation(INVERT_OP)
        _, bound = _bind_original_occurrence_result(sink, item, {"op": INVERT_OP})
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.players["p1"].stats[INVERT_STATS_KEY][-1]["switched_refs"], [])

        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=RAKDOS_ROUSTABOUT_OID,
            printed_name="Rakdos Roustabout",
            zone="battlefield",
            owner="p1",
        )
        prep2 = handler.prepare(sink, item, bound)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep2.continuation_effect, prep2.request, ["obj:1", "obj:1"])

    def test_invent_search_instant_and_sorcery_and_shuffle_p2_sb_334(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=INSTANT_OID,
            printed_name="Deem Worthy",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=INSTANT_OID,
            printed_name="Deem Worthy",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="3",
            ref="obj:3",
            oracle_id=SORCERY_OID,
            printed_name="Theft of Dreams",
            zone="library",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="20",
            ref="stk:20",
            label="Invent",
            kind="spell",
            controller="p1",
            source_object_id="20",
            op=INVENT_OP,
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": INVENT_OP})
        handler = self.registry.handler_for_operation(INVENT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)

        # Reject two pure instants.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["obj:1", "obj:2"])

        # Accept one instant and one sorcery.
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, ["obj:1", "obj:3"])
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], InventIntent)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(state.cards["1"].zone, "hand")
        self.assertEqual(state.cards["3"].zone, "hand")
        self.assertEqual(state.cards["2"].zone, "library")
        self.assertEqual(sink.shuffled_seats, ["p1"])
        rec = state.players["p1"].stats[INVENT_STATS_KEY][-1]
        self.assertEqual(rec["revealed_refs"], ["obj:1", "obj:3"])
        self.assertTrue(rec["shuffled"])
        self.assertTrue(any(e.code == INVENT_EVENT for e in state.events))

    def test_invent_no_legal_cards_still_shuffles_p2_sb_334(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="21",
            ref="stk:21",
            label="Invent",
            kind="spell",
            controller="p1",
            source_object_id="21",
            op=INVENT_OP,
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": INVENT_OP})
        handler = self.registry.handler_for_operation(INVENT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(sink.shuffled_seats, ["p1"])
        self.assertEqual(state.players["p1"].stats[INVENT_STATS_KEY][-1]["moved_refs"], [])

    def test_rakdos_roustabout_blocked_player_and_planeswalker_p2_sb_334(self) -> None:
        self.assertFalse(should_trigger_becomes_blocked_once([]))
        self.assertTrue(should_trigger_becomes_blocked_once(["obj:b1"]))
        self.assertTrue(should_trigger_becomes_blocked_once(["obj:b1", "obj:b2"]))

        state = _make_state()
        state.players["p2"].life = 20
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=RAKDOS_ROUSTABOUT_OID,
            printed_name="Rakdos Roustabout",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=PLANESWALKER_OID,
            printed_name="Tamiyo, Compleated Sage",
            zone="battlefield",
            owner="p2",
            annotations={"loyalty": 5},
        )

        # Attacking defending player.
        item_player = _make_stack_item(
            stack_id="30",
            ref="stk:30",
            label="Rakdos Roustabout trigger",
            kind="trigger",
            controller="p1",
            source_object_id="1",
            op=RAKDOS_ROUSTABOUT_OP,
            context={"defending_player": "p2"},
        )
        _, bound_pl = _bind_original_occurrence_result(
            sink, item_player, {"op": RAKDOS_ROUSTABOUT_OP}
        )
        handler = self.registry.handler_for_operation(RAKDOS_ROUSTABOUT_OP)
        prep_pl = handler.prepare(sink, item_player, bound_pl)
        self.assertIsNone(prep_pl.request)
        self.assertIsInstance(prep_pl.preparation_intents[0], RakdosRoustaboutBlockedIntent)
        execute_creation_intent(sink, prep_pl.preparation_intents[0])
        self.assertEqual(state.players["p2"].life, 19)

        # Attacking defending planeswalker.
        item_pw = _make_stack_item(
            stack_id="31",
            ref="stk:31",
            label="Rakdos Roustabout trigger",
            kind="trigger",
            controller="p1",
            source_object_id="1",
            op=RAKDOS_ROUSTABOUT_OP,
            context={"defender_planeswalker_ref": "obj:2"},
        )
        _, bound_pw = _bind_original_occurrence_result(
            sink, item_pw, {"op": RAKDOS_ROUSTABOUT_OP}
        )
        prep_pw = handler.prepare(sink, item_pw, bound_pw)
        self.assertIsNone(prep_pw.request)
        execute_creation_intent(sink, prep_pw.preparation_intents[0])
        self.assertEqual(state.cards["2"].annotations["loyalty"], 4)
        self.assertEqual(
            state.players["p1"].stats[RAKDOS_ROUSTABOUT_STATS_KEY][-1]["damage_dealt_to"],
            "planeswalker",
        )
        self.assertTrue(any(e.code == RAKDOS_ROUSTABOUT_EVENT for e in state.events))


if __name__ == "__main__":
    unittest.main()
