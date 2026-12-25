"""Unit tests for P2 Stage B batch ``p2-sb-272`` (bundle ``p2-b6-32``).

Cards:
1. Nimble Hobbit (``547da0ef-f1e1-4b04-ba83-4845552b0dc4``)
2. Pippin's Bravery (``c7ec52b1-295a-4daa-86fd-dcbe6fb412d7``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_nimble_pippin_runtime import (
    NIMBLE_HOBBIT_CAPABILITY,
    NIMBLE_HOBBIT_COST_EVENT,
    NIMBLE_HOBBIT_NAME,
    NIMBLE_HOBBIT_OP,
    NIMBLE_HOBBIT_STATS_KEY,
    NIMBLE_HOBBIT_TAP_EVENT,
    NIMBLE_HOBBIT_TAP_OP,
    OPTION_DECLINE,
    OPTION_PAY_MANA,
    PIPPINS_BRAVERY_CAPABILITY,
    PIPPINS_BRAVERY_EVENT,
    PIPPINS_BRAVERY_FOOD_OP,
    PIPPINS_BRAVERY_NAME,
    PIPPINS_BRAVERY_OP,
    PIPPINS_BRAVERY_STATS_KEY,
    SACRIFICE_FOOD_PREFIX,
    NimbleHobbitCostIntent,
    NimbleHobbitTapIntent,
    PippinsBraveryIntent,
    bind_p2_b6_32_effect,
    can_pay_two_white,
    legal_controlled_foods,
    legal_nimble_hobbit_options,
    legal_opponent_creatures,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

NIMBLE_HOBBIT_OID = "547da0ef-f1e1-4b04-ba83-4845552b0dc4"
PIPPINS_BRAVERY_OID = "c7ec52b1-295a-4daa-86fd-dcbe6fb412d7"

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_32.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_272.json"


class _FakeSink:
    """Minimal GameState host supporting ``_log`` with full Event objects."""

    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_state(turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("stack", [])
    state = GameState(
        game_id="test_p2_sb_272",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = "p1"
    state.phase = "combat"
    state.step = "declare_attackers"
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str,
    zone: str,
    type_line: str,
    power: str | None = None,
    toughness: str | None = None,
    tapped: bool = False,
) -> CardInstance:
    ann: dict[str, Any] = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.tapped = tapped
    state.cards[object_id] = card
    state.players[controller].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, source_oid: str, op: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=op,
        kind="triggered_ability" if "nimble" in op else "spell",
        controller=controller,
        source_object_id=source_oid,
        op=op,
        effect_fields={"controller": controller, "source_ref": ref},
    )


class TestP2SB272(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_db_records_and_spec_match_p2_sb_272(self) -> None:
        hobbit = self.db.by_oracle_id(NIMBLE_HOBBIT_OID)
        bravery = self.db.by_oracle_id(PIPPINS_BRAVERY_OID)
        self.assertIsNotNone(hobbit)
        self.assertIsNotNone(bravery)
        self.assertEqual(hobbit.name, NIMBLE_HOBBIT_NAME)
        self.assertEqual(bravery.name, PIPPINS_BRAVERY_NAME)

        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            by_name[NIMBLE_HOBBIT_NAME]["nodes"][0]["match"]["exact_material"],
            hobbit.oracle_text,
        )
        self.assertEqual(
            by_name[PIPPINS_BRAVERY_NAME]["nodes"][0]["match"]["exact_material"],
            bravery.oracle_text,
        )

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-272")
            frag_oids = {c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(frag_oids, {NIMBLE_HOBBIT_OID, PIPPINS_BRAVERY_OID})

    def test_registry_and_binding_p2_sb_272(self) -> None:
        for op in (
            NIMBLE_HOBBIT_OP,
            NIMBLE_HOBBIT_TAP_OP,
            PIPPINS_BRAVERY_OP,
            PIPPINS_BRAVERY_FOOD_OP,
        ):
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)

        item = _make_stack_item("st_1", "p1", "obj_1", NIMBLE_HOBBIT_OP)
        bound = bind_p2_b6_32_effect(None, item, {"op": NIMBLE_HOBBIT_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "st_1")
        self.assertIsNone(bind_p2_b6_32_effect(None, item, {"op": "unrelated_op"}))

    def test_nimble_hobbit_auto_continue_no_food_no_mana_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="hobbit_1",
            ref="ref_hobbit_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name=NIMBLE_HOBBIT_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Halfling Peasant",
            power="1",
            toughness="3",
        )
        # Only {1}{W} available (cannot pay {2}{W}).
        state.players["p1"].mana_pool = {"W": 1, "C": 1}
        self.assertFalse(can_pay_two_white(sink, "p1"))
        self.assertEqual(legal_nimble_hobbit_options(sink, "p1"), (OPTION_DECLINE,))

        handler = self.registry.handler_for_operation(NIMBLE_HOBBIT_OP)
        item = _make_stack_item("st_hobbit", "p1", "hobbit_1", NIMBLE_HOBBIT_OP)
        prep = handler.prepare(sink, item, {"op": NIMBLE_HOBBIT_OP, "controller": "p1", "source_ref": "ref_hobbit_1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(dict(prep.continuation_effect), {})

    def test_nimble_hobbit_decline_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        food = _add_card(
            state,
            object_id="food_1",
            ref="ref_food_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name="Food",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact — Food",
        )
        handler = self.registry.handler_for_operation(NIMBLE_HOBBIT_OP)
        item = _make_stack_item("st_hobbit", "p1", "hobbit_1", NIMBLE_HOBBIT_OP)
        effect = {"op": NIMBLE_HOBBIT_OP, "controller": "p1", "source_ref": "ref_hobbit_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, effect, prep.request, OPTION_DECLINE)
        self.assertEqual(len(comp.prepend_effects), 0)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["cost_paid"])
        self.assertEqual(food.zone, "battlefield")
        self.assertEqual(state.events[-1].code, NIMBLE_HOBBIT_COST_EVENT)

    def test_nimble_hobbit_sacrifice_food_and_tap_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        food = _add_card(
            state,
            object_id="food_1",
            ref="ref_food_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name="Food",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact — Food",
        )
        own_creature = _add_card(
            state,
            object_id="own_1",
            ref="ref_own_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name=NIMBLE_HOBBIT_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Halfling Peasant",
            power="1",
            toughness="3",
        )
        opp_creature = _add_card(
            state,
            object_id="opp_1",
            ref="ref_opp_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name="Enemy Bear",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Bear",
            power="2",
            toughness="2",
            tapped=False,
        )
        self.assertEqual(legal_controlled_foods(sink, "p1"), ("ref_food_1",))
        self.assertEqual(legal_opponent_creatures(sink, "p1"), ("ref_opp_1",))

        handler = self.registry.handler_for_operation(NIMBLE_HOBBIT_OP)
        item = _make_stack_item("st_hobbit", "p1", "own_1", NIMBLE_HOBBIT_OP)
        effect = {"op": NIMBLE_HOBBIT_OP, "controller": "p1", "source_ref": "ref_own_1"}
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, effect, prep.request, f"{SACRIFICE_FOOD_PREFIX}ref_food_1")
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], NIMBLE_HOBBIT_TAP_OP)

        _, cost_details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(cost_details["cost_paid"])
        self.assertEqual(cost_details["sacrificed_food"], "ref_food_1")
        self.assertEqual(food.zone, "graveyard")
        self.assertTrue(state.players["p1"].stats[NIMBLE_HOBBIT_STATS_KEY])

        tap_handler = self.registry.handler_for_operation(NIMBLE_HOBBIT_TAP_OP)
        tap_effect = dict(comp.prepend_effects[0])
        tap_prep = tap_handler.prepare(sink, item, tap_effect)
        self.assertIsNotNone(tap_prep.request)
        with self.assertRaises(SemanticChoiceError):
            tap_handler.complete(sink, item, tap_effect, tap_prep.request, own_creature.ref)
        tap_comp = tap_handler.complete(sink, item, tap_effect, tap_prep.request, opp_creature.ref)
        _, tap_details = execute_creation_intent(sink, tap_comp.intents[0])
        self.assertTrue(tap_details["tapped"])
        self.assertTrue(opp_creature.tapped)
        self.assertEqual(state.events[-1].code, NIMBLE_HOBBIT_TAP_EVENT)

    def test_nimble_hobbit_pay_mana_and_tap_fizzle_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        state.players["p1"].mana_pool = {"W": 1, "C": 2, "G": 1}
        opp_creature = _add_card(
            state,
            object_id="opp_1",
            ref="ref_opp_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name="Enemy Bear",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        handler = self.registry.handler_for_operation(NIMBLE_HOBBIT_OP)
        item = _make_stack_item("st_hobbit", "p1", "hobbit_1", NIMBLE_HOBBIT_OP)
        effect = {"op": NIMBLE_HOBBIT_OP, "controller": "p1", "source_ref": "ref_hobbit_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIn(OPTION_PAY_MANA, prep.request.choice.legal_values)
        comp = handler.complete(sink, item, effect, prep.request, OPTION_PAY_MANA)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["cost_paid"])
        self.assertEqual(details["mana_spent"], {"W": 1, "C": 2})
        self.assertEqual(state.players["p1"].mana_pool["W"], 0)
        self.assertEqual(state.players["p1"].mana_pool["C"], 0)
        self.assertEqual(state.players["p1"].mana_pool["G"], 1)

        # Simulate target leaving battlefield before tap resolves -> fizzle cleanly.
        opp_creature.zone = "graveyard"
        _, tap_details = execute_creation_intent(
            sink,
            NimbleHobbitTapIntent(
                controller="p1",
                source_ref="ref_hobbit_1",
                target_ref="ref_opp_1",
            ),
        )
        self.assertTrue(tap_details["fizzled"])
        self.assertFalse(tap_details["tapped"])

    def test_nimble_hobbit_rejects_illegal_cost_choice_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        state.players["p1"].mana_pool = {"W": 1, "C": 2}
        handler = self.registry.handler_for_operation(NIMBLE_HOBBIT_OP)
        item = _make_stack_item("st_hobbit", "p1", "hobbit_1", NIMBLE_HOBBIT_OP)
        effect = {"op": NIMBLE_HOBBIT_OP, "controller": "p1", "source_ref": "ref_hobbit_1"}
        prep = handler.prepare(sink, item, effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "sacrifice_food:nonexistent")

    def test_pippins_bravery_no_creatures_auto_continue_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        handler = self.registry.handler_for_operation(PIPPINS_BRAVERY_OP)
        item = _make_stack_item("st_brav", "p1", "brav_1", PIPPINS_BRAVERY_OP)
        prep = handler.prepare(sink, item, {"op": PIPPINS_BRAVERY_OP, "controller": "p1", "source_ref": "ref_brav_1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(dict(prep.continuation_effect), {})

    def test_pippins_bravery_no_food_gives_plus_2_p2_sb_272(self) -> None:
        state = _make_state(turn_sequence=5)
        sink = _FakeSink(state, self.db)
        creature = _add_card(
            state,
            object_id="cr_1",
            ref="ref_cr_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name=NIMBLE_HOBBIT_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Halfling Peasant",
            power="1",
            toughness="3",
        )
        handler = self.registry.handler_for_operation(PIPPINS_BRAVERY_OP)
        item = _make_stack_item("st_brav", "p1", "brav_1", PIPPINS_BRAVERY_OP)
        effect = {"op": PIPPINS_BRAVERY_OP, "controller": "p1", "source_ref": "ref_brav_1"}
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, effect, prep.request, creature.ref)
        self.assertEqual(len(comp.prepend_effects), 0)
        self.assertEqual(len(comp.intents), 1)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["sacrificed_food"])
        self.assertEqual(details["power_delta"], 2)
        self.assertEqual(details["toughness_delta"], 2)
        self.assertEqual(details["turn_sequence"], 5)
        self.assertEqual(state.events[-1].code, PIPPINS_BRAVERY_EVENT)
        riders = state.players["p1"].stats[PIPPINS_BRAVERY_STATS_KEY]
        self.assertEqual(riders[-1]["power_delta"], 2)
        self.assertEqual(riders[-1]["toughness_delta"], 2)
        self.assertEqual(riders[-1]["expires"], "end_of_turn")

    def test_pippins_bravery_sac_food_gives_plus_4_and_decline_gives_plus_2_p2_sb_272(self) -> None:
        state = _make_state(turn_sequence=7)
        sink = _FakeSink(state, self.db)
        creature = _add_card(
            state,
            object_id="cr_1",
            ref="ref_cr_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name=NIMBLE_HOBBIT_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Halfling Peasant",
            power="1",
            toughness="3",
        )
        food = _add_card(
            state,
            object_id="food_1",
            ref="ref_food_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name="Food",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact — Food",
        )
        handler = self.registry.handler_for_operation(PIPPINS_BRAVERY_OP)
        food_handler = self.registry.handler_for_operation(PIPPINS_BRAVERY_FOOD_OP)
        item = _make_stack_item("st_brav", "p1", "brav_1", PIPPINS_BRAVERY_OP)
        effect = {"op": PIPPINS_BRAVERY_OP, "controller": "p1", "source_ref": "ref_brav_1"}

        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, effect, prep.request, creature.ref)
        self.assertEqual(len(comp.prepend_effects), 1)
        food_effect = dict(comp.prepend_effects[0])
        self.assertEqual(food_effect["op"], PIPPINS_BRAVERY_FOOD_OP)

        # Branch 1: decline -> +2/+2, Food remains.
        food_prep = food_handler.prepare(sink, item, food_effect)
        decline_comp = food_handler.complete(sink, item, food_effect, food_prep.request, OPTION_DECLINE)
        _, decline_details = execute_creation_intent(sink, decline_comp.intents[0])
        self.assertFalse(decline_details["sacrificed_food"])
        self.assertEqual(decline_details["power_delta"], 2)
        self.assertEqual(food.zone, "battlefield")

        # Branch 2: illegal food rejected.
        with self.assertRaises(SemanticChoiceError):
            food_handler.complete(sink, item, food_effect, food_prep.request, "missing_food")

        # Branch 3: sacrifice Food -> +4/+4, Food moved to graveyard.
        sac_comp = food_handler.complete(sink, item, food_effect, food_prep.request, food.ref)
        _, sac_details = execute_creation_intent(sink, sac_comp.intents[0])
        self.assertTrue(sac_details["sacrificed_food"])
        self.assertEqual(sac_details["power_delta"], 4)
        self.assertEqual(sac_details["toughness_delta"], 4)
        self.assertEqual(food.zone, "graveyard")

    def test_pippins_bravery_target_left_fizzles_no_food_sacrificed_p2_sb_272(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        food = _add_card(
            state,
            object_id="food_1",
            ref="ref_food_1",
            oracle_id=NIMBLE_HOBBIT_OID,
            printed_name="Food",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact — Food",
        )
        _, details = execute_creation_intent(
            sink,
            PippinsBraveryIntent(
                controller="p1",
                source_ref="ref_brav_1",
                target_ref="ref_gone",
                food_ref="ref_food_1",
                turn_sequence=1,
            ),
        )
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["sacrificed_food"])
        self.assertEqual(food.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
