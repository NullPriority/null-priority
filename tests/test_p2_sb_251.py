"""Unit tests for P2 Stage B batch ``p2-sb-251`` (bundle ``p2-b6-11``).

Cards covered:
1. Whirlwind Denial (``ba9e129d-a3cf-431c-93af-f2e4902d40a0``)
2. Flame Spill (``de6ebf55-f1df-4c3c-bba5-8655b7daf488``)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_whirlwind_flame_runtime import (
    FLAME_SPILL_NAME,
    FLAME_SPILL_OP,
    FLAME_SPILL_ORACLE_ID,
    WHIRLWIND_DENIAL_NAME,
    WHIRLWIND_DENIAL_OP,
    WHIRLWIND_DENIAL_ORACLE_ID,
    FlameSpillIntent,
    WhirlwindDenialItemIntent,
    opponent_stack_item_refs,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


class _MiniSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
        "p3": PlayerState(seat="p3", name="p3", in_game=True),
    }
    players["p1"].life = 40
    players["p2"].life = 40
    players["p3"].life = 40
    return GameState(
        game_id="test-p2-sb-251",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2", "p3"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2", "p3": "d3"},
        commander_oracle_ids={"p1": [], "p2": [], "p3": []},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    toughness: int | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ann: dict = {}
    if type_line:
        ann["type_line"] = type_line
    if toughness is not None:
        ann["toughness"] = toughness
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    state.cards[object_id] = card
    zone_list = state.players[card.controller].zones.setdefault(zone, [])
    if object_id not in zone_list:
        zone_list.append(object_id)
    return card


class TestP2Sb251(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_p2_sb_251(self) -> None:
        spec_path = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_11.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {WHIRLWIND_DENIAL_NAME, FLAME_SPILL_NAME})

        for name, oracle_id in (
            (WHIRLWIND_DENIAL_NAME, WHIRLWIND_DENIAL_ORACLE_ID),
            (FLAME_SPILL_NAME, FLAME_SPILL_ORACLE_ID),
        ):
            rec = self.card_db.lookup(name)
            self.assertEqual(rec.oracle_id, oracle_id)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            exact = handler["nodes"][0]["match"]["exact_material"]
            self.assertEqual(exact, rec.oracle_text)

    def test_registry_wires_both_ops_p2_sb_251(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertIn(WHIRLWIND_DENIAL_OP, reg.operations)
        self.assertIn(FLAME_SPILL_OP, reg.operations)
        self.assertIsNotNone(reg.handler_for_operation(WHIRLWIND_DENIAL_OP))
        self.assertIsNotNone(reg.handler_for_operation(FLAME_SPILL_OP))

    def test_whirlwind_denial_counters_unpaid_and_keeps_paid_p2_sb_251(self) -> None:
        state = _make_state()
        sink = _MiniSink(state, self.card_db)

        wd_item = StackItem(
            ref="stk-wd",
            stack_id="1",
            label=WHIRLWIND_DENIAL_NAME,
            kind="spell",
            controller="p1",
            source_object_id="oid-wd",
            context={"effects": [{"op": WHIRLWIND_DENIAL_OP}]},
        )
        p1_spell = StackItem(
            ref="stk-p1-own",
            stack_id="2",
            label="Own Spell",
            kind="spell",
            controller="p1",
            source_object_id="oid-p1-own",
            context={"effects": []},
        )
        p2_card = _add_card(
            state,
            object_id="oid-p2-spell",
            ref="card-p2-spell",
            oracle_id=FLAME_SPILL_ORACLE_ID,
            name="P2 Spell",
            zone="stack",
            owner="p2",
        )
        p2_spell = StackItem(
            ref="stk-p2-spell",
            stack_id="3",
            label="P2 Spell",
            kind="spell",
            controller="p2",
            source_object_id=p2_card.object_id,
            context={"effects": []},
        )
        p3_ability = StackItem(
            ref="stk-p3-ab",
            stack_id="4",
            label="P3 Trigger",
            kind="triggered_ability",
            controller="p3",
            source_object_id="oid-p3-src",
            card_object_id=None,
            context={"effects": []},
        )
        state.stack = [p1_spell, p2_spell, p3_ability, wd_item]
        # p3 can pay {4}, p2 cannot.
        state.players["p3"].mana_pool = {"C": 4}

        refs = opponent_stack_item_refs(sink, "p1", source_ref="stk-wd")
        self.assertEqual(set(refs), {"stk-p2-spell", "stk-p3-ab"})
        self.assertNotIn("stk-p1-own", refs)
        self.assertNotIn("stk-wd", refs)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(WHIRLWIND_DENIAL_OP)
        effect = {"op": WHIRLWIND_DENIAL_OP, "controller": "p1", "source_ref": "stk-wd"}

        prep1 = handler.prepare(sink, wd_item, effect)
        self.assertIsNotNone(prep1.request)
        first_ref = prep1.request.public_context["target_stack_ref"]
        self.assertEqual(first_ref, "stk-p2-spell")
        self.assertEqual(prep1.request.choice.legal_values, ("decline",))
        comp1 = handler.complete(sink, wd_item, prep1.continuation_effect, prep1.request, "decline")
        self.assertEqual(len(comp1.intents), 1)
        self.assertIsInstance(comp1.intents[0], WhirlwindDenialItemIntent)
        self.assertEqual(len(comp1.prepend_effects), 1)
        execute_creation_intent(sink, comp1.intents[0])

        # p2's spell countered and moved to p2's graveyard.
        self.assertEqual(p2_card.zone, "graveyard")
        self.assertNotIn(p2_spell, state.stack)

        # Next effect asks p3, who can pay {4}.
        prep2 = handler.prepare(sink, wd_item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["target_stack_ref"], "stk-p3-ab")
        self.assertEqual(prep2.request.choice.legal_values, ("pay", "decline"))
        comp2 = handler.complete(sink, wd_item, prep2.continuation_effect, prep2.request, "pay")
        self.assertEqual(len(comp2.prepend_effects), 0)
        execute_creation_intent(sink, comp2.intents[0])

        # p3 paid {4}, so p3's ability stays on the stack and mana is spent.
        self.assertIn(p3_ability, state.stack)
        self.assertEqual(sum(state.players["p3"].mana_pool.values()), 0)

    def test_flame_spill_deals_excess_to_controller_p2_sb_251(self) -> None:
        state = _make_state()
        sink = _MiniSink(state, self.card_db)

        bear = _add_card(
            state,
            object_id="oid-bear",
            ref="card-bear",
            oracle_id=FLAME_SPILL_ORACLE_ID,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            toughness=2,
            marked_damage=0,
        )
        item = StackItem(
            ref="stk-fs",
            stack_id="10",
            label=FLAME_SPILL_NAME,
            kind="spell",
            controller="p1",
            source_object_id="oid-fs",
            context={"effects": [{"op": FLAME_SPILL_OP}]},
        )
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(FLAME_SPILL_OP)
        effect = {"op": FLAME_SPILL_OP, "controller": "p1", "source_ref": "stk-fs"}

        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIn("card-bear", prep.request.choice.legal_refs)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, "card-bear")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], FlameSpillIntent)

        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["damage_to_creature"], 2)
        self.assertEqual(details["damage_to_controller"], 2)
        self.assertEqual(bear.marked_damage, 2)
        self.assertEqual(state.players["p2"].life, 38)

    def test_flame_spill_no_excess_on_big_creature_p2_sb_251(self) -> None:
        state = _make_state()
        sink = _MiniSink(state, self.card_db)

        giant = _add_card(
            state,
            object_id="oid-giant",
            ref="card-giant",
            oracle_id=FLAME_SPILL_ORACLE_ID,
            name="Giant",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Giant",
            toughness=6,
            marked_damage=0,
        )
        intent = FlameSpillIntent(
            controller="p1",
            source_ref="stk-fs",
            target_ref="card-giant",
            damage=4,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["damage_to_creature"], 4)
        self.assertEqual(details["damage_to_controller"], 0)
        self.assertEqual(giant.marked_damage, 4)
        self.assertEqual(state.players["p2"].life, 40)

    def test_flame_spill_with_existing_marked_damage_p2_sb_251(self) -> None:
        state = _make_state()
        sink = _MiniSink(state, self.card_db)

        damaged = _add_card(
            state,
            object_id="oid-dmg",
            ref="card-dmg",
            oracle_id=FLAME_SPILL_ORACLE_ID,
            name="Wounded Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            toughness=2,
            marked_damage=1,
        )
        intent = FlameSpillIntent(
            controller="p1",
            source_ref="stk-fs",
            target_ref="card-dmg",
            damage=4,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["damage_to_creature"], 1)
        self.assertEqual(details["damage_to_controller"], 3)
        self.assertEqual(damaged.marked_damage, 2)
        self.assertEqual(state.players["p2"].life, 37)

    def test_stack_effect_binding_symbol_present_p2_sb_251(self) -> None:
        self.assertTrue(callable(_bind_original_occurrence_result))


if __name__ == "__main__":
    unittest.main()
