"""Tests for P2 Stage B batch ``p2-sb-275`` (bundle ``p2-b6-35``).

Covers:
1. Unseal the Necropolis (``b3ea71d2-6298-452a-9c54-7c880b7e9cc0``)
2. Elrond, Master of Healing (``28aefa3a-16d3-4207-bb8c-588b722a4041``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_unseal_elrond_runtime import (
    ELROND_SCRY_EVENT,
    ELROND_SCRY_OP,
    ELROND_STATS_KEY,
    ELROND_TARGET_EVENT,
    ELROND_TARGET_OP,
    UNSEAL_THE_NECROPOLIS_EVENT,
    UNSEAL_THE_NECROPOLIS_MILL_EVENT,
    UNSEAL_THE_NECROPOLIS_OP,
    UNSEAL_THE_NECROPOLIS_RETURN_OP,
    UNSEAL_THE_NECROPOLIS_STATS_KEY,
    ElrondScryCountersIntent,
    ElrondTargetDrawIntent,
    UnsealTheNecropolisMillIntent,
    UnsealTheNecropolisReturnIntent,
    legal_battlefield_creatures,
    legal_graveyard_creature_cards,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

UNSEAL_ORACLE_ID = "b3ea71d2-6298-452a-9c54-7c880b7e9cc0"
ELROND_ORACLE_ID = "28aefa3a-16d3-4207-bb8c-588b722a4041"
BEAR_ORACLE_ID = "00000000-0000-0000-0000-000000000201"
LAND_ORACLE_ID = "00000000-0000-0000-0000-000000000202"
SPELL_ORACLE_ID = "00000000-0000-0000-0000-000000000203"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        event_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=event_id,
                revision=event_id,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    cards: list[CardInstance],
    *,
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    turn_sequence: int = 4,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        players[card.controller].zones.setdefault(card.zone, []).append(card.object_id)
    return GameState(
        game_id="test_p2_sb_275",
        config=GameConfig(seed=275),
        players=players,
        turn_order=list(seats),
        cards=card_map,
        deck_names={seat: f"d_{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _make_card(
    oid: str,
    ref: str,
    name: str,
    oracle_id: str,
    controller: str,
    *,
    owner: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Bear",
    counters: dict[str, int] | None = None,
    phased_out: bool = False,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if phased_out:
        ann["phased_out"] = True
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner or controller,
        controller=controller,
    )
    if counters:
        card.counters.update(counters)
    return card


def _make_stack_item(
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
    *,
    kind: str = "spell",
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context={"effects": effects},
    )


class TestP2Sb275(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.registry = default_semantic_choice_registry()

    def test_wire_spec_and_db_exact_material_p2_sb_275(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_35.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Unseal the Necropolis", by_name)
        self.assertIn("Elrond, Master of Healing", by_name)

        unseal = self.db.by_oracle_id(UNSEAL_ORACLE_ID)
        elrond = self.db.by_oracle_id(ELROND_ORACLE_ID)
        self.assertIsNotNone(unseal)
        self.assertIsNotNone(elrond)

        unseal_text = by_name["Unseal the Necropolis"]["nodes"][0]["match"]["exact_material"]
        self.assertTrue(unseal.oracle_text.startswith(unseal_text))
        self.assertNotIn("(", unseal_text)

        elrond_nodes = by_name["Elrond, Master of Healing"]["nodes"]
        self.assertEqual(len(elrond_nodes), 2)
        elrond_lines = [line.strip() for line in elrond.oracle_text.splitlines() if line.strip()]
        self.assertEqual(elrond_nodes[0]["match"]["exact_material"], elrond_lines[0])
        self.assertEqual(elrond_nodes[1]["match"]["exact_material"], elrond_lines[1])

        for op in (
            UNSEAL_THE_NECROPOLIS_OP,
            UNSEAL_THE_NECROPOLIS_RETURN_OP,
            ELROND_SCRY_OP,
            ELROND_TARGET_OP,
        ):
            self.assertIn(op, self.registry.operations)

    def test_unseal_mill_and_return_two_creatures_p2_sb_275(self) -> None:
        cards = [
            _make_card("u1", "unseal_1", "Unseal the Necropolis", UNSEAL_ORACLE_ID, "p1", zone="stack", type_line="Instant"),
            _make_card("l1_d", "p1_lib_d", "Forest D", LAND_ORACLE_ID, "p1", zone="library", type_line="Land — Forest"),
            _make_card("l1_a", "p1_lib_a", "Bear A", BEAR_ORACLE_ID, "p1", zone="library"),
            _make_card("l1_b", "p1_lib_b", "Spell B", SPELL_ORACLE_ID, "p1", zone="library", type_line="Sorcery"),
            _make_card("l1_c", "p1_lib_c", "Bear C", BEAR_ORACLE_ID, "p1", zone="library"),
            _make_card("l2_a", "p2_lib_a", "P2 Land", LAND_ORACLE_ID, "p2", zone="library", type_line="Land"),
            _make_card("l2_b", "p2_lib_b", "P2 Bear", BEAR_ORACLE_ID, "p2", zone="library"),
            _make_card("l3_a", "p3_lib_a", "P3 Spell", SPELL_ORACLE_ID, "p3", zone="library", type_line="Instant"),
            _make_card("l3_b", "p3_lib_b", "P3 Bear", BEAR_ORACLE_ID, "p3", zone="library"),
            _make_card("l3_c", "p3_lib_c", "P3 Land", LAND_ORACLE_ID, "p3", zone="library", type_line="Land"),
            _make_card("l3_d", "p3_lib_d", "P3 Extra", LAND_ORACLE_ID, "p3", zone="library", type_line="Land"),
        ]
        state = _make_state(cards)
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            "1",
            "unseal_1",
            "Unseal the Necropolis",
            "p1",
            "u1",
            [{"op": UNSEAL_THE_NECROPOLIS_OP, "p2_b6_35_version": 1}],
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": UNSEAL_THE_NECROPOLIS_OP, "p2_b6_35_version": 1}
        )
        handler = self.registry.handler_for_operation(UNSEAL_THE_NECROPOLIS_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, bound, prep.request, {"action": "resolve"})
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], UnsealTheNecropolisMillIntent)
        self.assertEqual(len(comp.prepend_effects), 1)

        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(len(state.players["p1"].zones.get("library", [])), 1)
        self.assertEqual(len(state.players["p1"].zones.get("graveyard", [])), 3)
        self.assertEqual(len(state.players["p2"].zones.get("library", [])), 0)
        self.assertEqual(len(state.players["p2"].zones.get("graveyard", [])), 2)
        self.assertEqual(len(state.players["p3"].zones.get("library", [])), 1)
        self.assertEqual(len(state.players["p3"].zones.get("graveyard", [])), 3)
        self.assertTrue(any(e.code == UNSEAL_THE_NECROPOLIS_MILL_EVENT for e in state.events))

        # Newly milled creature cards are legal return targets; noncreatures are not
        legal = legal_graveyard_creature_cards(sink, "p1")
        self.assertEqual(legal, ("p1_lib_a", "p1_lib_c"))

        ret_effect = dict(comp.prepend_effects[0])
        ret_handler = self.registry.handler_for_operation(UNSEAL_THE_NECROPOLIS_RETURN_OP)
        ret_prep = ret_handler.prepare(sink, item, ret_effect)
        self.assertIsNotNone(ret_prep.request)
        ret_comp = ret_handler.complete(
            sink, item, ret_effect, ret_prep.request, {"return_refs": ["p1_lib_a", "p1_lib_c"]}
        )
        self.assertIsInstance(ret_comp.intents[0], UnsealTheNecropolisReturnIntent)
        execute_creation_intent(sink, ret_comp.intents[0])

        self.assertEqual(state.cards["l1_a"].zone, "hand")
        self.assertEqual(state.cards["l1_c"].zone, "hand")
        self.assertEqual(state.cards["l1_b"].zone, "graveyard")
        self.assertEqual(len(state.players["p1"].stats[UNSEAL_THE_NECROPOLIS_STATS_KEY]), 1)
        self.assertTrue(any(e.code == UNSEAL_THE_NECROPOLIS_EVENT for e in state.events))

    def test_unseal_return_rejects_noncreature_and_auto_continues_empty_p2_sb_275(self) -> None:
        cards = [
            _make_card("u1", "unseal_1", "Unseal the Necropolis", UNSEAL_ORACLE_ID, "p1", zone="stack", type_line="Instant"),
            _make_card("g1", "gy_spell", "Spell", SPELL_ORACLE_ID, "p1", zone="graveyard", type_line="Sorcery"),
        ]
        state = _make_state(cards, seats=("p1", "p2"))
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("1", "unseal_1", "Unseal the Necropolis", "p1", "u1", [])
        ret_handler = self.registry.handler_for_operation(UNSEAL_THE_NECROPOLIS_RETURN_OP)
        prep = ret_handler.prepare(
            sink, item, {"op": UNSEAL_THE_NECROPOLIS_RETURN_OP, "controller": "p1", "source_ref": "unseal_1"}
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        # Add a creature and verify rejecting noncreature / >2
        c1 = _make_card("c1", "gy_c1", "Bear 1", BEAR_ORACLE_ID, "p1", zone="graveyard")
        c2 = _make_card("c2", "gy_c2", "Bear 2", BEAR_ORACLE_ID, "p1", zone="graveyard")
        c3 = _make_card("c3", "gy_c3", "Bear 3", BEAR_ORACLE_ID, "p1", zone="graveyard")
        for c in (c1, c2, c3):
            state.cards[c.object_id] = c
            state.players["p1"].zones["graveyard"].append(c.object_id)

        prep2 = ret_handler.prepare(
            sink, item, {"op": UNSEAL_THE_NECROPOLIS_RETURN_OP, "controller": "p1", "source_ref": "unseal_1"}
        )
        self.assertIsNotNone(prep2.request)
        with self.assertRaises(SemanticChoiceError):
            ret_handler.complete(
                sink,
                item,
                {"op": UNSEAL_THE_NECROPOLIS_RETURN_OP, "controller": "p1", "source_ref": "unseal_1"},
                prep2.request,
                {"return_refs": ["gy_spell"]},
            )
        with self.assertRaises(SemanticChoiceError):
            ret_handler.complete(
                sink,
                item,
                {"op": UNSEAL_THE_NECROPOLIS_RETURN_OP, "controller": "p1", "source_ref": "unseal_1"},
                prep2.request,
                {"return_refs": ["gy_c1", "gy_c2", "gy_c3"]},
            )

    def test_elrond_scry_puts_counters_up_to_x_p2_sb_275(self) -> None:
        cards = [
            _make_card("el", "elrond_1", "Elrond, Master of Healing", ELROND_ORACLE_ID, "p1", type_line="Legendary Creature — Elf Noble"),
            _make_card("b1", "bear_1", "Bear 1", BEAR_ORACLE_ID, "p1"),
            _make_card("b2", "bear_2", "Bear 2", BEAR_ORACLE_ID, "p2"),
            _make_card("ph", "bear_ph", "Phased Bear", BEAR_ORACLE_ID, "p1", phased_out=True),
        ]
        state = _make_state(cards, seats=("p1", "p2"))
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            "2",
            "trig_scry",
            "Elrond Scry Trigger",
            "p1",
            "el",
            [{"op": ELROND_SCRY_OP, "scry_count": 2}],
            kind="trigger",
        )
        self.assertEqual(legal_battlefield_creatures(sink), ("bear_1", "bear_2", "elrond_1"))
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": ELROND_SCRY_OP, "scry_count": 2}
        )
        handler = self.registry.handler_for_operation(ELROND_SCRY_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink, item, bound, prep.request, {"target_refs": ["bear_1", "bear_2", "elrond_1"]}
            )
        comp = handler.complete(
            sink, item, bound, prep.request, {"target_refs": ["bear_1", "bear_2"]}
        )
        self.assertIsInstance(comp.intents[0], ElrondScryCountersIntent)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(state.cards["b1"].counters.get("+1/+1"), 1)
        self.assertEqual(state.cards["b2"].counters.get("+1/+1"), 1)
        self.assertEqual(state.cards["el"].counters.get("+1/+1", 0), 0)
        self.assertTrue(any(e.code == ELROND_SCRY_EVENT for e in state.events))
        self.assertEqual(len(state.players["p1"].stats[ELROND_STATS_KEY]), 1)

    def test_elrond_target_with_counter_may_draw_p2_sb_275(self) -> None:
        cards = [
            _make_card("el", "elrond_1", "Elrond, Master of Healing", ELROND_ORACLE_ID, "p1", type_line="Legendary Creature — Elf Noble"),
            _make_card("b1", "bear_counter", "Counter Bear", BEAR_ORACLE_ID, "p1", counters={"+1/+1": 1}),
            _make_card("b2", "bear_plain", "Plain Bear", BEAR_ORACLE_ID, "p1"),
            _make_card("d1", "lib_card", "Drawn Spell", SPELL_ORACLE_ID, "p1", zone="library", type_line="Instant"),
        ]
        state = _make_state(cards, seats=("p1", "p2"))
        sink = _FakeSink(state, self.db)
        handler = self.registry.handler_for_operation(ELROND_TARGET_OP)
        item = _make_stack_item("3", "trig_target", "Elrond Target Trigger", "p1", "el", [], kind="trigger")

        # Self-targeting does not trigger draw
        prep_self = handler.prepare(
            sink,
            item,
            {
                "op": ELROND_TARGET_OP,
                "controller": "p1",
                "source_ref": "elrond_1",
                "target_ref": "bear_counter",
                "targeting_controller": "p1",
            },
        )
        self.assertIsNone(prep_self.request)
        self.assertIsNotNone(prep_self.auto_continue)

        # Creature without +1/+1 counter does not trigger draw
        prep_plain = handler.prepare(
            sink,
            item,
            {
                "op": ELROND_TARGET_OP,
                "controller": "p1",
                "source_ref": "elrond_1",
                "target_ref": "bear_plain",
                "targeting_controller": "p2",
            },
        )
        self.assertIsNone(prep_plain.request)
        self.assertIsNotNone(prep_plain.auto_continue)

        # Opponent targeting creature with +1/+1 counter offers optional draw
        effect = {
            "op": ELROND_TARGET_OP,
            "controller": "p1",
            "source_ref": "elrond_1",
            "target_ref": "bear_counter",
            "targeting_controller": "p2",
        }
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, effect, prep.request, {"draw": "yes"})
        self.assertIsInstance(comp.intents[0], ElrondTargetDrawIntent)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(state.cards["d1"].zone, "hand")
        self.assertTrue(any(e.code == ELROND_TARGET_EVENT for e in state.events))
        self.assertEqual(len(state.players["p1"].stats[ELROND_STATS_KEY]), 1)


if __name__ == "__main__":
    unittest.main()
