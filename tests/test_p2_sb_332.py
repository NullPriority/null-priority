"""Unit tests for P2 Stage B batch ``p2-sb-332`` (``p2-b7-32``):
1. Gruesome Menagerie
2. Engulf the Shore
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
from quorune.semantic_runtime.p2_reanimate_graveyard_03_runtime import (
    ENGULF_THE_SHORE_EVENT,
    ENGULF_THE_SHORE_OP,
    ENGULF_THE_SHORE_STATS_KEY,
    GRUESOME_MENAGERIE_EVENT,
    GRUESOME_MENAGERIE_OP,
    GRUESOME_MENAGERIE_STATS_KEY,
    EngulfTheShoreIntent,
    GruesomeMenagerieIntent,
    count_controlled_islands,
    engulf_the_shore_targets,
    gruesome_menagerie_candidates,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

GRUESOME_MENAGERIE_OID = "f95fda8c-0737-447f-9212-1c459062b9e7"
ENGULF_THE_SHORE_OID = "a3d4ed7c-c586-4581-96dc-977636d27583"

LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"   # MV 1, 1/1 Creature
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"    # MV 2, 2/2 Creature
CIVIC_WAYFINDER_OID = "b9e53414-c21f-4479-b8c1-8b36c3e6e006"  # MV 3, 2/2 Creature
HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"       # MV 4, 3/3 Creature
MEMNITE_OID = "7663ac7c-1de3-4250-b96a-fae9dbd66a27"          # MV 0, 1/1 Artifact Creature
LIGHTNING_BOLT_OID = "4457ed35-7c10-48c8-9776-456485fdf070"   # MV 1, Instant
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"           # Basic Land — Island
STEAM_VENTS_OID = "17039058-822d-409f-938c-b727a366ba63"      # Land — Island Mountain
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"           # Basic Land — Forest

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_32.json"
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
        game_id="test-p2-sb-332",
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


class TestP2Sb332(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_oracle_text_p2_sb_332(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers.keys()), {"Gruesome Menagerie", "Engulf the Shore"})

        for card_name, oid in (
            ("Gruesome Menagerie", GRUESOME_MENAGERIE_OID),
            ("Engulf the Shore", ENGULF_THE_SHORE_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = handlers[card_name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(handler["expected_node_count"], 1)
            node = handler["nodes"][0]
            self.assertTrue(node["lowerable"])
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)

    def test_registry_and_handler_metadata_p2_sb_332(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (GRUESOME_MENAGERIE_OP, ENGULF_THE_SHORE_OP):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_gruesome_menagerie_full_1_2_3_sequence_p2_sb_332(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(GRUESOME_MENAGERIE_OP)

        # Eligible cards in p1 graveyard
        mv1 = _add_card(
            state, object_id="1", ref="elf-1", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="graveyard", owner="p1",
        )
        mv2 = _add_card(
            state, object_id="2", ref="bear-2", oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears", zone="graveyard", owner="p1",
        )
        mv3 = _add_card(
            state, object_id="3", ref="way-3", oracle_id=CIVIC_WAYFINDER_OID,
            printed_name="Civic Wayfinder", zone="graveyard", owner="p1",
        )
        # Ineligible cards in p1 graveyard & opponent graveyard
        mv0 = _add_card(
            state, object_id="4", ref="mem-0", oracle_id=MEMNITE_OID,
            printed_name="Memnite", zone="graveyard", owner="p1",
        )
        mv4 = _add_card(
            state, object_id="5", ref="giant-4", oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant", zone="graveyard", owner="p1",
        )
        bolt = _add_card(
            state, object_id="6", ref="bolt-1", oracle_id=LIGHTNING_BOLT_OID,
            printed_name="Lightning Bolt", zone="graveyard", owner="p1",
        )
        opp_mv1 = _add_card(
            state, object_id="7", ref="opp-elf-1", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="graveyard", owner="p2",
        )

        self.assertEqual(gruesome_menagerie_candidates(sink, "p1", 1), ("elf-1",))
        self.assertEqual(gruesome_menagerie_candidates(sink, "p1", 2), ("bear-2",))
        self.assertEqual(gruesome_menagerie_candidates(sink, "p1", 3), ("way-3",))

        item = StackItem(
            ref="gm-stack",
            stack_id="100",
            label="Gruesome Menagerie",
            kind="spell",
            controller="p1",
            source_object_id="900",
            context={"effects": [{"op": GRUESOME_MENAGERIE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": GRUESOME_MENAGERIE_OP}
        )

        # Step 1: MV 1
        prep1 = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, ("elf-1",))
        self.assertEqual(prep1.request.choice.zones, ("graveyard",))
        comp1 = handler.complete(sink, item, prep1.continuation_effect, prep1.request, "elf-1")
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: MV 2
        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("bear-2",))
        comp2 = handler.complete(sink, item, prep2.continuation_effect, prep2.request, "bear-2")
        self.assertEqual(comp2.intents, ())
        self.assertEqual(len(comp2.prepend_effects), 1)

        # Step 3: MV 3
        prep3 = handler.prepare(sink, item, comp2.prepend_effects[0])
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.choice.legal_refs, ("way-3",))
        comp3 = handler.complete(sink, item, prep3.continuation_effect, prep3.request, "way-3")
        self.assertEqual(len(comp3.intents), 1)
        self.assertIsInstance(comp3.intents[0], GruesomeMenagerieIntent)

        execute_creation_intent(sink, comp3.intents[0])

        for card in (mv1, mv2, mv3):
            self.assertEqual(card.zone, "battlefield")
            self.assertEqual(card.controller, "p1")
            self.assertIn(card.object_id, state.players["p1"].zones["battlefield"])
            self.assertNotIn(card.object_id, state.players["p1"].zones["graveyard"])

        for untouched in (mv0, mv4, bolt, opp_mv1):
            self.assertEqual(untouched.zone, "graveyard")

        records = state.players["p1"].stats[GRUESOME_MENAGERIE_STATS_KEY]
        self.assertEqual(records[-1]["returned_refs"], ["elf-1", "bear-2", "way-3"])
        self.assertTrue(any(e.code == GRUESOME_MENAGERIE_EVENT for e in state.events))

    def test_gruesome_menagerie_skips_empty_mv_bucket_p2_sb_332(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(GRUESOME_MENAGERIE_OP)

        mv1 = _add_card(
            state, object_id="1", ref="elf-1", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="graveyard", owner="p1",
        )
        # No MV 2 creature in graveyard
        mv3 = _add_card(
            state, object_id="3", ref="way-3", oracle_id=CIVIC_WAYFINDER_OID,
            printed_name="Civic Wayfinder", zone="graveyard", owner="p1",
        )
        item = StackItem(
            ref="gm-skip",
            stack_id="101",
            label="Gruesome Menagerie",
            kind="spell",
            controller="p1",
            source_object_id="901",
            context={"effects": [{"op": GRUESOME_MENAGERIE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": GRUESOME_MENAGERIE_OP}
        )

        prep1 = handler.prepare(sink, item, bound)
        self.assertEqual(prep1.request.choice.legal_refs, ("elf-1",))
        comp1 = handler.complete(sink, item, prep1.continuation_effect, prep1.request, {"selected_ref": "elf-1"})

        # Prepare skips empty MV 2 and directly prompts MV 3
        prep3 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.choice.legal_refs, ("way-3",))
        self.assertEqual(prep3.request.public_context["mana_value"], 3)
        comp3 = handler.complete(sink, item, prep3.continuation_effect, prep3.request, "way-3")

        execute_creation_intent(sink, comp3.intents[0])
        self.assertEqual(mv1.zone, "battlefield")
        self.assertEqual(mv3.zone, "battlefield")

    def test_gruesome_menagerie_empty_and_illegal_choice_p2_sb_332(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(GRUESOME_MENAGERIE_OP)
        item = StackItem(
            ref="gm-empty",
            stack_id="102",
            label="Gruesome Menagerie",
            kind="spell",
            controller="p1",
            source_object_id="902",
            context={"effects": [{"op": GRUESOME_MENAGERIE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": GRUESOME_MENAGERIE_OP}
        )

        prep_empty = handler.prepare(sink, item, bound)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(len(prep_empty.preparation_intents), 1)
        execute_creation_intent(sink, prep_empty.preparation_intents[0])
        self.assertEqual(state.players["p1"].stats[GRUESOME_MENAGERIE_STATS_KEY][-1]["returned_count"], 0)

        # Reject illegal selection when MV 1 creature exists
        _add_card(
            state, object_id="1", ref="elf-1", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="graveyard", owner="p1",
        )
        prep_leg = handler.prepare(sink, item, bound)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep_leg.continuation_effect, prep_leg.request, "not-a-legal-ref")

        # Binder rejects missing controller
        no_ctrl_item = StackItem(
            ref="gm-bad",
            stack_id="103",
            label="Gruesome Menagerie",
            kind="spell",
            controller="",
            source_object_id="903",
            context={"effects": [{"op": GRUESOME_MENAGERIE_OP}]},
        )
        with self.assertRaises(SemanticNodeError):
            _bind_original_occurrence_result(sink, no_ctrl_item, {"op": GRUESOME_MENAGERIE_OP})

    def test_engulf_the_shore_counts_islands_and_owners_p2_sb_332(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(ENGULF_THE_SHORE_OP)

        # p1 controls 2 Islands (basic Island + Steam Vents) and 1 Forest (not an Island)
        _add_card(
            state, object_id="1", ref="isl-1", oracle_id=ISLAND_OID,
            printed_name="Island", zone="battlefield", owner="p1",
        )
        _add_card(
            state, object_id="2", ref="sv-1", oracle_id=STEAM_VENTS_OID,
            printed_name="Steam Vents", zone="battlefield", owner="p1",
        )
        _add_card(
            state, object_id="3", ref="for-1", oracle_id=FOREST_OID,
            printed_name="Forest", zone="battlefield", owner="p1",
        )
        # p2's Island does not count for p1
        _add_card(
            state, object_id="4", ref="p2-isl", oracle_id=ISLAND_OID,
            printed_name="Island", zone="battlefield", owner="p2",
        )

        # Creatures on battlefield
        own_elf = _add_card(
            state, object_id="10", ref="own-elf", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="battlefield", owner="p1",
        )  # toughness 1 <= 2 -> bounce to p1 hand
        opp_bear = _add_card(
            state, object_id="11", ref="opp-bear", oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears", zone="battlefield", owner="p2",
        )  # toughness 2 <= 2 -> bounce to p2 hand
        stolen_elf = _add_card(
            state, object_id="12", ref="stolen-elf", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="battlefield", owner="p2", controller="p1",
        )  # p1 controls p2's creature, toughness 1 <= 2 -> bounce to OWNER (p2) hand!
        big_giant = _add_card(
            state, object_id="13", ref="big-giant", oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant", zone="battlefield", owner="p2",
        )  # toughness 3 > 2 -> stays on battlefield
        buffed_bear = _add_card(
            state, object_id="14", ref="buffed-bear", oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears", zone="battlefield", owner="p1",
        )  # toughness 2 + 1 counter = 3 > 2 -> stays on battlefield
        buffed_bear.counters["+1/+1"] = 1

        self.assertEqual(count_controlled_islands(sink, "p1"), 2)
        island_count, bounce_refs = engulf_the_shore_targets(sink, "p1")
        self.assertEqual(island_count, 2)
        self.assertEqual(set(bounce_refs), {"own-elf", "opp-bear", "stolen-elf"})

        item = StackItem(
            ref="ets-stack",
            stack_id="200",
            label="Engulf the Shore",
            kind="spell",
            controller="p1",
            source_object_id="910",
            context={"effects": [{"op": ENGULF_THE_SHORE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": ENGULF_THE_SHORE_OP}
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], EngulfTheShoreIntent)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, None, "anything")

        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(own_elf.zone, "hand")
        self.assertEqual(own_elf.controller, "p1")
        self.assertIn(own_elf.object_id, state.players["p1"].zones["hand"])

        self.assertEqual(opp_bear.zone, "hand")
        self.assertEqual(opp_bear.controller, "p2")
        self.assertIn(opp_bear.object_id, state.players["p2"].zones["hand"])

        self.assertEqual(stolen_elf.zone, "hand")
        self.assertEqual(stolen_elf.controller, "p2")
        self.assertIn(stolen_elf.object_id, state.players["p2"].zones["hand"])

        self.assertEqual(big_giant.zone, "battlefield")
        self.assertEqual(buffed_bear.zone, "battlefield")

        records = state.players["p1"].stats[ENGULF_THE_SHORE_STATS_KEY]
        self.assertEqual(records[-1]["island_count"], 2)
        self.assertEqual(records[-1]["bounced_count"], 3)
        self.assertTrue(any(e.code == ENGULF_THE_SHORE_EVENT for e in state.events))

    def test_engulf_the_shore_zero_islands_p2_sb_332(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        elf = _add_card(
            state, object_id="1", ref="elf-1", oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves", zone="battlefield", owner="p1",
        )
        zero_t = _add_card(
            state, object_id="2", ref="zero-t", oracle_id=MEMNITE_OID,
            printed_name="Memnite", zone="battlefield", owner="p2",
            annotations={"effective_toughness": 0},
        )
        execute_creation_intent(
            sink,
            EngulfTheShoreIntent(controller="p1", source_ref="ets-0"),
        )
        self.assertEqual(elf.zone, "battlefield")
        self.assertEqual(zero_t.zone, "hand")
        self.assertEqual(zero_t.controller, "p2")


if __name__ == "__main__":
    unittest.main()
