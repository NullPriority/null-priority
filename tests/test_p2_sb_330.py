"""Stage B tests for P2 Batch 7 ``p2-sb-330`` (``p2-b7-30``).

Covers:
1. Thassa's Intervention (Instant, {X}{U}{U})
2. Growth Cycle (Instant, {1}{G})
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.reanimate_graveyard_thassa_growth_runtime import (
    GROWTH_CYCLE_CAPABILITY,
    GROWTH_CYCLE_NAME,
    GROWTH_CYCLE_OP,
    GROWTH_CYCLE_STATS_KEY,
    THASSAS_INTERVENTION_CAPABILITY,
    THASSAS_INTERVENTION_MODE_COUNTER,
    THASSAS_INTERVENTION_MODE_LOOK,
    THASSAS_INTERVENTION_NAME,
    THASSAS_INTERVENTION_OP,
    THASSAS_INTERVENTION_STATS_KEY,
    bind_p2_b7_30_effect,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_stack_item

THASSAS_INTERVENTION_OID = "f7c89d03-606e-4284-90dd-64b1fbebfb4d"
GROWTH_CYCLE_OID = "ec714e79-10ec-43ea-a0ff-f8c9083fe015"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
LIGHTNING_BOLT_OID = "4457ed35-7c10-48c8-9776-456485fdf070"
CANCEL_OID = "7d00fb28-ea6c-49a9-b4af-ffb38860a9a7"

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_30.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase, *, seed: int = 42) -> None:
        self.state = state
        self.card_db = card_db
        self.rng = random.Random(seed)
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
            p.zones.setdefault(zone, [])
    return GameState(
        game_id="test-p2-sb-330",
        config=GameConfig(),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    oid: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[oid] = card
    if zone in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
        state.players[owner].zones.setdefault(zone, []).append(oid)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    kind: str = "spell",
    context: dict | None = None,
) -> StackItem:
    return make_stack_item(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context=dict(context or {}),
    )


class TestP2SB330(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_and_registry_p2_sb_330(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(THASSAS_INTERVENTION_NAME, handlers)
        self.assertIn(GROWTH_CYCLE_NAME, handlers)

        for card_name, oid in (
            (THASSAS_INTERVENTION_NAME, THASSAS_INTERVENTION_OID),
            (GROWTH_CYCLE_NAME, GROWTH_CYCLE_OID),
        ):
            entry = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(entry)
            node = handlers[card_name]["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], entry.oracle_text)

        registry = default_semantic_choice_registry()
        h_thassa = registry.handler_for_operation(THASSAS_INTERVENTION_OP)
        h_growth = registry.handler_for_operation(GROWTH_CYCLE_OP)
        self.assertIsNotNone(h_thassa)
        self.assertIsNotNone(h_growth)
        self.assertEqual(h_thassa.capability, THASSAS_INTERVENTION_CAPABILITY)
        self.assertEqual(h_growth.capability, GROWTH_CYCLE_CAPABILITY)

    def test_thassas_intervention_look_mode_take_two_and_random_bottom_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db, seed=12345)
        # Library bottom -> top: lib_0, lib_1, lib_2, lib_3, lib_4, lib_5
        for i in range(6):
            _add_card(
                state,
                oid=f"lib-{i}",
                ref=f"ref-lib-{i}",
                oracle_id=ISLAND_OID,
                printed_name="Island",
                zone="library",
                owner="p1",
            )
        ti_card = _add_card(
            state,
            oid="ti-1",
            ref="ref-ti-1",
            oracle_id=THASSAS_INTERVENTION_OID,
            printed_name=THASSAS_INTERVENTION_NAME,
            zone="stack",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack-ti-1",
            stack_id="1",
            label=THASSAS_INTERVENTION_NAME,
            controller="p1",
            source_object_id=ti_card.object_id,
            context={"mode": THASSAS_INTERVENTION_MODE_LOOK, "x_value": 4},
        )
        bound = bind_p2_b7_30_effect(sink, item, {"op": THASSAS_INTERVENTION_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["mode"], THASSAS_INTERVENTION_MODE_LOOK)
        self.assertEqual(bound["x_value"], 4)

        handler = default_semantic_choice_registry().handler_for_operation(THASSAS_INTERVENTION_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        # Top 4 cards top-first are lib-5, lib-4, lib-3, lib-2
        self.assertEqual(
            prep.request.choice.legal_refs,
            ("ref-lib-5", "ref-lib-4", "ref-lib-3", "ref-lib-2"),
        )
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)

        completion = handler.complete(
            sink, item, prep.continuation_effect, {"hand_refs": ["ref-lib-5", "ref-lib-3"]}
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["hand_refs"], ["ref-lib-5", "ref-lib-3"])
        self.assertEqual(set(details["bottom_refs"]), {"ref-lib-4", "ref-lib-2"})
        self.assertEqual(set(state.players["p1"].zones["hand"]), {"lib-5", "lib-3"})
        # Remaining library should have lib-4/lib-2 on bottom (indices 0, 1) and lib-0, lib-1 on top
        lib = state.players["p1"].zones["library"]
        self.assertEqual(len(lib), 4)
        self.assertEqual(set(lib[:2]), {"lib-4", "lib-2"})
        self.assertEqual(lib[2:], ["lib-0", "lib-1"])

    def test_thassas_intervention_look_mode_x_zero_and_validation_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        for i in range(3):
            _add_card(
                state,
                oid=f"lib-{i}",
                ref=f"ref-lib-{i}",
                oracle_id=ISLAND_OID,
                printed_name="Island",
                zone="library",
                owner="p1",
            )
        ti_card = _add_card(
            state,
            oid="ti-0",
            ref="ref-ti-0",
            oracle_id=THASSAS_INTERVENTION_OID,
            printed_name=THASSAS_INTERVENTION_NAME,
            zone="stack",
            owner="p1",
        )
        handler = default_semantic_choice_registry().handler_for_operation(THASSAS_INTERVENTION_OP)

        item_zero = _make_stack_item(
            ref="stack-ti-0",
            stack_id="1",
            label=THASSAS_INTERVENTION_NAME,
            controller="p1",
            source_object_id=ti_card.object_id,
            context={"mode": "look", "x_value": 0},
        )
        prep_zero = handler.prepare(sink, item_zero, {"op": THASSAS_INTERVENTION_OP})
        self.assertIsNone(prep_zero.request)
        self.assertIsNotNone(prep_zero.auto_continue)

        item_three = _make_stack_item(
            ref="stack-ti-3",
            stack_id="2",
            label=THASSAS_INTERVENTION_NAME,
            controller="p1",
            source_object_id=ti_card.object_id,
            context={"mode": "look", "x_value": 3},
        )
        prep_three = handler.prepare(sink, item_three, {"op": THASSAS_INTERVENTION_OP})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item_three,
                prep_three.continuation_effect,
                {"hand_refs": ["ref-lib-2", "ref-lib-1", "ref-lib-0"]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item_three,
                prep_three.continuation_effect,
                {"hand_refs": ["ref-not-looked"]},
            )

    def test_thassas_intervention_counter_decline_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        bolt = _add_card(
            state,
            oid="bolt-1",
            ref="ref-bolt-1",
            oracle_id=LIGHTNING_BOLT_OID,
            printed_name="Lightning Bolt",
            zone="stack",
            owner="p2",
        )
        bolt_item = _make_stack_item(
            ref="stack-bolt-1",
            stack_id="1",
            label="Lightning Bolt",
            controller="p2",
            source_object_id=bolt.object_id,
        )
        state.stack.append(bolt_item)
        state.players["p2"].mana_pool = {"R": 2, "C": 2}

        ti_card = _add_card(
            state,
            oid="ti-c1",
            ref="ref-ti-c1",
            oracle_id=THASSAS_INTERVENTION_OID,
            printed_name=THASSAS_INTERVENTION_NAME,
            zone="stack",
            owner="p1",
        )
        ti_item = _make_stack_item(
            ref="stack-ti-c1",
            stack_id="2",
            label=THASSAS_INTERVENTION_NAME,
            controller="p1",
            source_object_id=ti_card.object_id,
            context={
                "mode": THASSAS_INTERVENTION_MODE_COUNTER,
                "x_value": 2,
                "target_ref": "stack-bolt-1",
            },
        )
        handler = default_semantic_choice_registry().handler_for_operation(THASSAS_INTERVENTION_OP)
        prep = handler.prepare(sink, ti_item, {"op": THASSAS_INTERVENTION_OP})
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, ("pay", "decline"))

        completion = handler.complete(sink, ti_item, prep.continuation_effect, {"pay_tax": "decline"})
        _actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(details["countered"])
        self.assertFalse(details["paid"])
        self.assertEqual(details["tax"], 4)
        self.assertEqual(state.stack, [])
        self.assertEqual(bolt.zone, "graveyard")
        self.assertIn("bolt-1", state.players["p2"].zones["graveyard"])

    def test_thassas_intervention_counter_pay_tax_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        bolt = _add_card(
            state,
            oid="bolt-2",
            ref="ref-bolt-2",
            oracle_id=LIGHTNING_BOLT_OID,
            printed_name="Lightning Bolt",
            zone="stack",
            owner="p2",
        )
        bolt_item = _make_stack_item(
            ref="stack-bolt-2",
            stack_id="1",
            label="Lightning Bolt",
            controller="p2",
            source_object_id=bolt.object_id,
        )
        state.stack.append(bolt_item)
        state.players["p2"].mana_pool = {"C": 5}

        ti_card = _add_card(
            state,
            oid="ti-c2",
            ref="ref-ti-c2",
            oracle_id=THASSAS_INTERVENTION_OID,
            printed_name=THASSAS_INTERVENTION_NAME,
            zone="stack",
            owner="p1",
        )
        ti_item = _make_stack_item(
            ref="stack-ti-c2",
            stack_id="2",
            label=THASSAS_INTERVENTION_NAME,
            controller="p1",
            source_object_id=ti_card.object_id,
            context={
                "mode": THASSAS_INTERVENTION_MODE_COUNTER,
                "x_value": 2,
                "target_ref": "stack-bolt-2",
            },
        )
        handler = default_semantic_choice_registry().handler_for_operation(THASSAS_INTERVENTION_OP)
        prep = handler.prepare(sink, ti_item, {"op": THASSAS_INTERVENTION_OP})
        completion = handler.complete(sink, ti_item, prep.continuation_effect, {"pay_tax": "pay"})
        _actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(details["paid"])
        self.assertFalse(details["countered"])
        self.assertEqual(details["tax_paid"], 4)
        self.assertEqual(len(state.stack), 1)
        self.assertEqual(state.players["p2"].mana_pool.get("C", 0), 1)

    def test_thassas_intervention_counter_cannot_pay_and_fizzle_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        cancel = _add_card(
            state,
            oid="cancel-1",
            ref="ref-cancel-1",
            oracle_id=CANCEL_OID,
            printed_name="Cancel",
            zone="stack",
            owner="p2",
        )
        cancel_item = _make_stack_item(
            ref="stack-cancel-1",
            stack_id="1",
            label="Cancel",
            controller="p2",
            source_object_id=cancel.object_id,
        )
        state.stack.append(cancel_item)
        state.players["p2"].mana_pool = {"U": 2}

        ti_card = _add_card(
            state,
            oid="ti-c3",
            ref="ref-ti-c3",
            oracle_id=THASSAS_INTERVENTION_OID,
            printed_name=THASSAS_INTERVENTION_NAME,
            zone="stack",
            owner="p1",
        )
        ti_item = _make_stack_item(
            ref="stack-ti-c3",
            stack_id="2",
            label=THASSAS_INTERVENTION_NAME,
            controller="p1",
            source_object_id=ti_card.object_id,
            context={
                "mode": THASSAS_INTERVENTION_MODE_COUNTER,
                "x_value": 2,
                "target_ref": "stack-cancel-1",
            },
        )
        handler = default_semantic_choice_registry().handler_for_operation(THASSAS_INTERVENTION_OP)
        prep = handler.prepare(sink, ti_item, {"op": THASSAS_INTERVENTION_OP})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        completion = handler.complete(sink, ti_item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(details["countered"])
        self.assertEqual(cancel.zone, "graveyard")

        # Now target is already gone -> fizzle
        prep_missing = handler.prepare(sink, ti_item, {"op": THASSAS_INTERVENTION_OP})
        self.assertIsNone(prep_missing.request)
        comp_missing = handler.complete(sink, ti_item, prep_missing.continuation_effect, None)
        _actor, det_missing = execute_creation_intent(sink, comp_missing.intents[0])
        self.assertTrue(det_missing["fizzled"])
        self.assertFalse(det_missing["countered"])
        self.assertEqual(len(state.players["p1"].stats[THASSAS_INTERVENTION_STATS_KEY]), 2)

    def test_growth_cycle_zero_and_two_in_graveyard_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        bear = _add_card(
            state,
            oid="bear-1",
            ref="ref-bear-1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        gc_stack = _add_card(
            state,
            oid="gc-stack",
            ref="ref-gc-stack",
            oracle_id=GROWTH_CYCLE_OID,
            printed_name=GROWTH_CYCLE_NAME,
            zone="stack",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack-gc-1",
            stack_id="1",
            label=GROWTH_CYCLE_NAME,
            controller="p1",
            source_object_id=gc_stack.object_id,
            context={"target_ref": bear.ref},
        )
        handler = default_semantic_choice_registry().handler_for_operation(GROWTH_CYCLE_OP)

        # 0 copies in graveyard -> +3/+3
        prep = handler.prepare(sink, item, {"op": GROWTH_CYCLE_OP})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _actor, det0 = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(det0["graveyard_count"], 0)
        self.assertEqual(det0["power_delta"], 3)
        self.assertEqual(det0["toughness_delta"], 3)
        self.assertEqual(bear.annotations["power_mod"], 3)
        self.assertEqual(bear.annotations["toughness_mod"], 3)

        # Add 2 copies of Growth Cycle to p1's graveyard -> +7/+7 more (total +10/+10)
        for i in (1, 2):
            _add_card(
                state,
                oid=f"gc-gy-{i}",
                ref=f"ref-gc-gy-{i}",
                oracle_id=GROWTH_CYCLE_OID,
                printed_name=GROWTH_CYCLE_NAME,
                zone="graveyard",
                owner="p1",
            )
        comp2 = handler.complete(sink, item, prep.continuation_effect, None)
        _actor, det2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(det2["graveyard_count"], 2)
        self.assertEqual(det2["power_delta"], 7)
        self.assertEqual(det2["toughness_delta"], 7)
        self.assertEqual(bear.annotations["power_mod"], 10)
        self.assertEqual(bear.annotations["toughness_mod"], 10)
        self.assertEqual(len(bear.annotations["temporary_modifiers"]), 2)
        self.assertEqual(len(state.players["p1"].stats[GROWTH_CYCLE_STATS_KEY]), 2)

    def test_growth_cycle_fizzles_on_noncreature_target_p2_sb_330(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        forest = _add_card(
            state,
            oid="forest-1",
            ref="ref-forest-1",
            oracle_id=FOREST_OID,
            printed_name="Forest",
            zone="battlefield",
            owner="p1",
        )
        gc_stack = _add_card(
            state,
            oid="gc-stack-2",
            ref="ref-gc-stack-2",
            oracle_id=GROWTH_CYCLE_OID,
            printed_name=GROWTH_CYCLE_NAME,
            zone="stack",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack-gc-2",
            stack_id="2",
            label=GROWTH_CYCLE_NAME,
            controller="p1",
            source_object_id=gc_stack.object_id,
            context={"target_ref": forest.ref},
        )
        handler = default_semantic_choice_registry().handler_for_operation(GROWTH_CYCLE_OP)
        prep = handler.prepare(sink, item, {"op": GROWTH_CYCLE_OP})
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["power_delta"], 0)
        self.assertNotIn("power_mod", forest.annotations)
