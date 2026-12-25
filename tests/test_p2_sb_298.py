"""Unit tests for P2 Stage B batch ``p2-sb-298`` (``p2-b6-58``):
1. Case the Joint
2. Deathbonnet Sprout // Deathbonnet Hulk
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
from quorune.semantic_runtime.draw_library_09_runtime import (
    CASE_THE_JOINT_CAPABILITY,
    CASE_THE_JOINT_EVENT,
    CASE_THE_JOINT_OP,
    CASE_THE_JOINT_STATS_KEY,
    DEATHBONNET_BACK_FACE,
    DEATHBONNET_HULK_CAPABILITY,
    DEATHBONNET_HULK_EVENT,
    DEATHBONNET_HULK_OP,
    DEATHBONNET_HULK_STATS_KEY,
    DEATHBONNET_SPROUT_CAPABILITY,
    DEATHBONNET_SPROUT_EVENT,
    DEATHBONNET_SPROUT_OP,
    DEATHBONNET_SPROUT_STATS_KEY,
    P2_B6_58_OPS,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

CASE_OID = "575d067a-83a0-49e7-8a74-e3e46a946c8c"
DEATHBONNET_OID = "c92d6f26-5856-42dc-9ee5-21292d78a1fb"
SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b6_58.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=self._next_event_id,
                revision=self._next_event_id,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )
        self._next_event_id += 1


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players: dict[str, PlayerState] = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
            "stack": [],
        }
        players[seat] = ps
    return GameState(
        game_id="test_p2_sb_298",
        config=GameConfig(seed=298),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _make_stack_item(
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    kind: str = "spell",
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"p2_b6_58_version": 1, "player": "$controller"},
    )


class TestP2Sb298(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_298(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 3)

        case_row = self.card_db.by_oracle_id(CASE_OID)
        dfc_row = self.card_db.by_oracle_id(DEATHBONNET_OID)
        self.assertIsNotNone(case_row)
        self.assertIsNotNone(dfc_row)
        self.assertEqual(
            spec["handlers"][0]["nodes"][0]["match"]["exact_material"],
            case_row.oracle_text,
        )
        for op in P2_B6_58_OPS:
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.rule_references)
            self.assertTrue(handler.capability_dependencies)

        self.assertEqual(
            self.registry.handler_for_operation(CASE_THE_JOINT_OP).capability,
            CASE_THE_JOINT_CAPABILITY,
        )
        self.assertEqual(
            self.registry.handler_for_operation(DEATHBONNET_SPROUT_OP).capability,
            DEATHBONNET_SPROUT_CAPABILITY,
        )
        self.assertEqual(
            self.registry.handler_for_operation(DEATHBONNET_HULK_OP).capability,
            DEATHBONNET_HULK_CAPABILITY,
        )

    def test_case_the_joint_draws_two_and_looks_privately_p2_sb_298(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        sink = _FakeSink(state, self.card_db)

        # p1 library (bottom -> top): obj_p1_top3, obj_p1_d2, obj_p1_d1
        p1_cards = [
            _make_card("1", "ref_p1_top3", CASE_OID, "Case the Joint", "library", "p1"),
            _make_card("2", "ref_p1_d2", CASE_OID, "Case the Joint", "library", "p1"),
            _make_card("3", "ref_p1_d1", CASE_OID, "Case the Joint", "library", "p1"),
        ]
        p2_top = _make_card(
            "4", "ref_p2_secret", DEATHBONNET_OID, "Deathbonnet Sprout", "library", "p2"
        )
        for card in (*p1_cards, p2_top):
            state.cards[card.object_id] = card
            state.players[card.owner].zones["library"].append(card.object_id)

        item = _make_stack_item(
            "10", "src_case", "Case the Joint", "p1", "100", CASE_THE_JOINT_OP
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": CASE_THE_JOINT_OP, "p2_b6_58_version": 1}
        )
        handler = self.registry.handler_for_operation(CASE_THE_JOINT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, result = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(result["drawn_count"], 2)
        self.assertEqual(result["drawn_refs"], ("ref_p1_d1", "ref_p1_d2"))
        self.assertEqual(state.players["p1"].zones["hand"], ["3", "2"])
        self.assertEqual(result["looked_seats"], ("p1", "p2", "p3"))

        priv = state.players["p1"].stats[CASE_THE_JOINT_STATS_KEY][-1]
        by_seat = {entry["seat"]: entry for entry in priv["looked_entries"]}
        self.assertEqual(by_seat["p1"]["top_ref"], "ref_p1_top3")
        self.assertEqual(by_seat["p2"]["top_ref"], "ref_p2_secret")
        self.assertTrue(by_seat["p3"]["empty_library"])

        # Public event must not leak hidden top-card identities.
        public_ev = next(e for e in state.events if e.code == CASE_THE_JOINT_EVENT)
        self.assertNotIn("ref_p2_secret", json.dumps(public_ev.details))
        self.assertNotIn("Deathbonnet Sprout", json.dumps(public_ev.details))
        self.assertEqual(public_ev.details["drawn_count"], 2)

    def test_deathbonnet_sprout_mills_without_transform_under_threshold_p2_sb_298(
        self,
    ) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        sprout = _make_card(
            "10", "ref_sprout", DEATHBONNET_OID, "Deathbonnet Sprout", "battlefield", "p1"
        )
        gy_c1 = _make_card(
            "11", "ref_gy_c1", DEATHBONNET_OID, "Deathbonnet Sprout", "graveyard", "p1"
        )
        lib_top = _make_card(
            "12", "ref_lib_c2", DEATHBONNET_OID, "Deathbonnet Sprout", "library", "p1"
        )
        for card in (sprout, gy_c1, lib_top):
            state.cards[card.object_id] = card
            state.players[card.owner].zones[card.zone].append(card.object_id)

        item = _make_stack_item(
            "20",
            "ref_sprout",
            "Deathbonnet Sprout",
            "p1",
            "10",
            DEATHBONNET_SPROUT_OP,
            kind="triggered",
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": DEATHBONNET_SPROUT_OP, "p2_b6_58_version": 1}
        )
        handler = self.registry.handler_for_operation(DEATHBONNET_SPROUT_OP)
        prep = handler.prepare(sink, item, bound)
        _, result = execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(result["milled_ref"], "ref_lib_c2")
        self.assertEqual(result["graveyard_creature_count"], 2)
        self.assertFalse(result["transformed"])
        self.assertFalse(sprout.annotations.get("transformed", False))
        self.assertIn("12", state.players["p1"].zones["graveyard"])
        self.assertTrue(any(e.code == DEATHBONNET_SPROUT_EVENT for e in state.events))
        self.assertEqual(
            len(state.players["p1"].stats[DEATHBONNET_SPROUT_STATS_KEY]), 1
        )

    def test_deathbonnet_sprout_transforms_at_three_creatures_p2_sb_298(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        sprout = _make_card(
            "10", "ref_sprout", DEATHBONNET_OID, "Deathbonnet Sprout", "battlefield", "p1"
        )
        gy_c1 = _make_card(
            "11", "ref_gy_c1", DEATHBONNET_OID, "Deathbonnet Sprout", "graveyard", "p1"
        )
        gy_c2 = _make_card(
            "12", "ref_gy_c2", DEATHBONNET_OID, "Deathbonnet Sprout", "graveyard", "p1"
        )
        lib_top = _make_card(
            "13", "ref_lib_c3", DEATHBONNET_OID, "Deathbonnet Sprout", "library", "p1"
        )
        for card in (sprout, gy_c1, gy_c2, lib_top):
            state.cards[card.object_id] = card
            state.players[card.owner].zones[card.zone].append(card.object_id)

        item = _make_stack_item(
            "21",
            "ref_sprout",
            "Deathbonnet Sprout",
            "p1",
            "10",
            DEATHBONNET_SPROUT_OP,
            kind="triggered",
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": DEATHBONNET_SPROUT_OP, "p2_b6_58_version": 1}
        )
        handler = self.registry.handler_for_operation(DEATHBONNET_SPROUT_OP)
        prep = handler.prepare(sink, item, bound)
        _, result = execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(result["graveyard_creature_count"], 3)
        self.assertTrue(result["transformed"])
        self.assertTrue(sprout.annotations.get("transformed"))
        self.assertEqual(sprout.annotations.get("active_face"), DEATHBONNET_BACK_FACE)

    def test_deathbonnet_hulk_exiles_creature_for_counter_p2_sb_298(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        hulk = _make_card(
            "30",
            "ref_hulk",
            DEATHBONNET_OID,
            "Deathbonnet Hulk",
            "battlefield",
            "p1",
            annotations={"transformed": True, "active_face": DEATHBONNET_BACK_FACE},
        )
        opp_creature = _make_card(
            "31",
            "ref_opp_creature",
            DEATHBONNET_OID,
            "Deathbonnet Sprout",
            "graveyard",
            "p2",
        )
        opp_instant = _make_card(
            "32",
            "ref_opp_instant",
            CASE_OID,
            "Case the Joint",
            "graveyard",
            "p2",
        )
        for card in (hulk, opp_creature, opp_instant):
            state.cards[card.object_id] = card
            state.players[card.owner].zones[card.zone].append(card.object_id)

        item = _make_stack_item(
            "40",
            "ref_hulk",
            "Deathbonnet Hulk",
            "p1",
            "30",
            DEATHBONNET_HULK_OP,
            kind="triggered",
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": DEATHBONNET_HULK_OP, "p2_b6_58_version": 1}
        )
        handler = self.registry.handler_for_operation(DEATHBONNET_HULK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.choice.zones, ("graveyard",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, {"target_ref": "nonexistent_ref"})

        comp = handler.complete(sink, item, bound, {"target_ref": "ref_opp_creature"})
        _, result = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(result["exiled_ref"], "ref_opp_creature")
        self.assertTrue(result["exiled_was_creature"])
        self.assertTrue(result["counter_added"])
        self.assertEqual(hulk.counters["+1/+1"], 1)
        self.assertEqual(opp_creature.zone, "exile")
        self.assertTrue(any(e.code == DEATHBONNET_HULK_EVENT for e in state.events))
        self.assertEqual(len(state.players["p1"].stats[DEATHBONNET_HULK_STATS_KEY]), 1)

    def test_deathbonnet_hulk_noncreature_and_decline_no_counter_p2_sb_298(
        self,
    ) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        hulk = _make_card(
            "30", "ref_hulk", DEATHBONNET_OID, "Deathbonnet Hulk", "battlefield", "p1"
        )
        gy_instant = _make_card(
            "32", "ref_gy_instant", CASE_OID, "Case the Joint", "graveyard", "p2"
        )
        for card in (hulk, gy_instant):
            state.cards[card.object_id] = card
            state.players[card.owner].zones[card.zone].append(card.object_id)

        item = _make_stack_item(
            "41",
            "ref_hulk",
            "Deathbonnet Hulk",
            "p1",
            "30",
            DEATHBONNET_HULK_OP,
            kind="triggered",
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": DEATHBONNET_HULK_OP, "p2_b6_58_version": 1}
        )
        handler = self.registry.handler_for_operation(DEATHBONNET_HULK_OP)

        # Exile non-creature -> no counter
        comp = handler.complete(sink, item, bound, {"target_ref": "ref_gy_instant"})
        _, result = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(result["exiled_ref"], "ref_gy_instant")
        self.assertFalse(result["exiled_was_creature"])
        self.assertFalse(result["counter_added"])
        self.assertEqual(gy_instant.zone, "exile")

        # Empty graveyards -> auto-continue without counter
        prep_empty = handler.prepare(sink, item, bound)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        _, res_empty = execute_creation_intent(sink, prep_empty.preparation_intents[0])
        self.assertIsNone(res_empty["exiled_ref"])
        self.assertFalse(res_empty["counter_added"])


if __name__ == "__main__":
    unittest.main()
