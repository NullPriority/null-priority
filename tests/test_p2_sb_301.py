"""Unit tests for P2 Stage B batch ``p2-sb-301`` (``p2-b7-01``):
1. Tainted Indulgence
2. Take to the Streets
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
from quorune.semantic_runtime.p2_combat_triggers_18_runtime import (
    TAINTED_INDULGENCE_CAPABILITY,
    TAINTED_INDULGENCE_DISCARD_EVENT,
    TAINTED_INDULGENCE_DISCARD_OP,
    TAINTED_INDULGENCE_DRAW_EVENT,
    TAINTED_INDULGENCE_OP,
    TAINTED_INDULGENCE_STATS_KEY,
    TAKE_TO_THE_STREETS_ANNOTATION,
    TAKE_TO_THE_STREETS_CAPABILITY,
    TAKE_TO_THE_STREETS_EVENT,
    TAKE_TO_THE_STREETS_OP,
    TAKE_TO_THE_STREETS_STATS_KEY,
    TaintedIndulgenceDiscardIntent,
    TaintedIndulgenceDrawIntent,
    TakeToTheStreetsIntent,
    distinct_graveyard_mana_values,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

TAINTED_INDULGENCE_OID = "6944092f-22c6-4b65-840d-8c1b70883127"
TAKE_TO_THE_STREETS_OID = "b3606b80-8d1b-4417-8902-a7ccf6b97cbb"

# Real DB sample cards for mana value diversity & Citizen/non-Citizen tests
MV0_OID = "0019beff-1528-4131-ae21-9e7a3cf7fbfb"  # Brightglass Gearhulk // Brightglass Gearhulk (MV 0)
MV1_OID = "0006faf6-7a61-426c-9034-579f2cfcfa83"  # Sensory Deprivation (MV 1)
MV2_OID = "000492bf-7eaa-4939-a51c-4eef74e4c1d1"  # Mine Security (MV 2, Creature - Kavu Soldier)
MV3_OID = "0004ebd0-dfd6-4276-b4a6-de0003e94237"  # Static Orb (MV 3)
MV4_OID = "00037840-6089-42ec-8c5c-281f9f474504"  # Nissa, Worldsoul Speaker (MV 4, Creature - Elf Druid)
MV5_OID = "00078ea3-0462-4a6e-b7b1-25fea012b2b7"  # Kavaron Consumed (MV 5)

CITIZEN_OID = "0049438b-e37e-4c57-820e-f2ddf3322170"  # High-Rise Sawjack (Creature - Elf Citizen)
CITIZEN_2_OID = "011da9c5-aa8a-4fa0-b1f2-62b9f3760476"  # Belladonna Took (Legendary Creature - Halfling Citizen)

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_01.json"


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
    turn_sequence: int = 3,
) -> GameState:
    players = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        for z in ("battlefield", "hand", "graveyard", "exile", "library", "stack"):
            ps.zones.setdefault(z, [])
        players[seat] = ps
    state = GameState(
        game_id="test-p2-sb-301",
        config=GameConfig(seed=301),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = turn_sequence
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
    ctrl = controller or owner
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[str(object_id)] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(str(object_id))
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=str(stack_id),
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=str(source_object_id),
        context={"effects": [{"op": op, "player": "$controller"}]},
    )


class TestP2SB301(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_pinned_db_oracle_text_p2_sb_301(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {"Tainted Indulgence", "Take to the Streets"})

        ti_rec = self.card_db.by_oracle_id(TAINTED_INDULGENCE_OID)
        self.assertIsNotNone(ti_rec)
        self.assertEqual(
            by_name["Tainted Indulgence"]["nodes"][0]["match"]["exact_material"],
            ti_rec.oracle_text,
        )
        self.assertIn(
            TAINTED_INDULGENCE_CAPABILITY,
            by_name["Tainted Indulgence"]["nodes"][0]["capability_deps"],
        )

        tts_rec = self.card_db.by_oracle_id(TAKE_TO_THE_STREETS_OID)
        self.assertIsNotNone(tts_rec)
        self.assertEqual(
            by_name["Take to the Streets"]["nodes"][0]["match"]["exact_material"],
            tts_rec.oracle_text,
        )
        self.assertIn(
            TAKE_TO_THE_STREETS_CAPABILITY,
            by_name["Take to the Streets"]["nodes"][0]["capability_deps"],
        )

        for handler in spec["handlers"]:
            for forbidden in ("oracle_id", "oracle_text_hash"):
                self.assertNotIn(forbidden, handler)

    def test_registry_and_stack_binding_p2_sb_301(self) -> None:
        for op in (TAINTED_INDULGENCE_OP, TAINTED_INDULGENCE_DISCARD_OP, TAKE_TO_THE_STREETS_OP):
            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        for idx, (op, name) in enumerate(
            (
                (TAINTED_INDULGENCE_OP, "Tainted Indulgence"),
                (TAKE_TO_THE_STREETS_OP, "Take to the Streets"),
            ),
            start=1,
        ):
            item = _make_stack_item(
                ref=f"stk-{idx}",
                stack_id=str(idx),
                label=name,
                controller="p1",
                source_object_id=f"src-{idx}",
                op=op,
            )
            _, bound = _bind_original_occurrence_result(sink, item, {"op": op, "player": "$controller"})
            self.assertEqual(bound["controller"], "p1")
            self.assertEqual(bound["source_ref"], f"stk-{idx}")

    def test_tainted_indulgence_draws_two_and_discards_when_fewer_than_five_mvs_p2_sb_301(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        # 4 distinct MVs in graveyard (0, 1, 2, 3) -> still must discard
        for idx, (oid, name) in enumerate(
            (
                (MV0_OID, "Brightglass Gearhulk // Brightglass Gearhulk"),
                (MV1_OID, "Sensory Deprivation"),
                (MV2_OID, "Mine Security"),
                (MV3_OID, "Static Orb"),
            ),
            start=1,
        ):
            _add_card(state, object_id=f"gy-{idx}", ref=f"gy-ref-{idx}", oracle_id=oid, printed_name=name, zone="graveyard", owner="p1")
        # 2 cards in library to draw
        _add_card(state, object_id="lib-1", ref="lib-ref-1", oracle_id=MV4_OID, printed_name="Nissa, Worldsoul Speaker", zone="library", owner="p1")
        _add_card(state, object_id="lib-2", ref="lib-ref-2", oracle_id=MV5_OID, printed_name="Kavaron Consumed", zone="library", owner="p1")
        # 1 card already in hand
        _add_card(state, object_id="hand-1", ref="hand-ref-1", oracle_id=MV1_OID, printed_name="Sensory Deprivation", zone="hand", owner="p1")

        item = _make_stack_item(
            ref="stk-ti",
            stack_id="10",
            label="Tainted Indulgence",
            controller="p1",
            source_object_id="ti-src",
            op=TAINTED_INDULGENCE_OP,
        )
        draw_handler = self.registry.handler_for_operation(TAINTED_INDULGENCE_OP)
        _, bound = _bind_original_occurrence_result(sink, item, {"op": TAINTED_INDULGENCE_OP, "player": "$controller"})
        prep = draw_handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = draw_handler.complete(sink, item, bound, prep.request, "resolve")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], TaintedIndulgenceDrawIntent)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], TAINTED_INDULGENCE_DISCARD_OP)

        _, draw_details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(draw_details["cards_drawn"], 2)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 3)
        self.assertEqual(len(state.players["p1"].zones["library"]), 0)

        discard_handler = self.registry.handler_for_operation(TAINTED_INDULGENCE_DISCARD_OP)
        disc_effect = dict(comp.prepend_effects[0])
        disc_prep = discard_handler.prepare(sink, item, disc_effect)
        self.assertIsNotNone(disc_prep.request)
        self.assertIsNone(disc_prep.auto_continue)
        self.assertEqual(disc_prep.request.choice.minimum, 1)
        self.assertEqual(disc_prep.request.choice.maximum, 1)
        self.assertEqual(set(disc_prep.request.choice.legal_refs), {"hand-ref-1", "lib-ref-1", "lib-ref-2"})

        with self.assertRaises(SemanticChoiceError):
            discard_handler.complete(sink, item, disc_effect, disc_prep.request, "illegal-ref")

        disc_comp = discard_handler.complete(sink, item, disc_effect, disc_prep.request, {"discard_ref": "lib-ref-1"})
        self.assertEqual(len(disc_comp.intents), 1)
        self.assertIsInstance(disc_comp.intents[0], TaintedIndulgenceDiscardIntent)
        _, disc_details = execute_creation_intent(sink, disc_comp.intents[0])
        self.assertTrue(disc_details["discarded"])
        self.assertEqual(state.cards["lib-1"].zone, "graveyard")
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(disc_details["pre_distinct_mv_count"], 4)
        self.assertEqual(disc_details["post_distinct_mv_count"], 5)

        codes = [ev.code for ev in state.events]
        self.assertIn(TAINTED_INDULGENCE_DRAW_EVENT, codes)
        self.assertIn(TAINTED_INDULGENCE_DISCARD_EVENT, codes)
        self.assertEqual(len(state.players["p1"].stats[TAINTED_INDULGENCE_STATS_KEY]), 2)

    def test_tainted_indulgence_skips_discard_with_five_distinct_mvs_p2_sb_301(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        # 5 distinct MVs (0, 1, 2, 3, 4) plus a duplicate MV 1
        for idx, (oid, name) in enumerate(
            (
                (MV0_OID, "Brightglass Gearhulk // Brightglass Gearhulk"),
                (MV1_OID, "Sensory Deprivation"),
                (MV1_OID, "Sensory Deprivation"),
                (MV2_OID, "Mine Security"),
                (MV3_OID, "Static Orb"),
                (MV4_OID, "Nissa, Worldsoul Speaker"),
            ),
            start=1,
        ):
            _add_card(state, object_id=f"gy-{idx}", ref=f"gy-ref-{idx}", oracle_id=oid, printed_name=name, zone="graveyard", owner="p1")
        _add_card(state, object_id="hand-1", ref="hand-ref-1", oracle_id=MV5_OID, printed_name="Kavaron Consumed", zone="hand", owner="p1")

        self.assertEqual(distinct_graveyard_mana_values(sink, "p1"), (0, 1, 2, 3, 4))

        item = _make_stack_item(
            ref="stk-ti-2",
            stack_id="11",
            label="Tainted Indulgence",
            controller="p1",
            source_object_id="ti-src-2",
            op=TAINTED_INDULGENCE_DISCARD_OP,
        )
        discard_handler = self.registry.handler_for_operation(TAINTED_INDULGENCE_DISCARD_OP)
        disc_prep = discard_handler.prepare(
            sink,
            item,
            {"op": TAINTED_INDULGENCE_DISCARD_OP, "controller": "p1", "source_ref": "stk-ti-2"},
        )
        self.assertIsNone(disc_prep.request)
        self.assertIsNotNone(disc_prep.auto_continue)
        self.assertEqual(disc_prep.auto_continue.reason, "five_or_more_mana_values_in_graveyard")
        self.assertFalse(bool(disc_prep.continuation_effect))
        self.assertEqual(state.cards["hand-1"].zone, "hand")

    def test_tainted_indulgence_handles_empty_library_and_empty_hand_p2_sb_301(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _, details = execute_creation_intent(
            sink,
            TaintedIndulgenceDrawIntent(controller="p1", source_ref="stk-empty", count=2),
        )
        self.assertEqual(details["cards_drawn"], 0)
        self.assertEqual(details["empty_library_draws"], 2)

        item = _make_stack_item(
            ref="stk-empty",
            stack_id="12",
            label="Tainted Indulgence",
            controller="p1",
            source_object_id="ti-empty",
            op=TAINTED_INDULGENCE_DISCARD_OP,
        )
        discard_handler = self.registry.handler_for_operation(TAINTED_INDULGENCE_DISCARD_OP)
        disc_prep = discard_handler.prepare(
            sink,
            item,
            {"op": TAINTED_INDULGENCE_DISCARD_OP, "controller": "p1", "source_ref": "stk-empty"},
        )
        self.assertIsNone(disc_prep.request)
        self.assertIsNotNone(disc_prep.auto_continue)
        self.assertEqual(disc_prep.auto_continue.reason, "empty_hand_no_discard")

    def test_take_to_the_streets_buffs_creatures_and_grants_citizens_vigilance_p2_sb_301(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _FakeSink(state, self.card_db)
        # Controlled Citizen
        cit1 = _add_card(state, object_id="cit-1", ref="cit-ref-1", oracle_id=CITIZEN_OID, printed_name="High-Rise Sawjack", zone="battlefield", owner="p1")
        # Controlled Legendary Citizen
        cit2 = _add_card(state, object_id="cit-2", ref="cit-ref-2", oracle_id=CITIZEN_2_OID, printed_name="Belladonna Took", zone="battlefield", owner="p1")
        # Controlled non-Citizen creature
        non_cit = _add_card(state, object_id="nc-1", ref="nc-ref-1", oracle_id=MV2_OID, printed_name="Mine Security", zone="battlefield", owner="p1")
        # Controlled non-creature artifact (should NOT be buffed)
        art = _add_card(state, object_id="art-1", ref="art-ref-1", oracle_id=MV3_OID, printed_name="Static Orb", zone="battlefield", owner="p1")
        # Opponent's Citizen (should NOT be buffed)
        opp_cit = _add_card(state, object_id="opp-1", ref="opp-ref-1", oracle_id=CITIZEN_OID, printed_name="High-Rise Sawjack", zone="battlefield", owner="p2")

        item = _make_stack_item(
            ref="stk-tts",
            stack_id="20",
            label="Take to the Streets",
            controller="p1",
            source_object_id="tts-src",
            op=TAKE_TO_THE_STREETS_OP,
        )
        handler = self.registry.handler_for_operation(TAKE_TO_THE_STREETS_OP)
        _, bound = _bind_original_occurrence_result(sink, item, {"op": TAKE_TO_THE_STREETS_OP, "player": "$controller"})
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, bound, prep.request, "resolve")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], TakeToTheStreetsIntent)

        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["turn_sequence"], 4)
        self.assertEqual(set(details["citizen_refs"]), {"cit-ref-1", "cit-ref-2"})
        self.assertEqual(details["non_citizen_refs"], ["nc-ref-1"])
        self.assertEqual(set(details["affected_refs"]), {"cit-ref-1", "cit-ref-2", "nc-ref-1"})

        # Verify Citizen buffs (+3/+3 + vigilance until end of turn)
        for cit in (cit1, cit2):
            self.assertEqual(cit.annotations["temp_power_bonus"], 3)
            self.assertEqual(cit.annotations["temp_toughness_bonus"], 3)
            self.assertIn("vigilance", cit.annotations["granted_keywords"])
            buff = cit.annotations[TAKE_TO_THE_STREETS_ANNOTATION][0]
            self.assertEqual(buff["power_delta"], 3)
            self.assertEqual(buff["toughness_delta"], 3)
            self.assertEqual(buff["granted_keywords"], ["vigilance"])
            self.assertEqual(buff["duration"], "until_end_of_turn")
            self.assertTrue(buff["is_citizen"])

        # Verify non-Citizen buff (+2/+2, no vigilance)
        self.assertEqual(non_cit.annotations["temp_power_bonus"], 2)
        self.assertEqual(non_cit.annotations["temp_toughness_bonus"], 2)
        self.assertNotIn("vigilance", non_cit.annotations.get("granted_keywords", []))
        nc_buff = non_cit.annotations[TAKE_TO_THE_STREETS_ANNOTATION][0]
        self.assertEqual(nc_buff["power_delta"], 2)
        self.assertEqual(nc_buff["toughness_delta"], 2)
        self.assertFalse(nc_buff["is_citizen"])

        # Verify non-creature and opponent's Citizen are untouched
        self.assertNotIn(TAKE_TO_THE_STREETS_ANNOTATION, art.annotations)
        self.assertNotIn(TAKE_TO_THE_STREETS_ANNOTATION, opp_cit.annotations)

        # Verify event & stats
        self.assertIn(TAKE_TO_THE_STREETS_EVENT, [ev.code for ev in state.events])
        self.assertEqual(len(state.players["p1"].stats[TAKE_TO_THE_STREETS_STATS_KEY]), 1)


if __name__ == "__main__":
    unittest.main()
