"""Unit tests for P2 Stage B batch ``p2-sb-270`` (bundle ``p2-b6-30``).

Cards:
1. Storm the Seedcore (``ae7643ea-ef1c-43a3-9605-4e8585239ea3``)
2. Foray of Orcs (``60bfcaef-9014-4707-b681-cc3920bf223e``)
"""

from __future__ import annotations

import json
import pathlib
import re
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_storm_foray_runtime import (
    FORAY_CREATE_ARMY_OPTION,
    FORAY_OF_ORCS_AMASS_EVENT,
    FORAY_OF_ORCS_CAPABILITY,
    FORAY_OF_ORCS_DAMAGE_EVENT,
    FORAY_OF_ORCS_DAMAGE_OP,
    FORAY_OF_ORCS_NAME,
    FORAY_OF_ORCS_OP,
    FORAY_OF_ORCS_ORACLE_ID,
    STORM_SEEDCORE_CAPABILITY,
    STORM_SEEDCORE_EVENT,
    STORM_SEEDCORE_NAME,
    STORM_SEEDCORE_OP,
    STORM_SEEDCORE_ORACLE_ID,
    ForayOfOrcsAmassIntent,
    ForayOfOrcsDamageIntent,
    StormTheSeedcoreIntent,
    storm_seedcore_granted_keywords,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_30.json"

# Real DB oracle IDs for test fixture permanents (queried via CardDatabase)
FALLBACK_CREATURE_ORACLE_ID = STORM_SEEDCORE_ORACLE_ID


def _strip_reminder_text(text: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", text).strip()


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        eid = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=eid,
                revision=eid,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=details,
            )
        )


def _make_state(turn_sequence: int = 3) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.zones.setdefault("battlefield", [])
    p2.zones.setdefault("battlefield", [])
    state = GameState(
        game_id="test_p2_sb_270",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = "p1"
    state.phase = "main"
    state.step = "main1"
    return state


def _add_creature(
    state: GameState,
    object_id: str,
    controller: str,
    name: str,
    power: int,
    toughness: int,
    type_line: str = "Creature \u2014 Elf",
    oracle_id: str = FALLBACK_CREATURE_ORACLE_ID,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "power": power,
            "toughness": toughness,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[controller].zones.setdefault("battlefield", []).append(object_id)
    return card


def _make_stack_item(
    stack_id: str,
    controller: str,
    label: str,
    op: str,
    source_object_id: str = "src_1",
) -> StackItem:
    return make_effect_stack_item(
        ref=stack_id,
        stack_id=stack_id,
        label=label,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"player": "$controller"},
    )


class TestP2SB270(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_p2_sb_270(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {STORM_SEEDCORE_NAME, FORAY_OF_ORCS_NAME})

        for name, oid, cap in (
            (STORM_SEEDCORE_NAME, STORM_SEEDCORE_ORACLE_ID, STORM_SEEDCORE_CAPABILITY),
            (FORAY_OF_ORCS_NAME, FORAY_OF_ORCS_ORACLE_ID, FORAY_OF_ORCS_CAPABILITY),
        ):
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            node = handler["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], _strip_reminder_text(rec.oracle_text))
            self.assertIn(cap, node["capability_deps"])
            self.assertTrue(node["lowerable"])

    def test_registry_and_stack_binding_p2_sb_270(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (STORM_SEEDCORE_OP, FORAY_OF_ORCS_OP, FORAY_OF_ORCS_DAMAGE_OP):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertIn(op, registry.operations)

        state = _make_state()
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("stk_1", "p1", STORM_SEEDCORE_NAME, STORM_SEEDCORE_OP)
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": STORM_SEEDCORE_OP, "player": "$controller"}
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound_effect["controller"], "p1")
        self.assertEqual(bound_effect["source_ref"], "stk_1")

    def test_storm_the_seedcore_explicit_distribution_and_keywords_p2_sb_270(self) -> None:
        state = _make_state(turn_sequence=5)
        sink = _FakeSink(state, self.db)
        c1 = _add_creature(state, "c1", "p1", "Bear A", 2, 2)
        c2 = _add_creature(state, "c2", "p1", "Bear B", 2, 2)
        c3 = _add_creature(state, "c3", "p1", "Bear C", 1, 1)
        opp = _add_creature(state, "opp1", "p2", "Opp Bear", 2, 2)

        handler = default_semantic_choice_registry().handler_for_operation(STORM_SEEDCORE_OP)
        item = _make_stack_item("stk_storm", "p1", STORM_SEEDCORE_NAME, STORM_SEEDCORE_OP)
        effect = {"op": STORM_SEEDCORE_OP, "controller": "p1", "source_ref": "stk_storm"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 3)

        comp = handler.complete(sink, item, effect, prep.request, {"allocations": {"c1": 3, "c2": 1}})
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["total_counters_placed"], 4)
        self.assertEqual(c1.counters.get("+1/+1"), 3)
        self.assertEqual(c2.counters.get("+1/+1"), 1)
        self.assertEqual(c3.counters.get("+1/+1", 0), 0)

        # All controlled creatures (including untargeted c3) gain vigilance & trample.
        for ref in (c1.ref, c2.ref, c3.ref):
            self.assertEqual(
                storm_seedcore_granted_keywords(state, "p1", ref, turn_sequence=5),
                frozenset({"vigilance", "trample"}),
            )
        # Keywords expire on a different turn.
        self.assertEqual(
            storm_seedcore_granted_keywords(state, "p1", c1.ref, turn_sequence=6),
            frozenset(),
        )
        self.assertEqual(
            storm_seedcore_granted_keywords(state, "p2", opp.ref, turn_sequence=5),
            frozenset(),
        )
        self.assertTrue(any(ev.code == STORM_SEEDCORE_EVENT for ev in state.events))

    def test_storm_the_seedcore_list_distribution_and_validation_p2_sb_270(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_creature(state, "c1", "p1", "Elf 1", 1, 1)
        _add_creature(state, "c2", "p1", "Elf 2", 1, 1)
        _add_creature(state, "c3", "p1", "Elf 3", 1, 1)
        _add_creature(state, "opp1", "p2", "Opp", 2, 2)

        handler = default_semantic_choice_registry().handler_for_operation(STORM_SEEDCORE_OP)
        item = _make_stack_item("stk_storm_2", "p1", STORM_SEEDCORE_NAME, STORM_SEEDCORE_OP)
        effect = {"op": STORM_SEEDCORE_OP, "controller": "p1", "source_ref": "stk_storm_2"}
        prep = handler.prepare(sink, item, effect)

        comp = handler.complete(sink, item, effect, prep.request, ["c1", "c2", "c3"])
        self.assertEqual(dict(comp.intents[0].allocations), {"c1": 2, "c2": 1, "c3": 1})

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, {"allocations": {"c1": 2, "c2": 1}})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, {"allocations": {"opp1": 4}})

    def test_storm_the_seedcore_skips_illegal_target_without_reassign_p2_sb_270(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        c1 = _add_creature(state, "c1", "p1", "Survivor", 2, 2)
        c2 = _add_creature(state, "c2", "p1", "Departed", 2, 2)
        c2.zone = "graveyard"
        state.players["p1"].zones["battlefield"].remove("c2")

        intent = StormTheSeedcoreIntent(
            controller="p1",
            source_ref="stk_storm_3",
            allocations=(("c1", 2), ("c2", 2)),
            turn_sequence=state.turn_sequence,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(c1.counters.get("+1/+1"), 2)
        self.assertEqual(c2.counters.get("+1/+1", 0), 0)
        self.assertEqual(details["skipped_targets"], ["c2"])
        self.assertEqual(details["total_counters_placed"], 2)

    def test_storm_the_seedcore_zero_creatures_auto_continues_p2_sb_270(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        handler = default_semantic_choice_registry().handler_for_operation(STORM_SEEDCORE_OP)
        item = _make_stack_item("stk_empty", "p1", STORM_SEEDCORE_NAME, STORM_SEEDCORE_OP)
        prep = handler.prepare(sink, item, {"op": STORM_SEEDCORE_OP, "controller": "p1", "source_ref": "stk_empty"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

    def test_foray_of_orcs_creates_army_and_deals_reflexive_damage_p2_sb_270(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        opp = _add_creature(state, "opp1", "p2", "Target Bear", 2, 3)

        registry = default_semantic_choice_registry()
        amass_handler = registry.handler_for_operation(FORAY_OF_ORCS_OP)
        dmg_handler = registry.handler_for_operation(FORAY_OF_ORCS_DAMAGE_OP)
        item = _make_stack_item("stk_foray", "p1", FORAY_OF_ORCS_NAME, FORAY_OF_ORCS_OP)
        effect = {"op": FORAY_OF_ORCS_OP, "controller": "p1", "source_ref": "stk_foray"}

        prep1 = amass_handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_values, (FORAY_CREATE_ARMY_OPTION,))

        comp1 = amass_handler.complete(sink, item, effect, prep1.request, FORAY_CREATE_ARMY_OPTION)
        self.assertEqual(len(comp1.intents), 1)
        self.assertEqual(len(comp1.prepend_effects), 1)
        _, amass_details = execute_creation_intent(sink, comp1.intents[0])
        self.assertTrue(amass_details["created_token"])
        self.assertEqual(amass_details["amassed_power"], 2)
        token = state.cards[amass_details["army_object_id"]]
        self.assertTrue(token.is_token)
        self.assertEqual(token.counters.get("+1/+1"), 2)

        dmg_effect = dict(comp1.prepend_effects[0])
        prep2 = dmg_handler.prepare(sink, item, dmg_effect)
        self.assertIsNotNone(prep2.request)
        comp2 = dmg_handler.complete(sink, item, dmg_effect, prep2.request, "opp1")
        _, dmg_details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(dmg_details["damage"], 2)
        self.assertEqual(opp.marked_damage, 2)
        self.assertTrue(any(ev.code == FORAY_OF_ORCS_AMASS_EVENT for ev in state.events))
        self.assertTrue(any(ev.code == FORAY_OF_ORCS_DAMAGE_EVENT for ev in state.events))

    def test_foray_of_orcs_grows_existing_army_and_uses_lki_p2_sb_270(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        army = _add_creature(
            state,
            "army1",
            "p1",
            "Zombie Army",
            0,
            0,
            type_line="Token Creature \u2014 Zombie Army",
            counters={"+1/+1": 3},
        )
        opp = _add_creature(state, "opp1", "p2", "Big Opp", 4, 6)

        amass_intent = ForayOfOrcsAmassIntent(
            controller="p1",
            source_ref="stk_foray_2",
            army_ref="army1",
            turn_sequence=state.turn_sequence,
        )
        _, amass_details = execute_creation_intent(sink, amass_intent)
        self.assertFalse(amass_details["created_token"])
        self.assertEqual(army.counters.get("+1/+1"), 5)
        self.assertEqual(amass_details["amassed_power"], 5)
        self.assertIn("Orc", army.annotations.get("granted_subtypes", []))

        # Remove the Army before reflexive damage resolves (CR 608.2h LKI).
        army.zone = "graveyard"
        state.players["p1"].zones["battlefield"].remove("army1")

        dmg_intent = ForayOfOrcsDamageIntent(
            controller="p1",
            source_ref="stk_foray_2",
            target_ref="opp1",
            army_ref="army1",
            damage=5,
            turn_sequence=state.turn_sequence,
        )
        _, dmg_details = execute_creation_intent(sink, dmg_intent)
        self.assertEqual(dmg_details["damage"], 5)
        self.assertEqual(opp.marked_damage, 5)


if __name__ == "__main__":
    unittest.main()
