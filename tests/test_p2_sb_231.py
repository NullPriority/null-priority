"""Unit tests for P2 Stage B batch ``p2-sb-231`` (``p2-b5-51``).

Covers:
1. Tale of Katara and Toph (``7c376ea9-d50a-4cc3-ae40-7bac3a926f20``)
2. Tale of Momo (``728157a3-fcd4-4295-85ff-1162dbb64f8a``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.config import GameConfig
from quorune.model import CardInstance, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b5_51_runtime import (
    KATARA_TOPH_NAME,
    KATARA_TOPH_OP,
    KATARA_TOPH_ORACLE_ID,
    P2_B5_51_OPS,
    TALE_OF_MOMO_COST_OP,
    TALE_OF_MOMO_NAME,
    TALE_OF_MOMO_OP,
    TALE_OF_MOMO_ORACLE_ID,
    TaleOfKataraAndTophIntent,
    TaleOfMomoCostReductionIntent,
    TaleOfMomoIntent,
    bind_p2_b5_51_effect,
    creature_has_katara_toph_trigger,
    creature_left_battlefield_this_turn,
    legal_tale_of_momo_candidates,
    record_creature_left_battlefield,
    tale_of_momo_cost_reduction,
    trigger_tale_of_katara_and_toph_on_tap,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_51.json"


def _make_state(
    *,
    active_player: str = "p1",
    turn_sequence: int = 1,
    seed: int = 231,
) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        p.stats = {}
    state = GameState(
        game_id="test-p2-sb-231",
        config=GameConfig(seed=seed),
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        players=players,
        turn_order=["p1", "p2"],
        active_player=active_player,
        turn_sequence=turn_sequence,
        phase="main1",
        step="main1",
        current_turn=None,
        last_normal_turn_player=None,
    )
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    if type_line:
        ann["type_line"] = type_line
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_sink(state: GameState) -> SimpleNamespace:
    return SimpleNamespace(state=state)


class TestP2Sb231(unittest.TestCase):
    def test_wire_spec_and_registrations_p2_sb_231(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {KATARA_TOPH_NAME, TALE_OF_MOMO_NAME})

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                exact = node["match"]["exact_material"]
                self.assertNotIn("(", exact)
                self.assertNotIn(")", exact)

        registry = default_semantic_choice_registry()
        for op in P2_B5_51_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        state = _make_state()
        item = StackItem(
            ref="stk-1",
            stack_id="1",
            label=TALE_OF_MOMO_NAME,
            kind="spell",
            controller="p1",
            source_object_id="10",
            context={"effects": [], "search_mode": "graveyard"},
        )
        _add_card(
            state,
            object_id="10",
            ref="momo-src",
            name=TALE_OF_MOMO_NAME,
            oracle_id=TALE_OF_MOMO_ORACLE_ID,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
        )
        raw = {
            "op": TALE_OF_MOMO_OP,
            "p2_b5_51_version": 1,
            "player": "$controller",
        }
        bound = bind_p2_b5_51_effect(_make_sink(state), item, raw)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "momo-src")
        self.assertEqual(bound["search_mode"], "graveyard")

        self.assertTrue(callable(_bind_original_occurrence_result))

    def test_katara_toph_grants_and_first_tap_own_turn_p2_sb_231(self) -> None:
        state = _make_state(active_player="p1", turn_sequence=1)
        sink = _make_sink(state)
        _add_card(
            state,
            object_id="1",
            ref="ench-1",
            name=KATARA_TOPH_NAME,
            oracle_id=KATARA_TOPH_ORACLE_ID,
            zone="battlefield",
            owner="p1",
            type_line="Enchantment",
        )
        c1 = _add_card(
            state,
            object_id="2",
            ref="ally-1",
            name="Test Ally",
            oracle_id="00000000-0000-0000-0000-000000000001",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Human Ally",
        )
        opp_c = _add_card(
            state,
            object_id="3",
            ref="opp-1",
            name="Opp Bear",
            oracle_id="00000000-0000-0000-0000-000000000002",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )

        # Only p1's creature gets the granted trigger.
        self.assertTrue(creature_has_katara_toph_trigger(sink, c1.ref))
        self.assertFalse(creature_has_katara_toph_trigger(sink, opp_c.ref))

        # First tap on p1's turn triggers and puts a +1/+1 counter on c1.
        intents = trigger_tale_of_katara_and_toph_on_tap(sink, c1.ref, turn_sequence=1)
        self.assertEqual(len(intents), 1)
        self.assertIsInstance(intents[0], TaleOfKataraAndTophIntent)
        actor, details = execute_creation_intent(sink, intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["counter_added"])
        self.assertEqual(c1.counters.get("+1/+1"), 1)

        # Second tap on the SAME turn does NOT trigger again.
        self.assertEqual(
            trigger_tale_of_katara_and_toph_on_tap(sink, c1.ref, turn_sequence=1),
            [],
        )

        # Tapping on opponent's turn (turn 2) does NOT trigger.
        state.active_player = "p2"
        state.turn_sequence = 2
        self.assertEqual(
            trigger_tale_of_katara_and_toph_on_tap(sink, c1.ref, turn_sequence=2),
            [],
        )

        # First tap on p1's NEXT turn (turn 3) DOES trigger again.
        state.active_player = "p1"
        state.turn_sequence = 3
        intents_t3 = trigger_tale_of_katara_and_toph_on_tap(sink, c1.ref, turn_sequence=3)
        self.assertEqual(len(intents_t3), 1)
        execute_creation_intent(sink, intents_t3[0])
        self.assertEqual(c1.counters.get("+1/+1"), 2)

        # Choice handler auto-continues with mandatory counter intent.
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(KATARA_TOPH_OP)
        prep = handler.prepare(
            {
                "op": KATARA_TOPH_OP,
                "p2_b5_51_version": 1,
                "_actor": "p1",
                "_source_ref": "ench-1",
                "creature_ref": c1.ref,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

    def test_tale_of_momo_cost_reduction_p2_sb_231(self) -> None:
        state = _make_state(active_player="p1", turn_sequence=4)
        sink = _make_sink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TALE_OF_MOMO_COST_OP)

        self.assertFalse(creature_left_battlefield_this_turn(sink, "p1"))
        self.assertEqual(tale_of_momo_cost_reduction(sink, "p1"), 0)

        prep_full = handler.prepare(
            {
                "op": TALE_OF_MOMO_COST_OP,
                "p2_b5_51_version": 1,
                "_actor": "p1",
                "_source_ref": "momo-1",
                "generic_reduction": 2,
            },
            sink,
        )
        self.assertIsNone(prep_full.request)
        intent_full = prep_full.preparation_intents[0]
        self.assertIsInstance(intent_full, TaleOfMomoCostReductionIntent)
        self.assertEqual(intent_full.generic_reduction, 0)
        self.assertEqual(intent_full.effective_mana_cost, "{2}{W}")
        execute_creation_intent(sink, intent_full)

        # Record a creature leaving the battlefield under p1's control this turn.
        record_creature_left_battlefield(sink, "p1", creature_ref="departed-1")
        self.assertTrue(creature_left_battlefield_this_turn(sink, "p1"))
        self.assertEqual(tale_of_momo_cost_reduction(sink, "p1"), 2)

        prep_reduced = handler.prepare(
            {
                "op": TALE_OF_MOMO_COST_OP,
                "p2_b5_51_version": 1,
                "_actor": "p1",
                "_source_ref": "momo-1",
                "generic_reduction": 2,
            },
            sink,
        )
        intent_reduced = prep_reduced.preparation_intents[0]
        self.assertEqual(intent_reduced.generic_reduction, 2)
        self.assertEqual(intent_reduced.effective_mana_cost, "{W}")
        _actor, details = execute_creation_intent(sink, intent_reduced)
        self.assertTrue(details["creature_left_bf"])

    def test_tale_of_momo_search_library_shuffles_p2_sb_231(self) -> None:
        state = _make_state(active_player="p1", turn_sequence=1, seed=99)
        sink = _make_sink(state)

        ally_lib = _add_card(
            state,
            object_id="101",
            ref="ally-lib",
            name="Library Ally",
            oracle_id="00000000-0000-0000-0000-000000000101",
            zone="library",
            owner="p1",
            type_line="Creature — Human Ally",
        )
        _add_card(
            state,
            object_id="102",
            ref="non-ally-lib",
            name="Plain Soldier",
            oracle_id="00000000-0000-0000-0000-000000000102",
            zone="library",
            owner="p1",
            type_line="Creature — Human Soldier",
        )
        _add_card(
            state,
            object_id="103",
            ref="filler-1",
            name="Plains A",
            oracle_id="00000000-0000-0000-0000-000000000103",
            zone="library",
            owner="p1",
            type_line="Basic Land — Plains",
        )
        _add_card(
            state,
            object_id="104",
            ref="filler-2",
            name="Plains B",
            oracle_id="00000000-0000-0000-0000-000000000104",
            zone="library",
            owner="p1",
            type_line="Basic Land — Plains",
        )
        _add_card(
            state,
            object_id="105",
            ref="ally-gy",
            name="Graveyard Ally",
            oracle_id="00000000-0000-0000-0000-000000000105",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Elf Ally",
        )

        legal_both = legal_tale_of_momo_candidates(sink, "p1", search_mode="library_and_graveyard")
        self.assertEqual(legal_both, ("ally-gy", "ally-lib"))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TALE_OF_MOMO_OP)
        eff = {
            "op": TALE_OF_MOMO_OP,
            "p2_b5_51_version": 1,
            "_actor": "p1",
            "_source_ref": "momo-1",
            "search_mode": "library_and_graveyard",
        }
        prep = handler.prepare(eff, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("ally-gy", "ally-lib"))

        comp = handler.complete(
            prep.continuation_effect,
            {"target_ref": ally_lib.ref, "search_mode": "library_and_graveyard"},
            sink,
        )
        intent = comp.intents[0]
        self.assertIsInstance(intent, TaleOfMomoIntent)
        self.assertTrue(intent.searched_library)

        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["found"])
        self.assertEqual(details["from_zone"], "library")
        self.assertTrue(details["shuffled"])
        self.assertEqual(ally_lib.zone, "hand")
        self.assertIn(ally_lib.object_id, state.players["p1"].zones["hand"])

    def test_tale_of_momo_search_graveyard_no_shuffle_p2_sb_231(self) -> None:
        state = _make_state(active_player="p1", turn_sequence=1, seed=42)
        sink = _make_sink(state)

        for i in range(4):
            _add_card(
                state,
                object_id=str(200 + i),
                ref=f"lib-{i}",
                name=f"Filler {i}",
                oracle_id=f"00000000-0000-0000-0000-00000000020{i}",
                zone="library",
                owner="p1",
                type_line="Basic Land — Plains",
            )
        ally_gy = _add_card(
            state,
            object_id="210",
            ref="ally-gy",
            name="Graveyard Ally",
            oracle_id="00000000-0000-0000-0000-000000000210",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Kor Ally",
        )
        lib_before = list(state.players["p1"].zones["library"])

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TALE_OF_MOMO_OP)
        prep = handler.prepare(
            {
                "op": TALE_OF_MOMO_OP,
                "p2_b5_51_version": 1,
                "_actor": "p1",
                "_source_ref": "momo-1",
                "search_mode": "graveyard",
                "target_ref": ally_gy.ref,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        intent = prep.preparation_intents[0]
        self.assertFalse(intent.searched_library)
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["found"])
        self.assertEqual(details["from_zone"], "graveyard")
        self.assertFalse(details["shuffled"])
        self.assertEqual(ally_gy.zone, "hand")
        self.assertEqual(state.players["p1"].zones["library"], lib_before)

    def test_tale_of_momo_fail_to_find_and_invalid_rejected_p2_sb_231(self) -> None:
        state = _make_state(active_player="p1", turn_sequence=1, seed=7)
        sink = _make_sink(state)
        _add_card(
            state,
            object_id="301",
            ref="soldier-lib",
            name="Soldier",
            oracle_id="00000000-0000-0000-0000-000000000301",
            zone="library",
            owner="p1",
            type_line="Creature — Soldier",
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TALE_OF_MOMO_OP)

        # No Ally creature in library, auto-continue still shuffles because library was searched.
        prep = handler.prepare(
            {
                "op": TALE_OF_MOMO_OP,
                "p2_b5_51_version": 1,
                "_actor": "p1",
                "_source_ref": "momo-1",
                "search_mode": "library",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        intent = prep.preparation_intents[0]
        _actor, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["found"])
        self.assertTrue(details["shuffled"])

        # Illegal non-Ally target raises SemanticChoiceError.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"target_ref": "soldier-lib", "search_mode": "library"},
                sink,
            )


if __name__ == "__main__":
    unittest.main()
