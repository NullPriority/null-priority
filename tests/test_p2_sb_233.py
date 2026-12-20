"""Unit tests for P2 Stage B batch ``p2-sb-233`` (bundle ``p2-b5-53``).

Covers:
1. Bison Whistle (``47e77918-13ec-47ce-9256-5a3b5bf8d315``)
2. Chong and Lily, Nomads (``faffc9fb-32b3-4015-8c3f-e6b45002c050``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_08_runtime import (
    BISON_WHISTLE_DEST_BATTLEFIELD,
    BISON_WHISTLE_DEST_DECLINE,
    BISON_WHISTLE_DEST_GRAVEYARD,
    BISON_WHISTLE_DEST_HAND,
    BISON_WHISTLE_EVENT,
    BISON_WHISTLE_NAME,
    BISON_WHISTLE_OP,
    BISON_WHISTLE_ORACLE_ID,
    CHONG_AND_LILY_EVENT,
    CHONG_AND_LILY_LORE_EVENT,
    CHONG_AND_LILY_MODE_LORE,
    CHONG_AND_LILY_MODE_PUMP,
    CHONG_AND_LILY_NAME,
    CHONG_AND_LILY_OP,
    CHONG_AND_LILY_ORACLE_ID,
    CHONG_AND_LILY_SAGA_TARGETS_OP,
    P2_B5_53_INTENT_TYPES,
    bards_attacked_this_event,
    bind_p2_b5_53_effect,
    bison_whistle_legal_destinations,
    bison_whistle_top_card,
    legal_chong_and_lily_sagas,
    total_lore_counters_among_sagas,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_53.json"


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    *,
    zone: str = "battlefield",
    owner: str = "p1",
    controller: str = "p1",
    type_line: str = "Creature — Human",
    counters: dict[str, int] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=controller,
    )
    if counters is not None:
        card.counters = dict(counters)
    return card


def _make_state(
    cards: list[CardInstance],
    *,
    p1_library: list[str] | None = None,
) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        zone_list = players[card.controller].zones.setdefault(card.zone, [])
        if card.zone != "library" and card.object_id not in zone_list:
            zone_list.append(card.object_id)
    if p1_library is not None:
        players["p1"].zones["library"] = list(p1_library)
    return GameState(
        game_id="test_p2_sb_233",
        config=GameConfig(seed=233),
        cards=card_map,
        deck_names={"p1": "deck1", "p2": "deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        players=players,
        turn_order=["p1", "p2"],
        active_player="p1",
        phase="main1",
        step="main1",
        current_turn=None,
        last_normal_turn_player=None,
    )


class _Sink:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.actor = "p1"
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


class TestP2Sb233(unittest.TestCase):
    def test_registry_and_wire_spec_p2_sb_233(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (BISON_WHISTLE_OP, CHONG_AND_LILY_OP, CHONG_AND_LILY_SAGA_TARGETS_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_53_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        raw = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
        handlers = load_p2_wire_spec_handlers(SPEC_PATH.parent)
        matched_names = set()
        for h in handlers:
            matched_names.update(h.face_names)
        self.assertIn(BISON_WHISTLE_NAME, matched_names)
        self.assertIn(CHONG_AND_LILY_NAME, matched_names)

    def test_stack_effect_binding_p2_sb_233(self) -> None:
        whistle = _make_card("1", "whistle_ref", BISON_WHISTLE_ORACLE_ID, BISON_WHISTLE_NAME, type_line="Artifact")
        state = _make_state([whistle])
        sink = _Sink(state)
        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=BISON_WHISTLE_NAME,
            kind="activated_ability",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": BISON_WHISTLE_OP, "p2_b5_53_version": 1}], "destination": "hand"},
        )
        bound = bind_p2_b5_53_effect(sink, item, {"op": BISON_WHISTLE_OP, "p2_b5_53_version": 1})
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "whistle_ref")
        self.assertEqual(bound["destination"], "hand")

    def test_bison_whistle_empty_library_p2_sb_233(self) -> None:
        whistle = _make_card("1", "whistle_ref", BISON_WHISTLE_ORACLE_ID, BISON_WHISTLE_NAME, type_line="Artifact")
        state = _make_state([whistle], p1_library=[])
        sink = _Sink(state)
        handler = default_semantic_choice_registry().handler_for_operation(BISON_WHISTLE_OP)
        prep = handler.prepare(
            {"op": BISON_WHISTLE_OP, "p2_b5_53_version": 1, "_actor": "p1", "_source_ref": "whistle_ref"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "empty_library")
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        self.assertTrue(any(code == BISON_WHISTLE_EVENT for _, code, _, _ in sink.logged))

    def test_bison_whistle_bison_creature_hidden_info_and_destinations_p2_sb_233(self) -> None:
        whistle = _make_card("1", "whistle_ref", BISON_WHISTLE_ORACLE_ID, BISON_WHISTLE_NAME, type_line="Artifact")
        bison = _make_card(
            "2",
            "bison_ref",
            "00000000-0000-0000-0000-000000000001",
            "Appa, Sky Bison",
            zone="library",
            type_line="Creature — Bison",
        )
        state = _make_state([whistle, bison], p1_library=["2"])
        sink = _Sink(state)
        self.assertIs(bison_whistle_top_card(sink, "p1"), bison)
        self.assertEqual(
            bison_whistle_legal_destinations(sink, bison),
            (BISON_WHISTLE_DEST_BATTLEFIELD, BISON_WHISTLE_DEST_HAND, BISON_WHISTLE_DEST_DECLINE),
        )

        handler = default_semantic_choice_registry().handler_for_operation(BISON_WHISTLE_OP)
        effect = {"op": BISON_WHISTLE_OP, "p2_b5_53_version": 1, "_actor": "p1", "_source_ref": "whistle_ref"}
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        # Hidden info must not leak in public_context.
        self.assertNotIn("top_card_ref", prep.request.public_context)
        self.assertNotIn("bison_ref", str(prep.request.public_context))

        comp = handler.complete(prep.continuation_effect, {"destination": BISON_WHISTLE_DEST_BATTLEFIELD}, sink)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(bison.zone, "battlefield")
        self.assertEqual(bison.controller, "p1")
        self.assertNotIn("2", state.players["p1"].zones["library"])

    def test_bison_whistle_non_bison_creature_hand_and_reject_bf_p2_sb_233(self) -> None:
        whistle = _make_card("1", "whistle_ref", BISON_WHISTLE_ORACLE_ID, BISON_WHISTLE_NAME, type_line="Artifact")
        bear = _make_card(
            "2",
            "bear_ref",
            "00000000-0000-0000-0000-000000000002",
            "Grizzly Bears",
            zone="library",
            type_line="Creature — Bear",
        )
        state = _make_state([whistle, bear], p1_library=["2"])
        sink = _Sink(state)
        handler = default_semantic_choice_registry().handler_for_operation(BISON_WHISTLE_OP)
        effect = {"op": BISON_WHISTLE_OP, "p2_b5_53_version": 1, "_actor": "p1", "_source_ref": "whistle_ref"}

        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"destination": BISON_WHISTLE_DEST_BATTLEFIELD}, sink)

        comp = handler.complete(effect, {"destination": BISON_WHISTLE_DEST_HAND}, sink)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(bear.zone, "hand")
        event_details = [d for _, code, _, d in sink.logged if code == BISON_WHISTLE_EVENT][-1]
        self.assertTrue(event_details["revealed"])
        self.assertEqual(event_details["destination"], BISON_WHISTLE_DEST_HAND)

    def test_bison_whistle_non_creature_graveyard_and_bison_kindred_p2_sb_233(self) -> None:
        whistle = _make_card("1", "whistle_ref", BISON_WHISTLE_ORACLE_ID, BISON_WHISTLE_NAME, type_line="Artifact")
        spell = _make_card(
            "2",
            "spell_ref",
            "00000000-0000-0000-0000-000000000003",
            "Lightning Bolt",
            zone="library",
            type_line="Instant",
        )
        kindred = _make_card(
            "3",
            "kindred_ref",
            "00000000-0000-0000-0000-000000000004",
            "Bison Stampede",
            zone="library",
            type_line="Kindred Enchantment — Bison",
        )
        state = _make_state([whistle, spell, kindred], p1_library=["3", "2"])
        sink = _Sink(state)
        self.assertEqual(
            bison_whistle_legal_destinations(sink, spell),
            (BISON_WHISTLE_DEST_GRAVEYARD, BISON_WHISTLE_DEST_DECLINE),
        )
        self.assertEqual(
            bison_whistle_legal_destinations(sink, kindred),
            (BISON_WHISTLE_DEST_BATTLEFIELD, BISON_WHISTLE_DEST_GRAVEYARD, BISON_WHISTLE_DEST_DECLINE),
        )

        handler = default_semantic_choice_registry().handler_for_operation(BISON_WHISTLE_OP)
        effect = {"op": BISON_WHISTLE_OP, "p2_b5_53_version": 1, "_actor": "p1", "_source_ref": "whistle_ref"}
        comp = handler.complete(effect, {"destination": BISON_WHISTLE_DEST_GRAVEYARD}, sink)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(spell.zone, "graveyard")
        self.assertEqual(state.players["p1"].zones["library"], ["3"])

    def test_chong_and_lily_lore_mode_and_bard_helper_p2_sb_233(self) -> None:
        chong = _make_card(
            "1",
            "chong_ref",
            CHONG_AND_LILY_ORACLE_ID,
            CHONG_AND_LILY_NAME,
            type_line="Legendary Creature — Human Bard Ally",
        )
        saga_a = _make_card(
            "2",
            "saga_a_ref",
            "00000000-0000-0000-0000-000000000010",
            "Saga A",
            type_line="Enchantment — Saga",
            counters={"lore": 1},
        )
        saga_b = _make_card(
            "3",
            "saga_b_ref",
            "00000000-0000-0000-0000-000000000011",
            "Saga B",
            type_line="Enchantment — Saga",
            counters={},
        )
        opp_saga = _make_card(
            "4",
            "opp_saga_ref",
            "00000000-0000-0000-0000-000000000012",
            "Opp Saga",
            owner="p2",
            controller="p2",
            type_line="Enchantment — Saga",
            counters={"lore": 5},
        )
        state = _make_state([chong, saga_a, saga_b, opp_saga])
        sink = _Sink(state)

        self.assertTrue(bards_attacked_this_event(sink, "p1", ["chong_ref"]))
        self.assertFalse(bards_attacked_this_event(sink, "p1", ["saga_a_ref"]))
        self.assertEqual(legal_chong_and_lily_sagas(sink, "p1"), ("saga_a_ref", "saga_b_ref"))

        reg = default_semantic_choice_registry()
        mode_handler = reg.handler_for_operation(CHONG_AND_LILY_OP)
        saga_handler = reg.handler_for_operation(CHONG_AND_LILY_SAGA_TARGETS_OP)
        effect = {"op": CHONG_AND_LILY_OP, "p2_b5_53_version": 1, "_actor": "p1", "_source_ref": "chong_ref"}

        prep = mode_handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        comp = mode_handler.complete(prep.continuation_effect, {"mode": CHONG_AND_LILY_MODE_LORE}, sink)
        self.assertEqual(len(comp.prepend_effects), 1)
        followup = comp.prepend_effects[0]

        with self.assertRaises(SemanticChoiceError):
            saga_handler.complete(followup, {"saga_refs": ["opp_saga_ref"]}, sink)

        saga_comp = saga_handler.complete(followup, {"saga_refs": ["saga_a_ref", "saga_b_ref"]}, sink)
        for intent in saga_comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(saga_a.counters["lore"], 2)
        self.assertEqual(saga_b.counters["lore"], 1)
        self.assertEqual(opp_saga.counters["lore"], 5)
        self.assertEqual(total_lore_counters_among_sagas(sink, "p1"), 3)
        lore_events = [d for _, code, _, d in sink.logged if code == CHONG_AND_LILY_LORE_EVENT]
        self.assertEqual(len(lore_events), 2)

    def test_chong_and_lily_pump_mode_p2_sb_233(self) -> None:
        chong = _make_card(
            "1",
            "chong_ref",
            CHONG_AND_LILY_ORACLE_ID,
            CHONG_AND_LILY_NAME,
            type_line="Legendary Creature — Human Bard Ally",
        )
        ally = _make_card(
            "2",
            "ally_ref",
            "00000000-0000-0000-0000-000000000020",
            "Nomad Ally",
            type_line="Creature — Human Ally",
        )
        opp_creature = _make_card(
            "3",
            "opp_creature_ref",
            "00000000-0000-0000-0000-000000000021",
            "Opp Bear",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
        )
        saga_a = _make_card(
            "4",
            "saga_a_ref",
            "00000000-0000-0000-0000-000000000010",
            "Saga A",
            type_line="Enchantment — Saga",
            counters={"lore": 2},
        )
        saga_b = _make_card(
            "5",
            "saga_b_ref",
            "00000000-0000-0000-0000-000000000011",
            "Saga B",
            type_line="Enchantment — Saga",
            counters={"lore": 1},
        )
        opp_saga = _make_card(
            "6",
            "opp_saga_ref",
            "00000000-0000-0000-0000-000000000012",
            "Opp Saga",
            owner="p2",
            controller="p2",
            type_line="Enchantment — Saga",
            counters={"lore": 4},
        )
        state = _make_state([chong, ally, opp_creature, saga_a, saga_b, opp_saga])
        sink = _Sink(state)
        mode_handler = default_semantic_choice_registry().handler_for_operation(CHONG_AND_LILY_OP)
        effect = {"op": CHONG_AND_LILY_OP, "p2_b5_53_version": 1, "_actor": "p1", "_source_ref": "chong_ref"}

        comp = mode_handler.complete(effect, {"mode": CHONG_AND_LILY_MODE_PUMP}, sink)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(chong.annotations["power_mod"], 3)
        self.assertEqual(ally.annotations["power_mod"], 3)
        self.assertNotIn("power_mod", opp_creature.annotations)
        self.assertTrue(any(code == CHONG_AND_LILY_EVENT for _, code, _, _ in sink.logged))


if __name__ == "__main__":
    unittest.main()
