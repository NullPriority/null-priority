"""Tests for P2 Stage B batch ``p2-sb-250`` (bundle ``p2-b6-10``).

Covers:
1. Insatiable Appetite (``53570a4e-a750-4776-bc52-0025cd510a35``)
2. Killing Glare (``7b47891f-130a-4d76-b262-53f5e3bb6b95``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_insatiable_killing_runtime import (
    INSATIABLE_APPETITE_DECLINE,
    INSATIABLE_APPETITE_EVENT,
    INSATIABLE_APPETITE_FOOD_OP,
    INSATIABLE_APPETITE_OP,
    INSATIABLE_APPETITE_STATS_KEY,
    KILLING_GLARE_EVENT,
    KILLING_GLARE_OP,
    InsatiableAppetiteIntent,
    KillingGlareIntent,
    _effective_int_stat,
    legal_battlefield_creatures,
    legal_controlled_foods,
    legal_killing_glare_targets,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

INSATIABLE_APPETITE_ORACLE_ID = "53570a4e-a750-4776-bc52-0025cd510a35"
KILLING_GLARE_ORACLE_ID = "7b47891f-130a-4d76-b262-53f5e3bb6b95"
BEAR_ORACLE_ID = "00000000-0000-0000-0000-000000000101"
FOOD_ORACLE_ID = "00000000-0000-0000-0000-000000000102"
BIG_CREATURE_ORACLE_ID = "00000000-0000-0000-0000-000000000103"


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


def _make_state(cards: list[CardInstance], *, turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    card_map: dict[str, CardInstance] = {}
    for c in cards:
        card_map[c.object_id] = c
        players[c.controller].zones.setdefault(c.zone, []).append(c.object_id)
    return GameState(
        game_id="test_p2_sb_250",
        config=GameConfig(seed=250),
        players=players,
        turn_order=["p1", "p2"],
        cards=card_map,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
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
    power: int | None = 2,
    toughness: int | None = 2,
    keywords: tuple[str, ...] = (),
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if keywords:
        ann["keywords"] = list(keywords)
    return CardInstance(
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


def _make_stack_item(
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    op: str,
    *,
    extra_context: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": [{"op": op, "controller": controller, "source_ref": ref}]}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=stack_id,
        context=ctx,
    )


class TestP2Sb250(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_250(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_10.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Insatiable Appetite", by_name)
        self.assertIn("Killing Glare", by_name)

        for name, oracle_id in (
            ("Insatiable Appetite", INSATIABLE_APPETITE_ORACLE_ID),
            ("Killing Glare", KILLING_GLARE_ORACLE_ID),
        ):
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, oracle_id)
            expected_text = rec.oracle_text.strip()
            actual_text = by_name[name]["nodes"][0]["match"]["exact_material"]
            self.assertEqual(actual_text, expected_text)

        self.assertIn(INSATIABLE_APPETITE_OP, self.registry.operations)
        self.assertIn(INSATIABLE_APPETITE_FOOD_OP, self.registry.operations)
        self.assertIn(KILLING_GLARE_OP, self.registry.operations)

    def test_stack_effect_binding_p2_sb_250(self) -> None:
        item_ia = _make_stack_item("s1", "stk_ia", "Insatiable Appetite", "p1", INSATIABLE_APPETITE_OP)
        _, bound_ia = _bind_original_occurrence_result(
            SimpleNamespace(), item_ia, {"op": INSATIABLE_APPETITE_OP}
        )
        self.assertEqual(bound_ia["op"], INSATIABLE_APPETITE_OP)
        self.assertEqual(bound_ia["controller"], "p1")

        item_kg = _make_stack_item(
            "s2",
            "stk_kg",
            "Killing Glare",
            "p1",
            KILLING_GLARE_OP,
            extra_context={"x_value": 4},
        )
        _, bound_kg = _bind_original_occurrence_result(
            SimpleNamespace(), item_kg, {"op": KILLING_GLARE_OP}
        )
        self.assertEqual(bound_kg["op"], KILLING_GLARE_OP)
        self.assertEqual(bound_kg["x_value"], 4)

    def test_insatiable_appetite_sacrifice_food_gives_plus_5_p2_sb_250(self) -> None:
        bear = _make_card("1", "obj_bear", "Grizzly Bears", BEAR_ORACLE_ID, "p1", power=2, toughness=2)
        food = _make_card(
            "2",
            "obj_food",
            "Food",
            FOOD_ORACLE_ID,
            "p1",
            type_line="Artifact — Food",
            power=None,
            toughness=None,
        )
        opp_food = _make_card(
            "3",
            "obj_opp_food",
            "Food",
            FOOD_ORACLE_ID,
            "p2",
            type_line="Artifact — Food",
            power=None,
            toughness=None,
        )
        state = _make_state([bear, food, opp_food], turn_sequence=4)
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("10", "stk_ia_1", "Insatiable Appetite", "p1", INSATIABLE_APPETITE_OP)

        self.assertEqual(legal_controlled_foods(sink, "p1"), ("obj_food",))
        self.assertEqual(legal_battlefield_creatures(sink), ("obj_bear",))

        target_handler = self.registry.handler_for_operation(INSATIABLE_APPETITE_OP)
        prep_target = target_handler.prepare(sink, item, {"op": INSATIABLE_APPETITE_OP, "controller": "p1", "source_ref": "stk_ia_1"})
        self.assertIsNotNone(prep_target.request)
        comp_target = target_handler.complete(
            sink,
            item,
            {"op": INSATIABLE_APPETITE_OP, "controller": "p1", "source_ref": "stk_ia_1"},
            prep_target.request,
            "obj_bear",
        )
        self.assertEqual(len(comp_target.prepend_effects), 1)
        food_effect = dict(comp_target.prepend_effects[0])
        self.assertEqual(food_effect["op"], INSATIABLE_APPETITE_FOOD_OP)

        food_handler = self.registry.handler_for_operation(INSATIABLE_APPETITE_FOOD_OP)
        prep_food = food_handler.prepare(sink, item, food_effect)
        self.assertEqual(prep_food.request.choice.legal_values, (INSATIABLE_APPETITE_DECLINE, "obj_food"))

        with self.assertRaises(SemanticChoiceError):
            food_handler.complete(sink, item, food_effect, prep_food.request, "obj_opp_food")

        comp_food = food_handler.complete(sink, item, food_effect, prep_food.request, "obj_food")
        self.assertEqual(len(comp_food.intents), 1)
        intent = comp_food.intents[0]
        self.assertIsInstance(intent, InsatiableAppetiteIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["sacrificed_food"])
        self.assertEqual(details["power_delta"], 5)
        self.assertEqual(details["toughness_delta"], 5)
        self.assertEqual(food.zone, "graveyard")
        self.assertEqual(_effective_int_stat(sink, bear, "power"), 7)
        self.assertEqual(_effective_int_stat(sink, bear, "toughness"), 7)
        self.assertEqual(len(state.players["p1"].stats[INSATIABLE_APPETITE_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, INSATIABLE_APPETITE_EVENT)

    def test_insatiable_appetite_decline_or_no_food_gives_plus_3_p2_sb_250(self) -> None:
        bear = _make_card("1", "obj_bear", "Grizzly Bears", BEAR_ORACLE_ID, "p1", power=2, toughness=2)
        state = _make_state([bear], turn_sequence=2)
        sink = _FakeSink(state, self.db)
        item = _make_stack_item("11", "stk_ia_2", "Insatiable Appetite", "p1", INSATIABLE_APPETITE_OP)

        food_effect = {
            "op": INSATIABLE_APPETITE_FOOD_OP,
            "controller": "p1",
            "source_ref": "stk_ia_2",
            "target_creature_ref": "obj_bear",
        }
        food_handler = self.registry.handler_for_operation(INSATIABLE_APPETITE_FOOD_OP)
        prep_food = food_handler.prepare(sink, item, food_effect)
        self.assertEqual(prep_food.request.choice.legal_values, (INSATIABLE_APPETITE_DECLINE,))
        comp_food = food_handler.complete(sink, item, food_effect, prep_food.request, INSATIABLE_APPETITE_DECLINE)
        _, details = execute_creation_intent(sink, comp_food.intents[0])
        self.assertFalse(details["sacrificed_food"])
        self.assertEqual(details["power_delta"], 3)
        self.assertEqual(details["toughness_delta"], 3)
        self.assertEqual(_effective_int_stat(sink, bear, "power"), 5)
        self.assertEqual(_effective_int_stat(sink, bear, "toughness"), 5)

    def test_insatiable_appetite_fizzle_does_not_sacrifice_food_p2_sb_250(self) -> None:
        bear = _make_card("1", "obj_bear", "Grizzly Bears", BEAR_ORACLE_ID, "p1", zone="graveyard", power=2, toughness=2)
        food = _make_card(
            "2",
            "obj_food",
            "Food",
            FOOD_ORACLE_ID,
            "p1",
            type_line="Artifact — Food",
            power=None,
            toughness=None,
        )
        state = _make_state([bear, food], turn_sequence=2)
        sink = _FakeSink(state, self.db)
        intent = InsatiableAppetiteIntent(
            controller="p1",
            source_ref="stk_ia_3",
            target_creature_ref="obj_bear",
            food_ref="obj_food",
            turn_sequence=2,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["sacrificed_food"])
        self.assertEqual(food.zone, "battlefield")

    def test_killing_glare_destroys_creature_power_le_x_p2_sb_250(self) -> None:
        small = _make_card("1", "obj_small", "Grizzly Bears", BEAR_ORACLE_ID, "p2", power=2, toughness=2)
        exact = _make_card("2", "obj_exact", "Hill Giant", BIG_CREATURE_ORACLE_ID, "p2", power=3, toughness=3)
        big = _make_card("3", "obj_big", "Colossus", BIG_CREATURE_ORACLE_ID, "p2", power=5, toughness=5)
        state = _make_state([small, exact, big], turn_sequence=5)
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            "20",
            "stk_kg_1",
            "Killing Glare",
            "p1",
            KILLING_GLARE_OP,
            extra_context={"x_value": 3},
        )

        self.assertEqual(legal_killing_glare_targets(sink, 3), ("obj_exact", "obj_small"))
        handler = self.registry.handler_for_operation(KILLING_GLARE_OP)
        effect = {"op": KILLING_GLARE_OP, "controller": "p1", "source_ref": "stk_kg_1", "x_value": 3}
        prep = handler.prepare(sink, item, effect)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_exact", "obj_small"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "obj_big")

        comp = handler.complete(sink, item, effect, prep.request, "obj_exact")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], KillingGlareIntent)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["destroyed"])
        self.assertEqual(exact.zone, "graveyard")
        self.assertEqual(small.zone, "battlefield")
        self.assertEqual(big.zone, "battlefield")
        self.assertEqual(state.events[-1].code, KILLING_GLARE_EVENT)

    def test_killing_glare_rechecks_power_and_indestructible_p2_sb_250(self) -> None:
        pumped = _make_card("1", "obj_pumped", "Grizzly Bears", BEAR_ORACLE_ID, "p2", power=2, toughness=2)
        indestr = _make_card(
            "2",
            "obj_indestr",
            "Darksteel Myr",
            BEAR_ORACLE_ID,
            "p2",
            power=0,
            toughness=1,
            keywords=("indestructible",),
        )
        state = _make_state([pumped, indestr], turn_sequence=5)
        sink = _FakeSink(state, self.db)

        # Simulate response pump raising effective power above X=2.
        pumped.counters["+1/+1"] = 2
        _, fizzle_details = execute_creation_intent(
            sink,
            KillingGlareIntent(
                controller="p1",
                source_ref="stk_kg_2",
                target_creature_ref="obj_pumped",
                x_value=2,
            ),
        )
        self.assertTrue(fizzle_details["fizzled"])
        self.assertFalse(fizzle_details["destroyed"])
        self.assertEqual(pumped.zone, "battlefield")

        # Indestructible creature is legal target for X=0 but survives destroy.
        _, ind_details = execute_creation_intent(
            sink,
            KillingGlareIntent(
                controller="p1",
                source_ref="stk_kg_3",
                target_creature_ref="obj_indestr",
                x_value=0,
            ),
        )
        self.assertFalse(ind_details["destroyed"])
        self.assertTrue(ind_details["indestructible"])
        self.assertEqual(indestr.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
