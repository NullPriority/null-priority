"""Unit tests for P2 Stage B batch ``p2-sb-295`` (``p2-b6-55``).

Cards covered:
1. Cry of the Carnarium (``1b9a5170-39c0-4cbf-a041-f3c15f1359ae``)
2. Test of Talents (``d808262d-43ca-46f8-ab8b-b584773f9c58``)
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_draw_library_04_runtime import (
    CRY_CAPABILITY,
    CRY_EVENT,
    CRY_EXILE_REPLACED_EVENT,
    CRY_OP,
    TEST_CAPABILITY,
    TEST_COUNTER_EVENT,
    TEST_EVENT,
    TEST_EXILE_OP,
    TEST_OP,
    apply_cry_of_the_carnarium_die_replacement,
    get_cry_of_the_carnarium_pt_delta,
    should_exile_dying_creature,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

CRY_OID = "1b9a5170-39c0-4cbf-a041-f3c15f1359ae"
TEST_OID = "d808262d-43ca-46f8-ab8b-b584773f9c58"
SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_55.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase, *, seed: int = 42) -> None:
        self.state = state
        self.card_db = card_db
        self.rng = random.Random(seed)
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=self._next_event_id,
            revision=self._next_event_id,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.turn_order[0],
            phase="main",
            step="main1",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self._next_event_id += 1
        self.state.events.append(ev)


def _make_state(*seats: str, turn_sequence: int = 3) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        for z in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
            p.zones.setdefault(z, [])
    state = GameState(
        game_id="test-p2-sb-295",
        config=GameConfig(seed=123),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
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
    ctrl = owner if controller is None else controller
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
    if zone in state.players[owner].zones and zone != "battlefield":
        state.players[owner].zones[zone].append(object_id)
    elif zone == "battlefield":
        state.players[ctrl].zones["battlefield"].append(object_id)
    return card


class TestP2Sb295(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registrations_p2_sb_295(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {"Cry of the Carnarium", "Test of Talents"})

        for name, oid in (("Cry of the Carnarium", CRY_OID), ("Test of Talents", TEST_OID)):
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            exact = handler["nodes"][0]["match"]["exact_material"]
            self.assertEqual(exact, rec.oracle_text)

        self.assertIn(CRY_OP, self.registry.operations)
        self.assertIn(TEST_OP, self.registry.operations)
        self.assertIn(TEST_EXILE_OP, self.registry.operations)

        cry_handler = self.registry.handler_for_operation(CRY_OP)
        test_handler = self.registry.handler_for_operation(TEST_OP)
        exile_handler = self.registry.handler_for_operation(TEST_EXILE_OP)
        self.assertEqual(cry_handler.capability, CRY_CAPABILITY)
        self.assertEqual(test_handler.capability, TEST_CAPABILITY)
        self.assertEqual(exile_handler.capability, TEST_CAPABILITY)

        for h in (cry_handler, test_handler, exile_handler):
            self.assertEqual(h.schema_version, 1)
            self.assertTrue(h.rule_references)
            self.assertTrue(h.capability_dependencies)

    def test_cry_of_the_carnarium_debuff_and_graveyard_exile_p2_sb_295(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=4)
        sink = _FakeSink(state, self.db)

        cry_card = _add_card(
            state,
            object_id="100",
            ref="obj_cry",
            oracle_id=CRY_OID,
            printed_name="Cry of the Carnarium",
            zone="stack",
            owner="p1",
        )
        bf_creature = _add_card(
            state,
            object_id="101",
            ref="obj_bf_bear",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear"},
        )
        bf_noncreature = _add_card(
            state,
            object_id="102",
            ref="obj_bf_relic",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Test Relic",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact"},
        )
        gy_died_now = _add_card(
            state,
            object_id="103",
            ref="obj_gy_died_now",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Died Now",
            zone="graveyard",
            owner="p2",
            annotations={
                "type_line": "Creature — Elf",
                "entered_graveyard_from_battlefield_turn_sequence": 4,
            },
        )
        gy_died_prev = _add_card(
            state,
            object_id="104",
            ref="obj_gy_died_prev",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Died Prev",
            zone="graveyard",
            owner="p2",
            annotations={
                "type_line": "Creature — Elf",
                "entered_graveyard_from_battlefield_turn_sequence": 3,
            },
        )
        gy_milled_now = _add_card(
            state,
            object_id="105",
            ref="obj_gy_milled_now",
            oracle_id="00000000-0000-0000-0000-000000000005",
            printed_name="Milled Now",
            zone="graveyard",
            owner="p1",
            annotations={
                "type_line": "Creature — Goblin",
                "previous_zone": "library",
                "zone_changed_turn_sequence": 4,
            },
        )
        gy_artifact_now = _add_card(
            state,
            object_id="106",
            ref="obj_gy_artifact_now",
            oracle_id="00000000-0000-0000-0000-000000000006",
            printed_name="Broken Relic",
            zone="graveyard",
            owner="p2",
            annotations={
                "type_line": "Artifact",
                "entered_graveyard_from_battlefield_turn_sequence": 4,
            },
        )

        item = StackItem(
            ref=cry_card.ref,
            stack_id="100",
            label=cry_card.printed_name,
            kind="spell",
            controller="p1",
            source_object_id=cry_card.object_id,
            context={"effects": [{"op": CRY_OP}]},
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": CRY_OP})
        handler = self.registry.handler_for_operation(CRY_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(get_cry_of_the_carnarium_pt_delta(sink, bf_creature), (-2, -2))
        self.assertEqual(get_cry_of_the_carnarium_pt_delta(sink, bf_creature, turn_sequence=5), (0, 0))
        self.assertEqual(get_cry_of_the_carnarium_pt_delta(sink, bf_noncreature), (0, 0))

        self.assertEqual(gy_died_now.zone, "exile")
        self.assertIn(gy_died_now.object_id, state.players["p2"].zones["exile"])
        self.assertEqual(gy_died_prev.zone, "graveyard")
        self.assertEqual(gy_milled_now.zone, "graveyard")
        self.assertEqual(gy_artifact_now.zone, "graveyard")

        self.assertTrue(any(ev.code == CRY_EVENT for ev in state.events))

        # Replacement shield applies this turn to creatures only, and expires next turn.
        self.assertTrue(should_exile_dying_creature(sink, bf_creature, turn_sequence=4))
        self.assertFalse(should_exile_dying_creature(sink, bf_noncreature, turn_sequence=4))
        self.assertFalse(should_exile_dying_creature(sink, bf_creature, turn_sequence=5))
        replaced = apply_cry_of_the_carnarium_die_replacement(sink, bf_creature, turn_sequence=4)
        self.assertTrue(replaced)
        self.assertEqual(bf_creature.zone, "exile")
        self.assertTrue(any(ev.code == CRY_EXILE_REPLACED_EVENT for ev in state.events))

    def test_test_of_talents_counter_exile_shuffle_and_hand_draw_p2_sb_295(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=2)
        sink = _FakeSink(state, self.db, seed=7)

        tot_card = _add_card(
            state,
            object_id="200",
            ref="obj_tot",
            oracle_id=TEST_OID,
            printed_name="Test of Talents",
            zone="stack",
            owner="p1",
        )
        bolt_stack = _add_card(
            state,
            object_id="201",
            ref="obj_bolt_stack",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Lightning Bolt",
            zone="stack",
            owner="p2",
            annotations={"type_line": "Instant"},
        )
        bolt_hand = _add_card(
            state,
            object_id="202",
            ref="obj_bolt_hand",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Lightning Bolt",
            zone="hand",
            owner="p2",
            annotations={"type_line": "Instant"},
        )
        bolt_gy = _add_card(
            state,
            object_id="203",
            ref="obj_bolt_gy",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Lightning Bolt",
            zone="graveyard",
            owner="p2",
            annotations={"type_line": "Instant"},
        )
        bolt_lib = _add_card(
            state,
            object_id="204",
            ref="obj_bolt_lib",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Lightning Bolt",
            zone="library",
            owner="p2",
            annotations={"type_line": "Instant"},
        )
        for idx in range(5):
            _add_card(
                state,
                object_id=f"21{idx}",
                ref=f"obj_filler_{idx}",
                oracle_id=f"00000000-0000-0000-0000-00000000002{idx}",
                printed_name=f"Mountain {idx}",
                zone="library",
                owner="p2",
                annotations={"type_line": "Basic Land — Mountain"},
            )

        bolt_item = StackItem(
            ref=bolt_stack.ref,
            stack_id="201",
            label="Lightning Bolt",
            kind="spell",
            controller="p2",
            source_object_id=bolt_stack.object_id,
            context={"effects": []},
        )
        tot_item = StackItem(
            ref=tot_card.ref,
            stack_id="200",
            label=tot_card.printed_name,
            kind="spell",
            controller="p1",
            source_object_id=tot_card.object_id,
            context={"effects": [{"op": TEST_OP}]},
        )
        state.stack = [bolt_item, tot_item]

        _, bound = _bind_original_occurrence_result(sink, tot_item, {"op": TEST_OP})
        target_handler = self.registry.handler_for_operation(TEST_OP)
        prep = target_handler.prepare(sink, tot_item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (bolt_stack.ref,))

        with self.assertRaises(SemanticChoiceError):
            target_handler.complete(sink, tot_item, bound, {"target_ref": "obj_not_a_spell"})

        comp = target_handler.complete(sink, tot_item, bound, {"target_ref": bolt_stack.ref})
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(len(comp.prepend_effects), 1)
        execute_creation_intent(sink, comp.intents[0])

        self.assertNotIn(bolt_item, state.stack)
        self.assertEqual(bolt_stack.zone, "graveyard")
        self.assertTrue(any(ev.code == TEST_COUNTER_EVENT for ev in state.events))

        exile_effect = comp.prepend_effects[0]
        exile_handler = self.registry.handler_for_operation(TEST_EXILE_OP)
        exile_prep = exile_handler.prepare(sink, tot_item, exile_effect)
        self.assertIsNotNone(exile_prep.request)
        self.assertEqual(
            set(exile_prep.request.choice.legal_refs),
            {bolt_stack.ref, bolt_hand.ref, bolt_gy.ref, bolt_lib.ref},
        )

        with self.assertRaises(SemanticChoiceError):
            exile_handler.complete(sink, tot_item, exile_effect, {"selected_refs": ["obj_filler_0"]})

        exile_comp = exile_handler.complete(
            sink,
            tot_item,
            exile_effect,
            {"selected_refs": [bolt_hand.ref, bolt_gy.ref, bolt_lib.ref]},
        )
        hand_before_draw = len(state.players["p2"].zones["hand"])
        res = execute_creation_intent(sink, exile_comp.intents[0])

        self.assertEqual(bolt_hand.zone, "exile")
        self.assertEqual(bolt_gy.zone, "exile")
        self.assertEqual(bolt_lib.zone, "exile")
        # Countered copy was not selected, so it stays in graveyard.
        self.assertEqual(bolt_stack.zone, "graveyard")
        # Only 1 card was exiled from hand -> draw exactly 1 card.
        self.assertEqual(res["drawn_count"], 1)
        self.assertTrue(res["shuffled"])
        self.assertEqual(len(state.players["p2"].zones["hand"]), hand_before_draw)
        self.assertTrue(any(ev.code == TEST_EVENT for ev in state.events))

    def test_test_of_talents_no_targets_and_no_matches_p2_sb_295(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=1)
        sink = _FakeSink(state, self.db, seed=9)
        tot_card = _add_card(
            state,
            object_id="300",
            ref="obj_tot_empty",
            oracle_id=TEST_OID,
            printed_name="Test of Talents",
            zone="stack",
            owner="p1",
        )
        tot_item = StackItem(
            ref=tot_card.ref,
            stack_id="300",
            label=tot_card.printed_name,
            kind="spell",
            controller="p1",
            source_object_id=tot_card.object_id,
            context={"effects": [{"op": TEST_OP}]},
        )
        state.stack = [tot_item]

        target_handler = self.registry.handler_for_operation(TEST_OP)
        prep = target_handler.prepare(sink, tot_item, {"op": TEST_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "no_legal_instant_or_sorcery_spell_target")

        exile_handler = self.registry.handler_for_operation(TEST_EXILE_OP)
        exile_prep = exile_handler.prepare(
            sink,
            tot_item,
            {
                "op": TEST_EXILE_OP,
                "controller": "p1",
                "target_player": "p2",
                "target_name": "Nonexistent Spell",
            },
        )
        self.assertIsNone(exile_prep.request)
        self.assertEqual(exile_prep.auto_continue.reason, "no_matching_cards_to_exile")
        res = execute_creation_intent(sink, exile_prep.preparation_intents[0])
        self.assertEqual(res["drawn_count"], 0)
        self.assertTrue(res["shuffled"])


if __name__ == "__main__":
    unittest.main()
