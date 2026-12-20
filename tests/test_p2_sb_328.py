"""Unit tests for P2 Stage B batch ``p2-sb-328`` (``p2-b7-28``).

Covers:
1. Mass Manipulation (Sorcery)
2. Cavalcade of Calamity (Enchantment)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_mass_cavalcade_runtime import (
    CAVALCADE_OF_CALAMITY_CAPABILITY,
    CAVALCADE_OF_CALAMITY_EVENT,
    CAVALCADE_OF_CALAMITY_OP,
    CAVALCADE_OF_CALAMITY_STATS_KEY,
    MASS_MANIPULATION_CAPABILITY,
    MASS_MANIPULATION_EVENT,
    MASS_MANIPULATION_OP,
    MASS_MANIPULATION_STATS_KEY,
    bind_p2_b7_28_effect,
)
from tests.common import resolve_pinned_card_db

MASS_MANIPULATION_OID = "68e87559-7cae-4dcf-b7cd-a61f19bcd840"
CAVALCADE_OF_CALAMITY_OID = "e29be33c-e5b0-428d-a057-b1cd61127557"

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_28.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("stack", [])
        p.life = 20
    return GameState(
        game_id="test-p2-sb-328",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str,
    zone: str = "battlefield",
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    state.players[controller].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb328(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_and_registry_p2_sb_328(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Mass Manipulation", by_name)
        self.assertIn("Cavalcade of Calamity", by_name)

        mm_db = self.card_db.by_oracle_id(MASS_MANIPULATION_OID)
        cc_db = self.card_db.by_oracle_id(CAVALCADE_OF_CALAMITY_OID)
        self.assertEqual(
            by_name["Mass Manipulation"]["nodes"][0]["match"]["exact_material"],
            mm_db.oracle_text,
        )
        self.assertEqual(
            by_name["Cavalcade of Calamity"]["nodes"][0]["match"]["exact_material"],
            cc_db.oracle_text,
        )

        registry = default_semantic_choice_registry()
        mm_handler = registry.handler_for_operation(MASS_MANIPULATION_OP)
        cc_handler = registry.handler_for_operation(CAVALCADE_OF_CALAMITY_OP)
        self.assertEqual(mm_handler.capability, MASS_MANIPULATION_CAPABILITY)
        self.assertEqual(cc_handler.capability, CAVALCADE_OF_CALAMITY_CAPABILITY)
        self.assertEqual(mm_handler.schema_version, 1)
        self.assertEqual(cc_handler.schema_version, 1)
        self.assertTrue(mm_handler.rule_references)
        self.assertTrue(cc_handler.rule_references)

    def test_mass_manipulation_gains_control_of_creature_and_planeswalker_p2_sb_328(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        creature = _add_card(
            state,
            object_id="10",
            ref="obj:creature-1",
            oracle_id=CAVALCADE_OF_CALAMITY_OID,
            printed_name="Test Creature",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Goblin", "power": 2},
        )
        pw = _add_card(
            state,
            object_id="11",
            ref="obj:pw-1",
            oracle_id=CAVALCADE_OF_CALAMITY_OID,
            printed_name="Test Planeswalker",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Legendary Planeswalker — Test"},
        )
        _add_card(
            state,
            object_id="12",
            ref="obj:ench-1",
            oracle_id=CAVALCADE_OF_CALAMITY_OID,
            printed_name="Cavalcade of Calamity",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Enchantment"},
        )
        item = StackItem(
            ref="stack:mm-1",
            stack_id="1",
            label="Mass Manipulation",
            kind="spell",
            controller="p1",
            source_object_id="1",
            context={"x_value": 2},
        )
        bound = bind_p2_b7_28_effect(
            sink,
            item,
            {"op": MASS_MANIPULATION_OP, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MASS_MANIPULATION_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(set(prep.request.choice.legal_refs), {"obj:creature-1", "obj:pw-1"})
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["obj:ench-1", "obj:pw-1"])

        comp = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            ["obj:creature-1", "obj:pw-1"],
        )
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(creature.controller, "p1")
        self.assertEqual(pw.controller, "p1")
        self.assertIn("10", state.players["p1"].zones["battlefield"])
        self.assertIn("11", state.players["p1"].zones["battlefield"])
        self.assertNotIn("10", state.players["p2"].zones["battlefield"])
        self.assertTrue(any(code == MASS_MANIPULATION_EVENT for _a, code, _s, _d in sink.logs))
        self.assertEqual(len(state.players["p1"].stats[MASS_MANIPULATION_STATS_KEY]), 1)

    def test_mass_manipulation_x_zero_auto_continues_p2_sb_328(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stack:mm-0",
            stack_id="2",
            label="Mass Manipulation",
            kind="spell",
            controller="p1",
            source_object_id="2",
            context={"x_value": 0},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MASS_MANIPULATION_OP)
        prep = handler.prepare(sink, item, {"op": MASS_MANIPULATION_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "x_is_zero")
        comp = handler.complete(sink, item, prep.continuation_effect, None, None)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(
            state.players["p1"].stats[MASS_MANIPULATION_STATS_KEY][0]["gained_refs"],
            [],
        )

    def test_cavalcade_deals_one_damage_to_player_and_planeswalker_p2_sb_328(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="20",
            ref="obj:attacker-1",
            oracle_id=CAVALCADE_OF_CALAMITY_OID,
            printed_name="Small Attacker",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Goblin", "power": 1},
        )
        pw = _add_card(
            state,
            object_id="21",
            ref="obj:pw-2",
            oracle_id=CAVALCADE_OF_CALAMITY_OID,
            printed_name="Defending PW",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Legendary Planeswalker — Jace"},
        )
        pw.counters = {"loyalty": 3}

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(CAVALCADE_OF_CALAMITY_OP)

        # Attack player
        item_player = StackItem(
            ref="stack:cc-1",
            stack_id="3",
            label="Cavalcade of Calamity",
            kind="trigger",
            controller="p1",
            source_object_id="99",
            context={"attacker_ref": "obj:attacker-1", "attacked_player": "p2"},
        )
        bound_p = bind_p2_b7_28_effect(
            sink,
            item_player,
            {"op": CAVALCADE_OF_CALAMITY_OP, "controller": "p1"},
        )
        prep_p = handler.prepare(sink, item_player, bound_p)
        self.assertIsNone(prep_p.request)
        self.assertEqual(prep_p.auto_continue.reason, "cavalcade_damage_auto_resolve")
        comp_p = handler.complete(sink, item_player, prep_p.continuation_effect, None, None)
        execute_creation_intent(sink, comp_p.intents[0])
        self.assertEqual(state.players["p2"].life, 19)

        # Attack planeswalker
        item_pw = StackItem(
            ref="stack:cc-2",
            stack_id="4",
            label="Cavalcade of Calamity",
            kind="trigger",
            controller="p1",
            source_object_id="99",
            context={"attacker_ref": "obj:attacker-1", "attacked_planeswalker_ref": "obj:pw-2"},
        )
        bound_pw = bind_p2_b7_28_effect(
            sink,
            item_pw,
            {"op": CAVALCADE_OF_CALAMITY_OP, "controller": "p1"},
        )
        prep_pw = handler.prepare(sink, item_pw, bound_pw)
        self.assertIsNone(prep_pw.request)
        self.assertEqual(prep_pw.auto_continue.reason, "cavalcade_damage_auto_resolve")
        comp_pw = handler.complete(sink, item_pw, prep_pw.continuation_effect, None, None)
        execute_creation_intent(sink, comp_pw.intents[0])
        self.assertEqual(pw.counters["loyalty"], 2)
        self.assertTrue(any(code == CAVALCADE_OF_CALAMITY_EVENT for _a, code, _s, _d in sink.logs))
        self.assertEqual(len(state.players["p1"].stats[CAVALCADE_OF_CALAMITY_STATS_KEY]), 2)

    def test_cavalcade_skips_power_greater_than_one_p2_sb_328(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="30",
            ref="obj:big-attacker",
            oracle_id=CAVALCADE_OF_CALAMITY_OID,
            printed_name="Big Attacker",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Beast", "power": 3},
        )
        item = StackItem(
            ref="stack:cc-3",
            stack_id="5",
            label="Cavalcade of Calamity",
            kind="trigger",
            controller="p1",
            source_object_id="99",
            context={"attacker_ref": "obj:big-attacker", "attacked_player": "p2"},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(CAVALCADE_OF_CALAMITY_OP)
        bound = bind_p2_b7_28_effect(
            sink,
            item,
            {"op": CAVALCADE_OF_CALAMITY_OP, "controller": "p1"},
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "attacker_power_above_one")
        comp = handler.complete(sink, item, prep.continuation_effect, None, None)
        self.assertEqual(comp.intents, ())
        self.assertEqual(state.players["p2"].life, 20)


if __name__ == "__main__":
    unittest.main()
