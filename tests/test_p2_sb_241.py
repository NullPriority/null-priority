"""Unit tests for P2 Stage B batch ``p2-sb-241`` (bundle ``p2-b6-01``).

Covers:
1. Slimy Piper (``be0c9947-3e7c-4b53-b87c-ff16ffd668ea``)
2. Battlefield Scavenger (``f88b0634-144a-4a33-a369-62df8edf05fe``)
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
from quorune.semantic_runtime.combat_triggers_slimy_battlefield_runtime import (
    BATTLEFIELD_SCAVENGER_EXERT_EVENT,
    BATTLEFIELD_SCAVENGER_EXERT_OP,
    BATTLEFIELD_SCAVENGER_LOOT_EVENT,
    BATTLEFIELD_SCAVENGER_LOOT_OP,
    BATTLEFIELD_SCAVENGER_NAME,
    BATTLEFIELD_SCAVENGER_ORACLE_ID,
    P2_B6_01_INTENT_TYPES,
    SLIMY_PIPER_EVENT,
    SLIMY_PIPER_NAME,
    SLIMY_PIPER_OP,
    SLIMY_PIPER_ORACLE_ID,
    bind_p2_b6_01_effect,
    count_controlled_creatures,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_01.json"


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
) -> CardInstance:
    return CardInstance(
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
        zone_list = players[card.owner if card.zone != "battlefield" else card.controller].zones.setdefault(
            card.zone, []
        )
        if card.zone != "library" and card.object_id not in zone_list:
            zone_list.append(card.object_id)
    if p1_library is not None:
        players["p1"].zones["library"] = list(p1_library)
    return GameState(
        game_id="test_p2_sb_241",
        config=GameConfig(seed=241),
        cards=card_map,
        deck_names={"p1": "deck1", "p2": "deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        players=players,
        turn_order=["p1", "p2"],
        active_player="p1",
        phase="combat",
        step="declare_attackers",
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


class TestP2Sb241(unittest.TestCase):
    def test_registry_and_wire_spec_p2_sb_241(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            SLIMY_PIPER_OP,
            BATTLEFIELD_SCAVENGER_EXERT_OP,
            BATTLEFIELD_SCAVENGER_LOOT_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B6_01_INTENT_TYPES:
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
        self.assertIn(SLIMY_PIPER_NAME, matched_names)
        self.assertIn(BATTLEFIELD_SCAVENGER_NAME, matched_names)

    def test_stack_effect_binding_p2_sb_241(self) -> None:
        scavenger = _make_card(
            "1",
            "scavenger_ref",
            BATTLEFIELD_SCAVENGER_ORACLE_ID,
            BATTLEFIELD_SCAVENGER_NAME,
            type_line="Creature — Jackal Rogue",
        )
        state = _make_state([scavenger])
        sink = _Sink(state)
        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=BATTLEFIELD_SCAVENGER_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id="1",
            card_object_id=None,
            context={
                "effects": [{"op": BATTLEFIELD_SCAVENGER_LOOT_OP, "p2_b6_01_version": 1}],
                "discard_ref": "hand_card_ref",
            },
        )
        bound = bind_p2_b6_01_effect(
            sink, item, {"op": BATTLEFIELD_SCAVENGER_LOOT_OP, "p2_b6_01_version": 1}
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "scavenger_ref")
        self.assertEqual(bound["discard_ref"], "hand_card_ref")

    def test_slimy_piper_under_four_creatures_p2_sb_241(self) -> None:
        piper = _make_card(
            "1",
            "piper_ref",
            SLIMY_PIPER_ORACLE_ID,
            SLIMY_PIPER_NAME,
            type_line="Creature — Fungus Bard",
        )
        ally1 = _make_card("2", "ally_1", "oid-a1", "Bear One")
        ally2 = _make_card("3", "ally_2", "oid-a2", "Bear Two")
        opp = _make_card("4", "opp_1", "oid-o1", "Opponent Bear", owner="p2", controller="p2")
        state = _make_state([piper, ally1, ally2, opp])
        sink = _Sink(state)
        self.assertEqual(count_controlled_creatures(sink, "p1"), 3)

        handler = default_semantic_choice_registry().handler_for_operation(SLIMY_PIPER_OP)
        prep = handler.prepare(
            {"op": SLIMY_PIPER_OP, "p2_b6_01_version": 1, "_actor": "p1", "_source_ref": "piper_ref"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(piper.annotations.get("power_mod"), 1)
        self.assertEqual(piper.annotations.get("toughness_mod"), 1)
        self.assertNotIn("indestructible", piper.annotations.get("temporary_keywords", []))
        self.assertTrue(any(code == SLIMY_PIPER_EVENT for _, code, _, _ in sink.logged))

    def test_slimy_piper_four_or_more_creatures_p2_sb_241(self) -> None:
        piper = _make_card(
            "1",
            "piper_ref",
            SLIMY_PIPER_ORACLE_ID,
            SLIMY_PIPER_NAME,
            type_line="Creature — Fungus Bard",
        )
        ally1 = _make_card("2", "ally_1", "oid-a1", "Bear One")
        ally2 = _make_card("3", "ally_2", "oid-a2", "Bear Two")
        ally3 = _make_card("4", "ally_3", "oid-a3", "Bear Three")
        state = _make_state([piper, ally1, ally2, ally3])
        sink = _Sink(state)
        self.assertEqual(count_controlled_creatures(sink, "p1"), 4)

        handler = default_semantic_choice_registry().handler_for_operation(SLIMY_PIPER_OP)
        prep = handler.prepare(
            {"op": SLIMY_PIPER_OP, "p2_b6_01_version": 1, "_actor": "p1", "_source_ref": "piper_ref"},
            sink,
        )
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(piper.annotations.get("power_mod"), 2)
        self.assertEqual(piper.annotations.get("toughness_mod"), 2)
        self.assertIn("indestructible", piper.annotations.get("temporary_keywords", []))
        logged = [d for _, code, _, d in sink.logged if code == SLIMY_PIPER_EVENT]
        self.assertEqual(len(logged), 1)
        self.assertTrue(logged[0]["gains_indestructible"])

    def test_slimy_piper_left_battlefield_fizzles_p2_sb_241(self) -> None:
        piper = _make_card(
            "1",
            "piper_ref",
            SLIMY_PIPER_ORACLE_ID,
            SLIMY_PIPER_NAME,
            zone="graveyard",
            type_line="Creature — Fungus Bard",
        )
        state = _make_state([piper])
        sink = _Sink(state)
        handler = default_semantic_choice_registry().handler_for_operation(SLIMY_PIPER_OP)
        prep = handler.prepare(
            {"op": SLIMY_PIPER_OP, "p2_b6_01_version": 1, "_actor": "p1", "_source_ref": "piper_ref"},
            sink,
        )
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        self.assertNotIn("power_mod", piper.annotations)
        logged = [d for _, code, _, d in sink.logged if code == SLIMY_PIPER_EVENT]
        self.assertEqual(len(logged), 1)
        self.assertFalse(logged[0]["applied"])

    def test_battlefield_scavenger_exert_and_decline_p2_sb_241(self) -> None:
        scavenger = _make_card(
            "1",
            "scavenger_ref",
            BATTLEFIELD_SCAVENGER_ORACLE_ID,
            BATTLEFIELD_SCAVENGER_NAME,
            type_line="Creature — Jackal Rogue",
        )
        state = _make_state([scavenger])
        sink = _Sink(state)
        handler = default_semantic_choice_registry().handler_for_operation(
            BATTLEFIELD_SCAVENGER_EXERT_OP
        )
        eff = {
            "op": BATTLEFIELD_SCAVENGER_EXERT_OP,
            "p2_b6_01_version": 1,
            "_actor": "p1",
            "_source_ref": "scavenger_ref",
        }
        prep = handler.prepare(eff, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"exert_decision": "exert"}, sink)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(scavenger.annotations.get("exerted_by"), "p1")
        self.assertEqual(scavenger.annotations.get("skip_next_untap_of"), "p1")

        # Decline path
        comp_decline = handler.complete(
            prep.continuation_effect, {"exert_decision": "decline"}, sink
        )
        for intent in comp_decline.intents:
            execute_creation_intent(sink, intent)
        events = [d for _, code, _, d in sink.logged if code == BATTLEFIELD_SCAVENGER_EXERT_EVENT]
        self.assertEqual(len(events), 2)
        self.assertTrue(events[0]["exerted"])
        self.assertFalse(events[1]["exerted"])

    def test_battlefield_scavenger_loot_discard_draws_p2_sb_241(self) -> None:
        scavenger = _make_card(
            "1",
            "scavenger_ref",
            BATTLEFIELD_SCAVENGER_ORACLE_ID,
            BATTLEFIELD_SCAVENGER_NAME,
            type_line="Creature — Jackal Rogue",
        )
        hand_card = _make_card("2", "hand_ref", "oid-h1", "Mountain", zone="hand")
        lib_card = _make_card("3", "lib_ref", "oid-l1", "Forest", zone="library")
        state = _make_state([scavenger, hand_card, lib_card], p1_library=["3"])
        sink = _Sink(state)

        handler = default_semantic_choice_registry().handler_for_operation(
            BATTLEFIELD_SCAVENGER_LOOT_OP
        )
        eff = {
            "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
            "p2_b6_01_version": 1,
            "_actor": "p1",
            "_source_ref": "scavenger_ref",
        }
        prep = handler.prepare(eff, sink)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"discard_ref": "not_in_hand"}, sink)

        comp = handler.complete(prep.continuation_effect, {"discard_ref": "hand_ref"}, sink)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(hand_card.zone, "graveyard")
        self.assertEqual(lib_card.zone, "hand")
        events = [d for _, code, _, d in sink.logged if code == BATTLEFIELD_SCAVENGER_LOOT_EVENT]
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["discarded"])
        self.assertEqual(events[0]["discarded_ref"], "hand_ref")
        self.assertTrue(events[0]["drawn"])
        self.assertEqual(events[0]["drawn_ref"], "lib_ref")

    def test_battlefield_scavenger_loot_decline_and_empty_hand_p2_sb_241(self) -> None:
        scavenger = _make_card(
            "1",
            "scavenger_ref",
            BATTLEFIELD_SCAVENGER_ORACLE_ID,
            BATTLEFIELD_SCAVENGER_NAME,
            type_line="Creature — Jackal Rogue",
        )
        lib_card = _make_card("3", "lib_ref", "oid-l1", "Forest", zone="library")
        state = _make_state([scavenger, lib_card], p1_library=["3"])
        sink = _Sink(state)

        handler = default_semantic_choice_registry().handler_for_operation(
            BATTLEFIELD_SCAVENGER_LOOT_OP
        )
        prep = handler.prepare(
            {
                "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                "p2_b6_01_version": 1,
                "_actor": "p1",
                "_source_ref": "scavenger_ref",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "empty_hand")
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(lib_card.zone, "library")
        events = [d for _, code, _, d in sink.logged if code == BATTLEFIELD_SCAVENGER_LOOT_EVENT]
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["discarded"])
        self.assertFalse(events[0]["drawn"])


if __name__ == "__main__":
    unittest.main()
