"""Unit tests for P2 Stage B batch ``p2-sb-249`` (bundle ``p2-b6-09``).

Covers:
1. Giant Opportunity (Sorcery, {2}{G})
   - Fewer than 2 Foods: auto-continues and creates 3 Food tokens.
   - 2+ Foods, decline sacrifice: creates 3 Food tokens, leaves Foods intact.
   - 2+ Foods, sacrifice 2 Foods: sacrifices the 2 chosen Foods and creates a
     7/7 green Giant creature token.
   - Illegal selections (1 Food, duplicate Food, opponent Food) rejected.
2. Heir of the Ancient Fang (Creature — Snake Samurai, {2}{G}, 2/3)
   - No modified creature controlled -> enters with 0 +1/+1 counters.
   - Creature with counter -> enters with 1 +1/+1 counter.
   - Creature with Equipment (own or opponent's) -> enters with 1 +1/+1 counter.
   - Creature with own Aura -> enters with 1 +1/+1 counter.
   - Creature with opponent's Aura only -> NOT modified, enters with 0 counters.
3. Registration, wire spec, and stack effect binding checks.
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_giant_heir_runtime import (
    GIANT_OPPORTUNITY_OP,
    GIANT_OPPORTUNITY_SACRIFICE_OP,
    GIANT_OPTION_CREATE_FOODS,
    GIANT_OPTION_SACRIFICE_TWO,
    HEIR_OF_THE_ANCIENT_FANG_OP,
    GiantOpportunityIntent,
    HeirOfTheAncientFangIntent,
    controls_modified_creature,
    is_creature_modified_on_battlefield,
    legal_food_refs,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

GIANT_OPPORTUNITY_OID = "395aa62e-0786-4bd8-a88f-998e4700742e"
HEIR_OID = "6bcdbded-46f0-44b9-86ad-edd6414e7ef6"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


class _Sink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db
        self._next_event = 1

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=self._next_event,
                revision=self._next_event,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )
        self._next_event += 1


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    return GameState(
        game_id="test_p2_sb_249",
        config=GameConfig(seed=249),
        players={"p1": p1, "p2": p2},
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
    name: str,
    controller: str,
    zone: str = "battlefield",
    oracle_id: str = "",
    type_line: str = "",
    counters: dict[str, int] | None = None,
    attached_to: str | None = None,
    is_token: bool = False,
    power: int | None = None,
    toughness: int | None = None,
) -> CardInstance:
    ann: dict = {}
    if type_line:
        ann["type_line"] = type_line
    if attached_to:
        ann["attached_to"] = attached_to
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=controller,
        controller=controller,
        counters=dict(counters or {}),
        is_token=is_token,
    )
    state.cards[object_id] = card
    state.players[controller].zones.setdefault(zone, []).append(object_id)
    return card


def _stack_item(ref: str, op: str, controller: str = "p1") -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=op,
        kind="spell",
        controller=controller,
        source_object_id=None,
        context={"effects": [{"op": op, "controller": controller}]},
    )


class TestP2Sb249(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_249(self) -> None:
        spec_path = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_09.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["handlers"]), 2)
        db = CardDatabase(resolve_pinned_card_db())
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Giant Opportunity", by_name)
        self.assertIn("Heir of the Ancient Fang", by_name)
        go_rec = db.lookup("Giant Opportunity")
        self.assertEqual(go_rec.oracle_id, GIANT_OPPORTUNITY_OID)
        heir_rec = db.lookup("Heir of the Ancient Fang")
        self.assertEqual(heir_rec.oracle_id, HEIR_OID)
        go_mat = by_name["Giant Opportunity"]["nodes"][0]["match"]["exact_material"]
        heir_mat = by_name["Heir of the Ancient Fang"]["nodes"][0]["match"]["exact_material"]
        self.assertIn(go_mat, go_rec.oracle_text)
        self.assertIn(heir_mat, heir_rec.oracle_text)

        reg = default_semantic_choice_registry()
        for op in (
            GIANT_OPPORTUNITY_OP,
            GIANT_OPPORTUNITY_SACRIFICE_OP,
            HEIR_OF_THE_ANCIENT_FANG_OP,
        ):
            self.assertIn(op, reg.operations)
            self.assertIsNotNone(reg.handler_for_operation(op))

    def test_stack_effect_binding_p2_sb_249(self) -> None:
        state = _make_state()
        sink = _Sink(state)
        for op in (
            GIANT_OPPORTUNITY_OP,
            GIANT_OPPORTUNITY_SACRIFICE_OP,
            HEIR_OF_THE_ANCIENT_FANG_OP,
        ):
            item = _stack_item(f"s_{op}", op, controller="p1")
            bound_item, bound_eff = _bind_original_occurrence_result(
                sink,
                item,
                {"op": op, "controller": "p1"},
            )
            self.assertIs(bound_item, item)
            self.assertEqual(bound_eff["controller"], "p1")
            self.assertEqual(bound_eff["source_ref"], f"s_{op}")

    def test_giant_opportunity_fewer_than_two_foods_auto_creates_three_p2_sb_249(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="f1",
            ref="food_1",
            name="Food",
            controller="p1",
            type_line="Artifact — Food",
            is_token=True,
        )
        sink = _Sink(state)
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(GIANT_OPPORTUNITY_OP)
        item = _stack_item("go_1", GIANT_OPPORTUNITY_OP, "p1")
        prep = handler.prepare(sink, item, {"op": GIANT_OPPORTUNITY_OP, "controller": "p1", "source_ref": "go_1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["branch"], "created_three_foods")
        self.assertEqual(details["food_tokens_created"], 3)
        self.assertFalse(details["giant_token_created"])
        self.assertEqual(len(legal_food_refs(sink, "p1")), 4)

    def test_giant_opportunity_decline_creates_three_foods_p2_sb_249(self) -> None:
        state = _make_state()
        _add_card(state, object_id="f1", ref="food_1", name="Food", controller="p1", type_line="Artifact — Food", is_token=True)
        _add_card(state, object_id="f2", ref="food_2", name="Food", controller="p1", type_line="Artifact — Food", is_token=True)
        sink = _Sink(state)
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(GIANT_OPPORTUNITY_OP)
        item = _stack_item("go_2", GIANT_OPPORTUNITY_OP, "p1")
        effect = {"op": GIANT_OPPORTUNITY_OP, "controller": "p1", "source_ref": "go_2"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, effect, prep.request, {"option": GIANT_OPTION_CREATE_FOODS})
        self.assertEqual(len(comp.intents), 1)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["branch"], "created_three_foods")
        self.assertEqual(len(legal_food_refs(sink, "p1")), 5)

    def test_giant_opportunity_sacrifice_two_creates_giant_token_p2_sb_249(self) -> None:
        state = _make_state()
        f1 = _add_card(state, object_id="f1", ref="food_1", name="Food", controller="p1", type_line="Artifact — Food", is_token=True)
        f2 = _add_card(state, object_id="f2", ref="food_2", name="Food", controller="p1", type_line="Artifact — Food", is_token=True)
        _add_card(state, object_id="f_opp", ref="food_opp", name="Food", controller="p2", type_line="Artifact — Food", is_token=True)
        sink = _Sink(state)
        reg = default_semantic_choice_registry()
        item = _stack_item("go_3", GIANT_OPPORTUNITY_OP, "p1")

        # Step 1: choose to sacrifice two Foods
        h1 = reg.handler_for_operation(GIANT_OPPORTUNITY_OP)
        eff1 = {"op": GIANT_OPPORTUNITY_OP, "controller": "p1", "source_ref": "go_3"}
        prep1 = h1.prepare(sink, item, eff1)
        comp1 = h1.complete(sink, item, eff1, prep1.request, {"option": GIANT_OPTION_SACRIFICE_TWO})
        self.assertEqual(len(comp1.prepend_effects), 1)
        eff2 = comp1.prepend_effects[0]
        self.assertEqual(eff2["op"], GIANT_OPPORTUNITY_SACRIFICE_OP)

        # Step 2: reject illegal selections
        h2 = reg.handler_for_operation(GIANT_OPPORTUNITY_SACRIFICE_OP)
        prep2 = h2.prepare(sink, item, eff2)
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, eff2, prep2.request, {"sacrifice_food_refs": ["food_1"]})
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, eff2, prep2.request, {"sacrifice_food_refs": ["food_1", "food_1"]})
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, eff2, prep2.request, {"sacrifice_food_refs": ["food_1", "food_opp"]})

        # Step 3: sacrifice two own Foods -> create 7/7 green Giant
        comp2 = h2.complete(sink, item, eff2, prep2.request, {"sacrifice_food_refs": ["food_1", "food_2"]})
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], GiantOpportunityIntent)
        _, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(details["branch"], "sacrificed_two_foods")
        self.assertTrue(details["giant_token_created"])
        self.assertEqual(f1.zone, "graveyard")
        self.assertEqual(f2.zone, "graveyard")
        self.assertEqual(len(legal_food_refs(sink, "p1")), 0)
        giants = [c for c in state.cards.values() if c.printed_name == "Giant" and c.zone == "battlefield"]
        self.assertEqual(len(giants), 1)
        self.assertTrue(giants[0].is_token)
        self.assertEqual(giants[0].annotations["power"], 7)
        self.assertEqual(giants[0].annotations["toughness"], 7)
        self.assertEqual(giants[0].annotations["colors"], ["G"])
        self.assertEqual(giants[0].annotations["type_line"], "Creature — Giant")

    def test_heir_no_modified_creature_enters_without_counter_p2_sb_249(self) -> None:
        state = _make_state()
        _add_card(state, object_id="c1", ref="bear_1", name="Bear", controller="p1", type_line="Creature — Bear")
        heir = _add_card(state, object_id="h1", ref="heir_1", name="Heir of the Ancient Fang", controller="p1", oracle_id=HEIR_OID, type_line="Creature — Snake Samurai", power=2, toughness=3)
        sink = _Sink(state)
        self.assertFalse(controls_modified_creature(sink, "p1", exclude_object_id="h1"))
        _, details = execute_creation_intent(
            sink,
            HeirOfTheAncientFangIntent(controller="p1", source_ref="heir_1", target_ref="heir_1"),
        )
        self.assertFalse(details["entered_with_counter"])
        self.assertEqual(heir.counters.get("+1/+1", 0), 0)

    def test_heir_with_counter_modified_creature_p2_sb_249(self) -> None:
        state = _make_state()
        bear = _add_card(state, object_id="c1", ref="bear_1", name="Bear", controller="p1", type_line="Creature — Bear", counters={"+1/+1": 1})
        heir = _add_card(state, object_id="h1", ref="heir_1", name="Heir of the Ancient Fang", controller="p1", oracle_id=HEIR_OID, type_line="Creature — Snake Samurai", power=2, toughness=3)
        sink = _Sink(state)
        self.assertTrue(is_creature_modified_on_battlefield(sink, bear))
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(HEIR_OF_THE_ANCIENT_FANG_OP)
        item = _stack_item("heir_1", HEIR_OF_THE_ANCIENT_FANG_OP, "p1")
        prep = handler.prepare(sink, item, {"op": HEIR_OF_THE_ANCIENT_FANG_OP, "controller": "p1", "source_ref": "heir_1", "target_ref": "heir_1"})
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["entered_with_counter"])
        self.assertEqual(heir.counters.get("+1/+1", 0), 1)

    def test_heir_equipment_and_aura_rules_cr_700_9_p2_sb_249(self) -> None:
        # Opponent's Aura does NOT modify your creature
        state = _make_state()
        bear = _add_card(state, object_id="c1", ref="bear_1", name="Bear", controller="p1", type_line="Creature — Bear")
        _add_card(state, object_id="a_opp", ref="aura_opp", name="Pacifism", controller="p2", type_line="Enchantment — Aura", attached_to="c1")
        heir = _add_card(state, object_id="h1", ref="heir_1", name="Heir of the Ancient Fang", controller="p1", oracle_id=HEIR_OID, type_line="Creature — Snake Samurai")
        sink = _Sink(state)
        self.assertFalse(is_creature_modified_on_battlefield(sink, bear))
        _, details = execute_creation_intent(
            sink,
            HeirOfTheAncientFangIntent(controller="p1", source_ref="heir_1", target_ref="heir_1"),
        )
        self.assertFalse(details["entered_with_counter"])
        self.assertEqual(heir.counters.get("+1/+1", 0), 0)

        # Own Aura DOES modify your creature
        _add_card(state, object_id="a_own", ref="aura_own", name="Rancor", controller="p1", type_line="Enchantment — Aura", attached_to="c1")
        self.assertTrue(is_creature_modified_on_battlefield(sink, bear))
        _, details2 = execute_creation_intent(
            sink,
            HeirOfTheAncientFangIntent(controller="p1", source_ref="heir_1", target_ref="heir_1"),
        )
        self.assertTrue(details2["entered_with_counter"])
        self.assertEqual(heir.counters.get("+1/+1", 0), 1)

        # Opponent's Equipment attached to your creature DOES modify it (CR 700.9)
        state2 = _make_state()
        bear2 = _add_card(state2, object_id="c2", ref="bear_2", name="Bear", controller="p1", type_line="Creature — Bear")
        _add_card(state2, object_id="eq_opp", ref="eq_opp", name="Sword", controller="p2", type_line="Artifact — Equipment", attached_to="bear_2")
        sink2 = _Sink(state2)
        self.assertTrue(is_creature_modified_on_battlefield(sink2, bear2))


if __name__ == "__main__":
    unittest.main()
