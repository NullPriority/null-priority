"""Unit tests for P2 Batch 6 ``p2-sb-256`` (``p2-b6-16``).

Cards covered:
1. Curator of Sun's Creation (0e636c98-67c7-4f02-b909-5d43e276fa41)
2. Deepfathom Echo (0c0d6c7e-a7cc-49e0-bf84-3fc33dd10b90)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.general_effects_curator_deepfathom_runtime import (
    CURATOR_CAPABILITY,
    CURATOR_DECISION_CAST,
    CURATOR_DECISION_HAND,
    CURATOR_OP,
    CURATOR_TRIGGER_STATS_KEY,
    DEEPFATHOM_CAPABILITY,
    DEEPFATHOM_COPY_ANNOTATION,
    DEEPFATHOM_COPY_OP,
    DEEPFATHOM_COPY_STATS_KEY,
    DEEPFATHOM_DECLINE,
    DEEPFATHOM_EXPLORE_OP,
    DEEPFATHOM_PLACEMENT_GRAVEYARD,
    DEEPFATHOM_PLACEMENT_HAND,
    DEEPFATHOM_PLACEMENT_NONE,
    DEEPFATHOM_PLACEMENT_TOP,
    CuratorDiscoverAgainIntent,
    DeepfathomEchoCopyIntent,
    DeepfathomEchoExploreIntent,
    P2_B6_16_INTENT_TYPES,
    P2_B6_16_OPS,
    bind_p2_b6_16_effect,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_stack_item

CURATOR_ORACLE_ID = "0e636c98-67c7-4f02-b909-5d43e276fa41"
DEEPFATHOM_ORACLE_ID = "0c0d6c7e-a7cc-49e0-bf84-3fc33dd10b90"
SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_16.json"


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
                phase="combat",
                step="beginning_of_combat",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )
        self._next_event_id += 1


def _make_state(turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for z in ("library", "hand", "battlefield", "graveyard", "exile", "stack", "command"):
            p.zones.setdefault(z, [])
    state = GameState(
        game_id="test_p2_sb_256",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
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
    name: str,
    zone: str,
    owner: str = "p1",
    controller: str = "p1",
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str = "stack_1",
    label: str = "trigger",
    controller: str = "p1",
    source_object_id: str = "obj_src",
    context: dict | None = None,
) -> StackItem:
    return make_stack_item(
        ref=ref,
        stack_id="1",
        label=label,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context=dict(context or {}),
    )


class TestP2Sb256(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registration_p2_sb_256(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            set(by_name),
            {"Curator of Sun's Creation", "Deepfathom Echo"},
        )
        curator_rec = self.db.by_oracle_id(CURATOR_ORACLE_ID)
        deepfathom_rec = self.db.by_oracle_id(DEEPFATHOM_ORACLE_ID)
        self.assertIsNotNone(curator_rec)
        self.assertIsNotNone(deepfathom_rec)
        self.assertEqual(
            by_name["Curator of Sun's Creation"]["nodes"][0]["match"]["exact_material"],
            curator_rec.oracle_text,
        )
        expected_deepfathom = deepfathom_rec.oracle_text.split(" (")[0]
        self.assertEqual(
            by_name["Deepfathom Echo"]["nodes"][0]["match"]["exact_material"],
            expected_deepfathom,
        )
        for op in P2_B6_16_OPS:
            self.assertIn(op, self.registry.operations)
        for intent_cls in P2_B6_16_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertEqual(
            self.registry.handler_for_operation(CURATOR_OP).capability,
            CURATOR_CAPABILITY,
        )
        self.assertEqual(
            self.registry.handler_for_operation(DEEPFATHOM_EXPLORE_OP).capability,
            DEEPFATHOM_CAPABILITY,
        )
        self.assertEqual(
            self.registry.handler_for_operation(DEEPFATHOM_COPY_OP).capability,
            DEEPFATHOM_CAPABILITY,
        )

    def test_curator_discovers_again_cast_and_once_per_turn_p2_sb_256(self) -> None:
        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="obj_curator",
            ref="curator_1",
            oracle_id=CURATOR_ORACLE_ID,
            name="Curator of Sun's Creation",
            zone="battlefield",
            annotations={"type_line": "Creature — Human Artificer"},
        )
        # Bottom to top: hit (MV 2 nonland), land (skipped), high MV (skipped)
        _add_card(
            state,
            object_id="obj_hit",
            ref="hit_1",
            oracle_id=CURATOR_ORACLE_ID,
            name="Cheap Spell",
            zone="library",
            annotations={"type_line": "Sorcery", "mana_value": 2},
        )
        _add_card(
            state,
            object_id="obj_land",
            ref="land_1",
            oracle_id=CURATOR_ORACLE_ID,
            name="Mountain",
            zone="library",
            annotations={"type_line": "Basic Land — Mountain", "mana_value": 0},
        )
        _add_card(
            state,
            object_id="obj_big",
            ref="big_1",
            oracle_id=CURATOR_ORACLE_ID,
            name="Big Spell",
            zone="library",
            annotations={"type_line": "Creature — Dragon", "mana_value": 6},
        )

        item = _make_stack_item(
            source_object_id="obj_curator",
            context={"discover_value": 3},
        )
        bound = bind_p2_b6_16_effect(sink, item, {"op": CURATOR_OP, "player": "p1"})
        self.assertEqual(bound["discover_value"], 3)

        handler = self.registry.handler_for_operation(CURATOR_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["hit_ref"], "hit_1")
        comp = handler.complete(sink, item, prep.continuation_effect, {"discover_decision": CURATOR_DECISION_CAST})
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["skipped"])
        self.assertEqual(details["decision"], CURATOR_DECISION_CAST)
        self.assertEqual(state.cards["obj_hit"].zone, "stack")
        self.assertEqual(state.cards["obj_land"].zone, "library")
        self.assertEqual(state.cards["obj_big"].zone, "library")
        self.assertEqual(len(state.players["p1"].stats[CURATOR_TRIGGER_STATS_KEY]), 1)

        # Second attempt same turn is blocked by once-per-turn limit
        prep2 = handler.prepare(sink, item, bound)
        self.assertIsNone(prep2.request)
        self.assertEqual(prep2.auto_continue.reason, "once_per_turn_used")
        _, details2 = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details2["skipped"])
        self.assertEqual(details2["reason"], "already_triggered_this_turn")

    def test_curator_discovers_to_hand_next_turn_p2_sb_256(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="obj_curator",
            ref="curator_1",
            oracle_id=CURATOR_ORACLE_ID,
            name="Curator of Sun's Creation",
            zone="battlefield",
            annotations={"type_line": "Creature — Human Artificer"},
        )
        _add_card(
            state,
            object_id="obj_hit",
            ref="hit_hand",
            oracle_id=CURATOR_ORACLE_ID,
            name="Cheap Instant",
            zone="library",
            annotations={"type_line": "Instant", "mana_value": 1},
        )
        intent = CuratorDiscoverAgainIntent(
            controller="p1",
            source_ref="curator_1",
            source_key="obj_curator",
            discover_value=2,
            decision=CURATOR_DECISION_HAND,
            turn_sequence=4,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["decision"], CURATOR_DECISION_HAND)
        self.assertEqual(state.cards["obj_hit"].zone, "hand")

        # Next turn can trigger again
        intent_next = CuratorDiscoverAgainIntent(
            controller="p1",
            source_ref="curator_1",
            source_key="obj_curator",
            discover_value=2,
            decision=CURATOR_DECISION_HAND,
            turn_sequence=5,
        )
        _, details_next = execute_creation_intent(sink, intent_next)
        self.assertFalse(details_next["skipped"])

    def test_deepfathom_explore_land_and_copy_p2_sb_256(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.db)
        echo = _add_card(
            state,
            object_id="obj_echo",
            ref="echo_1",
            oracle_id=DEEPFATHOM_ORACLE_ID,
            name="Deepfathom Echo",
            zone="battlefield",
            annotations={"type_line": "Creature — Merfolk Spirit", "power": "4", "toughness": "4"},
        )
        _add_card(
            state,
            object_id="obj_ally",
            ref="ally_1",
            oracle_id=CURATOR_ORACLE_ID,
            name="Curator of Sun's Creation",
            zone="battlefield",
            annotations={"type_line": "Creature — Human Artificer", "power": "3", "toughness": "3"},
        )
        _add_card(
            state,
            object_id="obj_land",
            ref="land_top",
            oracle_id=DEEPFATHOM_ORACLE_ID,
            name="Island",
            zone="library",
            annotations={"type_line": "Basic Land — Island"},
        )

        item = _make_stack_item(source_object_id="obj_echo")
        explore_handler = self.registry.handler_for_operation(DEEPFATHOM_EXPLORE_OP)
        bound = bind_p2_b6_16_effect(sink, item, {"op": DEEPFATHOM_EXPLORE_OP, "player": "p1"})
        prep = explore_handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "explored_land")
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)
        self.assertEqual(prep.auto_continue.prepend_effects[0]["op"], DEEPFATHOM_COPY_OP)

        _, exp_details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(exp_details["placement"], DEEPFATHOM_PLACEMENT_HAND)
        self.assertFalse(exp_details["counter_added"])
        self.assertEqual(state.cards["obj_land"].zone, "hand")

        copy_handler = self.registry.handler_for_operation(DEEPFATHOM_COPY_OP)
        copy_prep = copy_handler.prepare(sink, item, prep.auto_continue.prepend_effects[0])
        self.assertIsNotNone(copy_prep.request)
        self.assertIn("ally_1", copy_prep.request.choice.legal_values)
        self.assertIn(DEEPFATHOM_DECLINE, copy_prep.request.choice.legal_values)
        copy_comp = copy_handler.complete(sink, item, copy_prep.continuation_effect, {"copy_target_ref": "ally_1"})
        _, copy_details = execute_creation_intent(sink, copy_comp.intents[0])
        self.assertTrue(copy_details["copied"])
        self.assertEqual(copy_details["copied_name"], "Curator of Sun's Creation")
        self.assertEqual(echo.annotations[DEEPFATHOM_COPY_ANNOTATION]["copied_power"], "3")
        self.assertEqual(len(state.players["p1"].stats[DEEPFATHOM_COPY_STATS_KEY]), 1)

    def test_deepfathom_explore_nonland_graveyard_and_top_p2_sb_256(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.db)
        echo = _add_card(
            state,
            object_id="obj_echo",
            ref="echo_1",
            oracle_id=DEEPFATHOM_ORACLE_ID,
            name="Deepfathom Echo",
            zone="battlefield",
            annotations={"type_line": "Creature — Merfolk Spirit"},
        )
        _add_card(
            state,
            object_id="obj_nonland",
            ref="nonland_top",
            oracle_id=CURATOR_ORACLE_ID,
            name="Lightning Strike",
            zone="library",
            annotations={"type_line": "Instant"},
        )
        item = _make_stack_item(source_object_id="obj_echo")
        explore_handler = self.registry.handler_for_operation(DEEPFATHOM_EXPLORE_OP)
        bound = bind_p2_b6_16_effect(sink, item, {"op": DEEPFATHOM_EXPLORE_OP, "player": "p1"})
        prep = explore_handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = explore_handler.complete(sink, item, prep.continuation_effect, {"explore_placement": DEEPFATHOM_PLACEMENT_GRAVEYARD})
        self.assertEqual(comp.prepend_effects[0]["op"], DEEPFATHOM_COPY_OP)
        _, det = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(det["counter_added"])
        self.assertEqual(echo.counters["+1/+1"], 1)
        self.assertEqual(state.cards["obj_nonland"].zone, "graveyard")

        # Test top placement leaves card on top and adds another counter
        _add_card(
            state,
            object_id="obj_nonland2",
            ref="nonland_top2",
            oracle_id=CURATOR_ORACLE_ID,
            name="Shock",
            zone="library",
            annotations={"type_line": "Instant"},
        )
        top_intent = DeepfathomEchoExploreIntent(
            controller="p1",
            source_ref="echo_1",
            source_object_id="obj_echo",
            placement=DEEPFATHOM_PLACEMENT_TOP,
            turn_sequence=2,
        )
        _, det2 = execute_creation_intent(sink, top_intent)
        self.assertTrue(det2["counter_added"])
        self.assertEqual(echo.counters["+1/+1"], 2)
        self.assertEqual(state.cards["obj_nonland2"].zone, "library")
        self.assertEqual(state.players["p1"].zones["library"][-1], "obj_nonland2")

        # Empty library handling
        state.players["p1"].zones["library"].clear()
        empty_intent = DeepfathomEchoExploreIntent(
            controller="p1",
            source_ref="echo_1",
            source_object_id="obj_echo",
            placement=DEEPFATHOM_PLACEMENT_NONE,
            turn_sequence=2,
        )
        _, det_empty = execute_creation_intent(sink, empty_intent)
        self.assertEqual(det_empty["placement"], DEEPFATHOM_PLACEMENT_NONE)

    def test_deepfathom_copy_decline_and_no_other_creature_p2_sb_256(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="obj_echo",
            ref="echo_1",
            oracle_id=DEEPFATHOM_ORACLE_ID,
            name="Deepfathom Echo",
            zone="battlefield",
            annotations={"type_line": "Creature — Merfolk Spirit"},
        )
        item = _make_stack_item(source_object_id="obj_echo")
        copy_handler = self.registry.handler_for_operation(DEEPFATHOM_COPY_OP)
        bound = bind_p2_b6_16_effect(sink, item, {"op": DEEPFATHOM_COPY_OP, "player": "p1", "source_object_id": "obj_echo"})
        prep_none = copy_handler.prepare(sink, item, bound)
        self.assertIsNone(prep_none.request)
        self.assertEqual(prep_none.auto_continue.reason, "no_other_controlled_creature")

        decline_intent = DeepfathomEchoCopyIntent(
            controller="p1",
            source_ref="echo_1",
            source_object_id="obj_echo",
            copy_target_ref=DEEPFATHOM_DECLINE,
            turn_sequence=2,
        )
        _, det = execute_creation_intent(sink, decline_intent)
        self.assertTrue(det["declined"])
        self.assertFalse(det["copied"])


if __name__ == "__main__":
    unittest.main()
