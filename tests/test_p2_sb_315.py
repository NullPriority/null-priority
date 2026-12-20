"""Stage B unit tests for P2 Batch 7 ``p2-sb-315`` (``p2-b7-15``).

Cards covered:
1. Starnheim Unleashed (495ebe60-f0e5-4f0f-9d99-b2c64c95dbf4)
2. Stonebinder's Familiar (87266dec-ac03-4f21-b235-67c14c3024db)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_18_runtime import (
    STARNHEIM_UNLEASHED_CAPABILITY,
    STARNHEIM_UNLEASHED_OP,
    STARNHEIM_UNLEASHED_STATS_KEY,
    STONEBINDERS_FAMILIAR_CAPABILITY,
    STONEBINDERS_FAMILIAR_OP,
    STONEBINDERS_FAMILIAR_STATS_KEY,
    bind_p2_b7_15_effect,
)

STARNHEIM_OID = "495ebe60-f0e5-4f0f-9d99-b2c64c95dbf4"
STONEBINDER_OID = "87266dec-ac03-4f21-b235-67c14c3024db"
SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_15.json"
)


class _DummyHost:
    def __init__(self, state: GameState, active_player: str = "p1") -> None:
        self.state = state
        self.active_player = active_player
        self.logged: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(turn_sequence: int = 1, active_player: str = "p1") -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test-p2-sb-315",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = active_player
    return state


def _add_card(
    state: GameState,
    object_id: str,
    *,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
        is_token=is_token,
    )
    state.cards[object_id] = card
    zone_list = state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(
        zone, []
    )
    zone_list.append(object_id)
    return card


class TestP2Sb315(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_315(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {"Starnheim Unleashed", "Stonebinder's Familiar"})
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        sh = registry.handler_for_operation(STARNHEIM_UNLEASHED_OP)
        self.assertIsNotNone(sh)
        self.assertEqual(sh.capability, STARNHEIM_UNLEASHED_CAPABILITY)
        self.assertEqual(sh.schema_version, 1)
        self.assertTrue(sh.rule_references)
        self.assertTrue(sh.capability_dependencies)

        fh = registry.handler_for_operation(STONEBINDERS_FAMILIAR_OP)
        self.assertIsNotNone(fh)
        self.assertEqual(fh.capability, STONEBINDERS_FAMILIAR_CAPABILITY)
        self.assertEqual(fh.schema_version, 1)
        self.assertTrue(fh.rule_references)
        self.assertTrue(fh.capability_dependencies)

    def test_starnheim_unleashed_normal_cast_creates_one_token_p2_sb_315(self) -> None:
        state = _make_state()
        host = _DummyHost(state)
        spell = _add_card(
            state,
            "starnheim-1",
            oracle_id=STARNHEIM_OID,
            printed_name="Starnheim Unleashed",
            zone="stack",
            owner="p1",
        )
        item = StackItem(
            ref=spell.ref,
            stack_id="1",
            label="Starnheim Unleashed",
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": [{"op": STARNHEIM_UNLEASHED_OP}], "x_value": 4},
        )
        bound = bind_p2_b7_15_effect(host, item, {"op": STARNHEIM_UNLEASHED_OP})
        self.assertIsNotNone(bound)
        handler = default_semantic_choice_registry().handler_for_operation(
            STARNHEIM_UNLEASHED_OP
        )
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertFalse(details["was_foretold"])
        self.assertEqual(details["created_count"], 1)
        tokens = [c for c in state.cards.values() if c.is_token]
        self.assertEqual(len(tokens), 1)
        tok = tokens[0]
        self.assertEqual(tok.printed_name, "Angel Warrior")
        self.assertEqual(tok.annotations["power"], 4)
        self.assertEqual(tok.annotations["toughness"], 4)
        self.assertEqual(tok.annotations["colors"], ["W"])
        self.assertEqual(tok.annotations["subtypes"], ["Angel", "Warrior"])
        self.assertEqual(tok.annotations["keywords"], ["flying", "vigilance"])
        self.assertEqual(len(state.players["p1"].stats[STARNHEIM_UNLEASHED_STATS_KEY]), 1)

    def test_starnheim_unleashed_foretold_x_creates_x_tokens_p2_sb_315(self) -> None:
        state = _make_state()
        host = _DummyHost(state)
        spell = _add_card(
            state,
            "starnheim-2",
            oracle_id=STARNHEIM_OID,
            printed_name="Starnheim Unleashed",
            zone="stack",
            owner="p1",
        )
        item = StackItem(
            ref=spell.ref,
            stack_id="2",
            label="Starnheim Unleashed",
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={
                "effects": [{"op": STARNHEIM_UNLEASHED_OP}],
                "cast_mode": "foretell",
                "x_value": 3,
            },
        )
        bound = bind_p2_b7_15_effect(host, item, {"op": STARNHEIM_UNLEASHED_OP})
        handler = default_semantic_choice_registry().handler_for_operation(
            STARNHEIM_UNLEASHED_OP
        )
        prep = handler.prepare(host, item, bound)
        _, details = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertTrue(details["was_foretold"])
        self.assertEqual(details["x_value"], 3)
        self.assertEqual(details["created_count"], 3)
        self.assertEqual(len(state.players["p1"].zones["battlefield"]), 3)

    def test_starnheim_unleashed_foretold_x_zero_creates_zero_tokens_p2_sb_315(self) -> None:
        state = _make_state()
        host = _DummyHost(state)
        spell = _add_card(
            state,
            "starnheim-3",
            oracle_id=STARNHEIM_OID,
            printed_name="Starnheim Unleashed",
            zone="stack",
            owner="p1",
        )
        item = StackItem(
            ref=spell.ref,
            stack_id="3",
            label="Starnheim Unleashed",
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={
                "effects": [{"op": STARNHEIM_UNLEASHED_OP}],
                "was_foretold": True,
                "x_value": 0,
            },
        )
        bound = bind_p2_b7_15_effect(host, item, {"op": STARNHEIM_UNLEASHED_OP})
        handler = default_semantic_choice_registry().handler_for_operation(
            STARNHEIM_UNLEASHED_OP
        )
        prep = handler.prepare(host, item, bound)
        _, details = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertTrue(details["was_foretold"])
        self.assertEqual(details["created_count"], 0)
        self.assertEqual([c for c in state.cards.values() if c.is_token], [])

    def test_stonebinders_familiar_triggers_once_per_turn_and_resets_p2_sb_315(self) -> None:
        state = _make_state(turn_sequence=2, active_player="p1")
        host = _DummyHost(state, active_player="p1")
        fam = _add_card(
            state,
            "familiar-1",
            oracle_id=STONEBINDER_OID,
            printed_name="Stonebinder's Familiar",
            zone="battlefield",
            owner="p1",
        )
        exiled_a = _add_card(
            state,
            "exiled-a",
            oracle_id=STARNHEIM_OID,
            printed_name="Starnheim Unleashed",
            zone="exile",
            owner="p2",
        )
        exiled_b = _add_card(
            state,
            "exiled-b",
            oracle_id=STONEBINDER_OID,
            printed_name="Stonebinder's Familiar",
            zone="exile",
            owner="p2",
        )
        handler = default_semantic_choice_registry().handler_for_operation(
            STONEBINDERS_FAMILIAR_OP
        )
        item1 = StackItem(
            ref=fam.ref,
            stack_id="10",
            label="Stonebinder's Familiar trigger",
            kind="trigger",
            controller="p1",
            source_object_id=fam.object_id,
            card_object_id=None,
            context={
                "effects": [{"op": STONEBINDERS_FAMILIAR_OP}],
                "exiled_refs": (exiled_a.ref, exiled_b.ref),
            },
        )
        bound1 = bind_p2_b7_15_effect(host, item1, {"op": STONEBINDERS_FAMILIAR_OP})
        prep1 = handler.prepare(host, item1, bound1)
        _, details1 = execute_creation_intent(host, prep1.preparation_intents[0])
        self.assertTrue(details1["counter_added"])
        self.assertEqual(details1["counters_after"], 1)
        self.assertEqual(fam.counters.get("+1/+1"), 1)

        # Second exile event on the same turn must not add another counter.
        bound2 = bind_p2_b7_15_effect(host, item1, {"op": STONEBINDERS_FAMILIAR_OP})
        prep2 = handler.prepare(host, item1, bound2)
        _, details2 = execute_creation_intent(host, prep2.preparation_intents[0])
        self.assertFalse(details2["counter_added"])
        self.assertEqual(details2["reason"], "already_triggered_this_turn")
        self.assertEqual(fam.counters.get("+1/+1"), 1)

        # Next turn of p1 (turn_sequence=4) allows triggering once again.
        state.turn_sequence = 4
        state.active_player = "p1"
        bound3 = bind_p2_b7_15_effect(host, item1, {"op": STONEBINDERS_FAMILIAR_OP})
        prep3 = handler.prepare(host, item1, bound3)
        _, details3 = execute_creation_intent(host, prep3.preparation_intents[0])
        self.assertTrue(details3["counter_added"])
        self.assertEqual(fam.counters.get("+1/+1"), 2)
        self.assertEqual(len(state.players["p1"].stats[STONEBINDERS_FAMILIAR_STATS_KEY]), 3)

    def test_stonebinders_familiar_ignores_opponent_turn_and_tokens_p2_sb_315(self) -> None:
        state = _make_state(turn_sequence=3, active_player="p2")
        host = _DummyHost(state, active_player="p2")
        fam = _add_card(
            state,
            "familiar-2",
            oracle_id=STONEBINDER_OID,
            printed_name="Stonebinder's Familiar",
            zone="battlefield",
            owner="p1",
        )
        tok = _add_card(
            state,
            "tok-exiled",
            oracle_id="token:angel_warrior_4_4",
            printed_name="Angel Warrior",
            zone="exile",
            owner="p1",
            is_token=True,
        )
        card_exiled = _add_card(
            state,
            "card-exiled",
            oracle_id=STARNHEIM_OID,
            printed_name="Starnheim Unleashed",
            zone="exile",
            owner="p1",
        )
        handler = default_semantic_choice_registry().handler_for_operation(
            STONEBINDERS_FAMILIAR_OP
        )

        # Opponent's turn -> must not trigger.
        item_opp = StackItem(
            ref=fam.ref,
            stack_id="20",
            label="Stonebinder's Familiar trigger",
            kind="trigger",
            controller="p1",
            source_object_id=fam.object_id,
            card_object_id=None,
            context={
                "effects": [{"op": STONEBINDERS_FAMILIAR_OP}],
                "exiled_refs": (card_exiled.ref,),
            },
        )
        bound_opp = bind_p2_b7_15_effect(host, item_opp, {"op": STONEBINDERS_FAMILIAR_OP})
        prep_opp = handler.prepare(host, item_opp, bound_opp)
        _, det_opp = execute_creation_intent(host, prep_opp.preparation_intents[0])
        self.assertFalse(det_opp["counter_added"])
        self.assertEqual(det_opp["reason"], "not_controllers_turn")

        # Controller's turn, token only -> must not trigger (CR 111.6).
        state.active_player = "p1"
        host.active_player = "p1"
        item_tok = StackItem(
            ref=fam.ref,
            stack_id="21",
            label="Stonebinder's Familiar trigger",
            kind="trigger",
            controller="p1",
            source_object_id=fam.object_id,
            card_object_id=None,
            context={
                "effects": [{"op": STONEBINDERS_FAMILIAR_OP}],
                "exiled_refs": (tok.ref,),
            },
        )
        bound_tok = bind_p2_b7_15_effect(host, item_tok, {"op": STONEBINDERS_FAMILIAR_OP})
        prep_tok = handler.prepare(host, item_tok, bound_tok)
        _, det_tok = execute_creation_intent(host, prep_tok.preparation_intents[0])
        self.assertFalse(det_tok["counter_added"])
        self.assertEqual(det_tok["reason"], "no_cards_exiled")
        self.assertEqual(fam.counters.get("+1/+1", 0), 0)

    def test_stonebinders_familiar_left_battlefield_p2_sb_315(self) -> None:
        state = _make_state(turn_sequence=5, active_player="p1")
        host = _DummyHost(state, active_player="p1")
        fam = _add_card(
            state,
            "familiar-3",
            oracle_id=STONEBINDER_OID,
            printed_name="Stonebinder's Familiar",
            zone="graveyard",
            owner="p1",
        )
        item = StackItem(
            ref=fam.ref,
            stack_id="30",
            label="Stonebinder's Familiar trigger",
            kind="trigger",
            controller="p1",
            source_object_id=fam.object_id,
            card_object_id=None,
            context={
                "effects": [{"op": STONEBINDERS_FAMILIAR_OP}],
                "exiled_card_count": 1,
                "qualifying": True,
            },
        )
        bound = bind_p2_b7_15_effect(host, item, {"op": STONEBINDERS_FAMILIAR_OP})
        handler = default_semantic_choice_registry().handler_for_operation(
            STONEBINDERS_FAMILIAR_OP
        )
        prep = handler.prepare(host, item, bound)
        _, det = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertFalse(det["counter_added"])
        self.assertEqual(det["reason"], "source_left_battlefield")


if __name__ == "__main__":
    unittest.main()
