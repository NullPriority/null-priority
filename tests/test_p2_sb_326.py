"""Unit tests for P2 Stage B batch ``p2-sb-326`` (``p2-b7-26``):
- Sarkhan's Unsealing (c27c9514-7b5a-461a-a109-f8abafd83523)
- Settle the Score (2f18bb2d-249f-4d7a-a0f7-8a285d365777)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_sarkhan_settle_runtime import (
    SARKHANS_UNSEALING_4_6_CAPABILITY,
    SARKHANS_UNSEALING_4_6_OP,
    SARKHANS_UNSEALING_7_PLUS_CAPABILITY,
    SARKHANS_UNSEALING_7_PLUS_OP,
    SETTLE_THE_SCORE_CAPABILITY,
    SETTLE_THE_SCORE_OP,
    matches_sarkhans_unsealing_power_4_6,
    matches_sarkhans_unsealing_power_7_plus,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

SARKHANS_UNSEALING_OID = "c27c9514-7b5a-461a-a109-f8abafd83523"
SETTLE_THE_SCORE_OID = "2f18bb2d-249f-4d7a-a0f7-8a285d365777"
GRIZZLY_BEARS_OID = "00000000-0000-0000-0000-000000000001"
HILL_GIANT_OID = "00000000-0000-0000-0000-000000000002"
GIGANTOSAURUS_OID = "00000000-0000-0000-0000-000000000003"
PLANESWALKER_OID = "00000000-0000-0000-0000-000000000004"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in seats
    }
    return GameState(
        game_id="test-p2-sb-326",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    object_id: str,
    oracle_id: str,
    name: str,
    owner: str,
    controller: str,
    zone: str,
    annotations: dict | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=f"ref-{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[controller if zone == "battlefield" else owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    stack_id: str,
    controller: str,
    source_object_id: str,
    label: str,
    effects: list[dict],
    context_extra: dict | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=f"stack-{stack_id}", stack_id=stack_id, label=label, kind="ability",
        controller=controller, source_object_id=source_object_id,
        effects=effects, extra_context=context_extra,
    )


class TestP2Sb326(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_326(self) -> None:
        spec_path = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_26.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        unsealing_db = self.card_db.by_oracle_id(SARKHANS_UNSEALING_OID)
        self.assertIsNotNone(unsealing_db)
        settle_db = self.card_db.by_oracle_id(SETTLE_THE_SCORE_OID)
        self.assertIsNotNone(settle_db)

        unsealing_lines = [line.strip() for line in unsealing_db.oracle_text.splitlines() if line.strip()]
        self.assertEqual(
            [n["match"]["exact_material"] for n in spec["handlers"][0]["nodes"]],
            unsealing_lines,
        )
        self.assertEqual(
            spec["handlers"][1]["nodes"][0]["match"]["exact_material"],
            settle_db.oracle_text.strip(),
        )

        registry = default_semantic_choice_registry()
        h_4_6 = registry.handler_for_operation(SARKHANS_UNSEALING_4_6_OP)
        h_7 = registry.handler_for_operation(SARKHANS_UNSEALING_7_PLUS_OP)
        h_settle = registry.handler_for_operation(SETTLE_THE_SCORE_OP)
        self.assertEqual(h_4_6.capability, SARKHANS_UNSEALING_4_6_CAPABILITY)
        self.assertEqual(h_7.capability, SARKHANS_UNSEALING_7_PLUS_CAPABILITY)
        self.assertEqual(h_settle.capability, SETTLE_THE_SCORE_CAPABILITY)

    def test_sarkhans_unsealing_power_predicates_p2_sb_326(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        small = _add_card(
            state, "c1", GRIZZLY_BEARS_OID, "Grizzly Bears", "p1", "p1", "stack",
            annotations={"type_line": "Creature — Bear", "power": "2"},
        )
        mid = _add_card(
            state, "c2", HILL_GIANT_OID, "Hill Giant", "p1", "p1", "stack",
            annotations={"type_line": "Creature — Giant", "power": "4"},
        )
        mid6 = _add_card(
            state, "c3", HILL_GIANT_OID, "Big Giant", "p1", "p1", "stack",
            annotations={"type_line": "Creature — Giant", "power": "6"},
        )
        huge = _add_card(
            state, "c4", GIGANTOSAURUS_OID, "Gigantosaurus", "p1", "p1", "stack",
            annotations={"type_line": "Creature — Dinosaur", "power": "10"},
        )
        non_creature = _add_card(
            state, "c5", SETTLE_THE_SCORE_OID, "Settle the Score", "p1", "p1", "stack",
            annotations={"type_line": "Sorcery", "power": "5"},
        )

        self.assertFalse(matches_sarkhans_unsealing_power_4_6(sink, small))
        self.assertTrue(matches_sarkhans_unsealing_power_4_6(sink, mid))
        self.assertTrue(matches_sarkhans_unsealing_power_4_6(sink, mid6))
        self.assertFalse(matches_sarkhans_unsealing_power_4_6(sink, huge))
        self.assertFalse(matches_sarkhans_unsealing_power_4_6(sink, non_creature))

        self.assertFalse(matches_sarkhans_unsealing_power_7_plus(sink, small))
        self.assertFalse(matches_sarkhans_unsealing_power_7_plus(sink, mid))
        self.assertFalse(matches_sarkhans_unsealing_power_7_plus(sink, mid6))
        self.assertTrue(matches_sarkhans_unsealing_power_7_plus(sink, huge))
        self.assertFalse(matches_sarkhans_unsealing_power_7_plus(sink, non_creature))

    def test_sarkhans_unsealing_power_4_6_deals_4_any_target_p2_sb_326(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)
        _add_card(state, "u1", SARKHANS_UNSEALING_OID, "Sarkhan's Unsealing", "p1", "p1", "battlefield")
        creature = _add_card(
            state, "cr1", HILL_GIANT_OID, "Hill Giant", "p2", "p2", "battlefield",
            annotations={"type_line": "Creature — Giant", "power": "3", "toughness": "3"},
        )
        pw = _add_card(
            state, "pw1", PLANESWALKER_OID, "Chandra", "p2", "p2", "battlefield",
            annotations={"type_line": "Legendary Planeswalker — Chandra"},
            counters={"loyalty": 5},
        )
        state.players["p2"].life = 20

        item = _make_stack_item(
            "1", "p1", "u1", "Sarkhan's Unsealing",
            [{"op": SARKHANS_UNSEALING_4_6_OP}],
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": SARKHANS_UNSEALING_4_6_OP}
        )
        handler = default_semantic_choice_registry().handler_for_operation(SARKHANS_UNSEALING_4_6_OP)

        prep = handler.prepare(sink, bound_item, bound_effect)
        self.assertIsNotNone(prep.request)
        self.assertIn("player:p2", prep.request.choice.legal_values)
        self.assertIn(creature.ref, prep.request.choice.legal_values)
        self.assertIn(pw.ref, prep.request.choice.legal_values)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, bound_item, bound_effect, prep.request, {"target": "illegal-ref"})

        # Target player
        comp_player = handler.complete(sink, bound_item, bound_effect, prep.request, {"target": "player:p2"})
        execute_creation_intent(sink, comp_player.intents[0])
        self.assertEqual(state.players["p2"].life, 16)

        # Target creature
        comp_creature = handler.complete(sink, bound_item, bound_effect, prep.request, {"target": creature.ref})
        execute_creation_intent(sink, comp_creature.intents[0])
        self.assertEqual(creature.marked_damage, 4)

        # Target planeswalker
        comp_pw = handler.complete(sink, bound_item, bound_effect, prep.request, {"target": pw.ref})
        execute_creation_intent(sink, comp_pw.intents[0])
        self.assertEqual(pw.counters["loyalty"], 1)

    def test_sarkhans_unsealing_power_7_plus_hits_each_opponent_and_board_p2_sb_326(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        sink = _FakeSink(state, self.card_db)
        _add_card(state, "u1", SARKHANS_UNSEALING_OID, "Sarkhan's Unsealing", "p1", "p1", "battlefield")
        state.players["p1"].life = 20
        state.players["p2"].life = 20
        state.players["p3"].life = 15

        own_cr = _add_card(
            state, "p1_cr", GRIZZLY_BEARS_OID, "Grizzly Bears", "p1", "p1", "battlefield",
            annotations={"type_line": "Creature — Bear"},
        )
        p2_cr = _add_card(
            state, "p2_cr", HILL_GIANT_OID, "Hill Giant", "p2", "p2", "battlefield",
            annotations={"type_line": "Creature — Giant"},
        )
        p3_pw = _add_card(
            state, "p3_pw", PLANESWALKER_OID, "Jace", "p3", "p3", "battlefield",
            annotations={"type_line": "Legendary Planeswalker — Jace"},
            counters={"loyalty": 3},
        )
        p2_pw_cr = _add_card(
            state, "p2_pw_cr", PLANESWALKER_OID, "Gideon", "p2", "p2", "battlefield",
            annotations={"type_line": "Legendary Creature Planeswalker — Gideon"},
            counters={"loyalty": 6},
        )

        item = _make_stack_item(
            "2", "p1", "u1", "Sarkhan's Unsealing",
            [{"op": SARKHANS_UNSEALING_7_PLUS_OP}],
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": SARKHANS_UNSEALING_7_PLUS_OP}
        )
        handler = default_semantic_choice_registry().handler_for_operation(SARKHANS_UNSEALING_7_PLUS_OP)
        prep = handler.prepare(sink, bound_item, bound_effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        comp = handler.complete(sink, bound_item, bound_effect, prep.request, None)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(state.players["p1"].life, 20)
        self.assertEqual(state.players["p2"].life, 16)
        self.assertEqual(state.players["p3"].life, 11)
        self.assertEqual(own_cr.marked_damage, 0)
        self.assertEqual(p2_cr.marked_damage, 4)
        self.assertEqual(p3_pw.counters["loyalty"], 0)
        self.assertEqual(p2_pw_cr.marked_damage, 4)
        self.assertEqual(p2_pw_cr.counters["loyalty"], 2)

    def test_settle_the_score_exiles_and_adds_two_loyalty_p2_sb_326(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)
        _add_card(state, "s1", SETTLE_THE_SCORE_OID, "Settle the Score", "p1", "p1", "stack")
        opp_cr = _add_card(
            state, "cr1", HILL_GIANT_OID, "Hill Giant", "p2", "p2", "battlefield",
            annotations={"type_line": "Creature — Giant"},
        )
        pw1 = _add_card(
            state, "pw1", PLANESWALKER_OID, "Liliana", "p1", "p1", "battlefield",
            annotations={"type_line": "Legendary Planeswalker — Liliana"},
            counters={"loyalty": 3},
        )
        opp_pw = _add_card(
            state, "pw2", PLANESWALKER_OID, "Ajani", "p2", "p2", "battlefield",
            annotations={"type_line": "Legendary Planeswalker — Ajani"},
            counters={"loyalty": 4},
        )

        item = _make_stack_item(
            "3", "p1", "s1", "Settle the Score",
            [{"op": SETTLE_THE_SCORE_OP, "target_creature_ref": opp_cr.ref}],
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": SETTLE_THE_SCORE_OP, "target_creature_ref": opp_cr.ref}
        )
        handler = default_semantic_choice_registry().handler_for_operation(SETTLE_THE_SCORE_OP)
        prep = handler.prepare(sink, bound_item, bound_effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (pw1.ref,))
        self.assertNotIn(opp_pw.ref, prep.request.choice.legal_refs)

        comp = handler.complete(sink, bound_item, bound_effect, prep.request, {"planeswalker_ref": pw1.ref})
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(opp_cr.zone, "exile")
        self.assertIn(opp_cr.object_id, state.players["p2"].zones["exile"])
        self.assertNotIn(opp_cr.object_id, state.players["p2"].zones["battlefield"])
        self.assertEqual(pw1.counters["loyalty"], 5)
        self.assertEqual(opp_pw.counters["loyalty"], 4)

    def test_settle_the_score_without_planeswalker_auto_continues_p2_sb_326(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)
        _add_card(state, "s1", SETTLE_THE_SCORE_OID, "Settle the Score", "p1", "p1", "stack")
        opp_cr = _add_card(
            state, "cr1", HILL_GIANT_OID, "Hill Giant", "p2", "p2", "battlefield",
            annotations={"type_line": "Creature — Giant"},
        )

        item = _make_stack_item(
            "4", "p1", "s1", "Settle the Score",
            [{"op": SETTLE_THE_SCORE_OP, "target_creature_ref": opp_cr.ref}],
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": SETTLE_THE_SCORE_OP, "target_creature_ref": opp_cr.ref}
        )
        handler = default_semantic_choice_registry().handler_for_operation(SETTLE_THE_SCORE_OP)
        prep = handler.prepare(sink, bound_item, bound_effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        comp = handler.complete(sink, bound_item, bound_effect, prep.request, None)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(opp_cr.zone, "exile")


if __name__ == "__main__":
    unittest.main()
