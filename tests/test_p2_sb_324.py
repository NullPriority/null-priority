"""Unit tests for P2 Stage B batch ``p2-sb-324`` (``p2-b7-24``):
1. Sweep Away
2. Elemental Uprising
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_combat_triggers_19_runtime import (
    ELEMENTAL_UPRISING_EVENT,
    ELEMENTAL_UPRISING_OP,
    ELEMENTAL_UPRISING_STATS_KEY,
    SWEEP_AWAY_DEST_HAND,
    SWEEP_AWAY_DEST_LIBRARY_TOP,
    SWEEP_AWAY_EVENT,
    SWEEP_AWAY_OP,
    SWEEP_AWAY_STATS_KEY,
    ElementalUprisingIntent,
    SweepAwayIntent,
    elemental_uprising_active,
    elemental_uprising_must_be_blocked,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

SWEEP_AWAY_OID = "c6901a89-ac7d-4797-a027-97bb1cf42e60"
ELEMENTAL_UPRISING_OID = "d9d3f6fc-5087-451a-94b1-ffe1a5d30f5e"
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_24.json"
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
        game_id="test-p2-sb-324",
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
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra_context: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": [{"op": op, "player": "$controller"}]}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=source_object_id,
        context=ctx,
    )


class TestP2SB324(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()
        cls.spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))

    def test_wire_spec_matches_db_and_registry_p2_sb_324(self) -> None:
        handlers = {h["card_name"]: h for h in self.spec["handlers"]}
        self.assertEqual(
            set(handlers.keys()),
            {"Sweep Away", "Elemental Uprising"},
        )
        for name, oid in (
            ("Sweep Away", SWEEP_AWAY_OID),
            ("Elemental Uprising", ELEMENTAL_UPRISING_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = handlers[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            node = handler["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)
            self.assertTrue(node["lowerable"])

        self.assertIsNotNone(self.registry.handler_for_operation(SWEEP_AWAY_OP))
        self.assertIsNotNone(self.registry.handler_for_operation(ELEMENTAL_UPRISING_OP))

    def test_sweep_away_non_attacking_returns_to_owners_hand_p2_sb_324(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        spell = _add_card(
            state,
            object_id="1",
            ref="obj:sweep",
            oracle_id=SWEEP_AWAY_OID,
            printed_name="Sweep Away",
            zone="stack",
            owner="p1",
        )
        creature = _add_card(
            state,
            object_id="2",
            ref="obj:creature",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            controller="p1",  # stolen creature should still go to owner's hand
            annotations={"added_types": ["creature"]},
        )
        item = _make_stack_item(
            ref="stack:sweep1",
            stack_id="100",
            label="Sweep Away",
            controller="p1",
            source_object_id=spell.object_id,
            op=SWEEP_AWAY_OP,
            extra_context={"target_ref": creature.ref},
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(SWEEP_AWAY_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["moved"])
        self.assertFalse(details["was_attacking"])
        self.assertEqual(details["destination"], SWEEP_AWAY_DEST_HAND)
        self.assertEqual(details["owner"], "p2")
        self.assertEqual(creature.zone, "hand")
        self.assertEqual(creature.controller, "p2")
        self.assertIn(creature.object_id, state.players["p2"].zones["hand"])
        self.assertEqual(state.events[-1].code, SWEEP_AWAY_EVENT)
        self.assertEqual(len(state.players["p1"].stats[SWEEP_AWAY_STATS_KEY]), 1)

    def test_sweep_away_attacking_choice_top_of_library_or_hand_p2_sb_324(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        spell = _add_card(
            state,
            object_id="1",
            ref="obj:sweep",
            oracle_id=SWEEP_AWAY_OID,
            printed_name="Sweep Away",
            zone="stack",
            owner="p1",
        )
        existing_top = _add_card(
            state,
            object_id="10",
            ref="obj:lib_existing",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="library",
            owner="p2",
        )
        attacker = _add_card(
            state,
            object_id="2",
            ref="obj:attacker",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            annotations={"added_types": ["creature"], "attacking": True},
        )
        item = _make_stack_item(
            ref="stack:sweep2",
            stack_id="101",
            label="Sweep Away",
            controller="p1",
            source_object_id=spell.object_id,
            op=SWEEP_AWAY_OP,
            extra_context={"target_ref": attacker.ref},
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(SWEEP_AWAY_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            prep.request.choice.legal_values,
            (SWEEP_AWAY_DEST_HAND, SWEEP_AWAY_DEST_LIBRARY_TOP),
        )

        # Reject illegal choice.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                prep.continuation_effect,
                prep.request,
                {"destination": "exile"},
            )

        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"destination": SWEEP_AWAY_DEST_LIBRARY_TOP},
        )
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["moved"])
        self.assertTrue(details["was_attacking"])
        self.assertEqual(details["destination"], SWEEP_AWAY_DEST_LIBRARY_TOP)
        self.assertEqual(attacker.zone, "library")
        # Top of library is the last element.
        self.assertEqual(
            state.players["p2"].zones["library"],
            [existing_top.object_id, attacker.object_id],
        )
        self.assertNotIn("attacking", attacker.annotations)

        with self.assertRaises(SemanticNodeError):
            SweepAwayIntent(
                controller="p1",
                source_ref=spell.ref,
                target_ref=attacker.ref,
                destination="graveyard",
            )

    def test_sweep_away_illegal_target_fizzles_p2_sb_324(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        spell = _add_card(
            state,
            object_id="1",
            ref="obj:sweep",
            oracle_id=SWEEP_AWAY_OID,
            printed_name="Sweep Away",
            zone="stack",
            owner="p1",
        )
        land = _add_card(
            state,
            object_id="2",
            ref="obj:land",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
        )
        item = _make_stack_item(
            ref="stack:sweep3",
            stack_id="102",
            label="Sweep Away",
            controller="p1",
            source_object_id=spell.object_id,
            op=SWEEP_AWAY_OP,
            extra_context={"target_ref": land.ref},
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(SWEEP_AWAY_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(details["moved"])
        self.assertEqual(details["reason"], "illegal_or_missing_target")
        self.assertEqual(land.zone, "battlefield")

    def test_elemental_uprising_animates_land_and_must_block_p2_sb_324(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        spell = _add_card(
            state,
            object_id="1",
            ref="obj:uprising",
            oracle_id=ELEMENTAL_UPRISING_OID,
            printed_name="Elemental Uprising",
            zone="stack",
            owner="p1",
        )
        land = _add_card(
            state,
            object_id="2",
            ref="obj:forest",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack:uprising1",
            stack_id="200",
            label="Elemental Uprising",
            controller="p1",
            source_object_id=spell.object_id,
            op=ELEMENTAL_UPRISING_OP,
            extra_context={"target_ref": land.ref},
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(ELEMENTAL_UPRISING_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["applied"])
        self.assertTrue(details["still_a_land"])
        self.assertEqual(details["base_power"], 4)
        self.assertEqual(details["base_toughness"], 4)
        self.assertEqual(details["granted_keywords"], ["haste"])
        self.assertTrue(details["must_be_blocked_this_turn"])
        self.assertEqual(state.events[-1].code, ELEMENTAL_UPRISING_EVENT)
        self.assertEqual(len(state.players["p1"].stats[ELEMENTAL_UPRISING_STATS_KEY]), 1)

        self.assertIn("land", land.annotations["added_types"])
        self.assertIn("creature", land.annotations["added_types"])
        self.assertIn("elemental", land.annotations["added_subtypes"])
        self.assertIn("haste", land.annotations["granted_keywords"])
        self.assertEqual(land.annotations["base_power"], 4)
        self.assertEqual(land.annotations["base_toughness"], 4)

        self.assertIsNotNone(elemental_uprising_active(sink, land.ref))
        self.assertTrue(elemental_uprising_must_be_blocked(sink, land.ref))

        # Effect expires after the turn ends.
        state.turn_sequence = 2
        self.assertIsNone(elemental_uprising_active(sink, land.ref))
        self.assertFalse(elemental_uprising_must_be_blocked(sink, land.ref))

    def test_elemental_uprising_rejects_opponent_land_p2_sb_324(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        opp_land = _add_card(
            state,
            object_id="2",
            ref="obj:opp_forest",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
        )
        _, details = execute_creation_intent(
            sink,
            ElementalUprisingIntent(
                controller="p1",
                source_ref="obj:uprising",
                target_ref=opp_land.ref,
            ),
        )
        self.assertFalse(details["applied"])
        self.assertEqual(details["reason"], "illegal_or_missing_target")
        self.assertFalse(elemental_uprising_must_be_blocked(sink, opp_land.ref))


if __name__ == "__main__":
    unittest.main()
