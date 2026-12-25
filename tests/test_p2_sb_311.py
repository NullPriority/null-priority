"""Unit tests for P2 Stage B batch ``p2-sb-311`` (``p2-b7-11``):
- Farideh's Fireball
- Flunk
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.rules.die_roll_occurrence import plan_fixed_die_roll
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_farideh_flunk_runtime import (
    FARIDEHS_FIREBALL_OP,
    FARIDEHS_FIREBALL_STATS_KEY,
    FLUNK_OP,
    FLUNK_STATS_KEY,
    bind_p2_b7_11_effect,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

_FARIDEH_OID = "927d74c4-afe0-4856-9a02-c3fca9535c2f"
_FLUNK_OID = "5cd99378-e8e2-43fe-80fc-13d680746a4a"
_BEAR_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_JACE_OID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
_PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any], **_kw: Any) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(seed: int = 1, seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.life = 40
        ps.zones.setdefault("battlefield", [])
        ps.zones.setdefault("hand", [])
        ps.zones.setdefault("stack", [])
        ps.zones.setdefault("graveyard", [])
        players[seat] = ps
    cfg = GameConfig(seed=seed)
    return GameState(
        game_id="test-p2-sb-311",
        config=cfg,
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: "deck" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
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
    zone: str,
    owner: str,
    controller: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[owner if zone == "hand" else ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, op: str, source_object_id: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=ref,
        label=op,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"player": "$controller"},
    )


def _find_seed_for_range(source_ref: str, seat: str, low: int, high: int) -> tuple[int, int]:
    key = f"{source_ref}|0"
    for seed in range(0, 500):
        val = plan_fixed_die_roll(20, seed=seed, instruction_key=key, seat=seat).single_result
        if low <= val <= high:
            return seed, val
    raise AssertionError(f"Could not find seed rolling in [{low}, {high}]")


class TestP2Sb311(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()
        spec_path = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_11.json"
        cls.spec = json.loads(spec_path.read_text(encoding="utf-8"))

    def test_wire_spec_matches_db_oracle_text_p2_sb_311(self) -> None:
        handlers = {h["card_name"]: h for h in self.spec["handlers"]}
        self.assertEqual(set(handlers), {"Farideh's Fireball", "Flunk"})
        for oid, name in ((_FARIDEH_OID, "Farideh's Fireball"), (_FLUNK_OID, "Flunk")):
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = handlers[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            exact = handler["nodes"][0]["match"]["exact_material"]
            self.assertEqual(exact, rec.oracle_text)

    def test_registry_wires_both_handlers_p2_sb_311(self) -> None:
        self.assertIsNotNone(self.registry.handler_for_operation(FARIDEHS_FIREBALL_OP))
        self.assertIsNotNone(self.registry.handler_for_operation(FLUNK_OP))

    def test_faridehs_fireball_auto_continues_without_targets_p2_sb_311(self) -> None:
        state = _make_state(seed=1)
        _add_card(
            state,
            object_id="land1",
            ref="ref-land1",
            oracle_id=_PLAINS_OID,
            printed_name="Plains",
            zone="battlefield",
            owner="p2",
        )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("stk-ff-empty", "p1", FARIDEHS_FIREBALL_OP, "ff-1")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FARIDEHS_FIREBALL_OP})
        handler = self.registry.handler_for_operation(FARIDEHS_FIREBALL_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_faridehs_fireball_roll_1_to_9_damages_each_player_p2_sb_311(self) -> None:
        source_ref = "stk-ff-low"
        seed, expected_roll = _find_seed_for_range(source_ref, "p1", 1, 9)
        state = _make_state(seed=seed)
        bear = _add_card(
            state,
            object_id="bear1",
            ref="ref-bear1",
            oracle_id=_BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        _add_card(
            state,
            object_id="land1",
            ref="ref-land1",
            oracle_id=_PLAINS_OID,
            printed_name="Plains",
            zone="battlefield",
            owner="p2",
        )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(source_ref, "p1", FARIDEHS_FIREBALL_OP, "ff-low")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FARIDEHS_FIREBALL_OP})
        handler = self.registry.handler_for_operation(FARIDEHS_FIREBALL_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(tuple(prep.request.choice.legal_refs), ("ref-bear1",))
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": "ref-bear1"})
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertEqual(bear.marked_damage, 5)
        self.assertEqual(res["d20_result"], expected_roll)
        self.assertEqual(res["branch"], "1-9_each_player")
        self.assertEqual(state.players["p1"].life, 38)
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(state.players["p3"].life, 38)
        self.assertEqual(len(state.players["p1"].stats[FARIDEHS_FIREBALL_STATS_KEY]), 1)

    def test_faridehs_fireball_roll_10_to_20_damages_each_opponent_and_planeswalker_p2_sb_311(self) -> None:
        source_ref = "stk-ff-high"
        seed, expected_roll = _find_seed_for_range(source_ref, "p1", 10, 20)
        state = _make_state(seed=seed)
        jace = _add_card(
            state,
            object_id="jace1",
            ref="ref-jace1",
            oracle_id=_JACE_OID,
            printed_name="Jace Beleren",
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 6},
        )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(source_ref, "p1", FARIDEHS_FIREBALL_OP, "ff-high")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FARIDEHS_FIREBALL_OP})
        handler = self.registry.handler_for_operation(FARIDEHS_FIREBALL_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertEqual(tuple(prep.request.choice.legal_refs), ("ref-jace1",))
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": "ref-jace1"})
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertEqual(jace.counters["loyalty"], 1)
        self.assertEqual(res["loyalty_removed"], 5)
        self.assertEqual(res["d20_result"], expected_roll)
        self.assertEqual(res["branch"], "10-20_each_opponent")
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(state.players["p3"].life, 38)

    def test_faridehs_fireball_fizzles_when_target_leaves_p2_sb_311(self) -> None:
        state = _make_state(seed=1)
        bear = _add_card(
            state,
            object_id="bear1",
            ref="ref-bear1",
            oracle_id=_BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("stk-ff-fiz", "p1", FARIDEHS_FIREBALL_OP, "ff-fiz")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FARIDEHS_FIREBALL_OP})
        handler = self.registry.handler_for_operation(FARIDEHS_FIREBALL_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": "ref-bear1"})
        bear.zone = "graveyard"
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(res["fizzled"])
        self.assertIsNone(res["d20_result"])
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 40)

    def test_flunk_excludes_noncreatures_and_auto_continues_p2_sb_311(self) -> None:
        state = _make_state(seed=1)
        _add_card(
            state,
            object_id="jace1",
            ref="ref-jace1",
            oracle_id=_JACE_OID,
            printed_name="Jace Beleren",
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 3},
        )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("stk-fl-empty", "p1", FLUNK_OP, "fl-empty")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FLUNK_OP})
        handler = self.registry.handler_for_operation(FLUNK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_flunk_applies_minus_x_based_on_target_controller_hand_p2_sb_311(self) -> None:
        state = _make_state(seed=1)
        bear = _add_card(
            state,
            object_id="bear1",
            ref="ref-bear1",
            oracle_id=_BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        for idx in range(3):
            _add_card(
                state,
                object_id=f"h{idx}",
                ref=f"ref-h{idx}",
                oracle_id=_ISLAND_OID,
                printed_name="Island",
                zone="hand",
                owner="p2",
            )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("stk-fl-3", "p1", FLUNK_OP, "fl-3")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FLUNK_OP})
        handler = self.registry.handler_for_operation(FLUNK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertEqual(tuple(prep.request.choice.legal_refs), ("ref-bear1",))
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": "ref-bear1"})
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["hand_size"], 3)
        self.assertEqual(res["x_value"], 4)
        self.assertEqual(res["power_delta"], -4)
        self.assertEqual(res["toughness_delta"], -4)
        self.assertEqual(bear.annotations["power_mod"], -4)
        self.assertEqual(bear.annotations["toughness_mod"], -4)
        self.assertEqual(len(state.players["p1"].stats[FLUNK_STATS_KEY]), 1)

    def test_flunk_clamps_negative_x_to_zero_when_hand_exceeds_7_p2_sb_311(self) -> None:
        state = _make_state(seed=1)
        bear = _add_card(
            state,
            object_id="bear1",
            ref="ref-bear1",
            oracle_id=_BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        for idx in range(8):
            _add_card(
                state,
                object_id=f"h{idx}",
                ref=f"ref-h{idx}",
                oracle_id=_ISLAND_OID,
                printed_name="Island",
                zone="hand",
                owner="p2",
            )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("stk-fl-8", "p1", FLUNK_OP, "fl-8")
        bound = bind_p2_b7_11_effect(sink, item, {"op": FLUNK_OP})
        handler = self.registry.handler_for_operation(FLUNK_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": "ref-bear1"})
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["hand_size"], 8)
        self.assertEqual(res["x_value"], 0)
        self.assertEqual(bear.annotations["power_mod"], 0)
        self.assertEqual(bear.annotations["toughness_mod"], 0)


if __name__ == "__main__":
    unittest.main()
