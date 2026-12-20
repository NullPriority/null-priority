from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_static_control_15_runtime import (
    IRONSCALE_HYDRA_CAPABILITY,
    IRONSCALE_HYDRA_OP,
    ROOKIE_MISTAKE_CAPABILITY,
    ROOKIE_MISTAKE_OP,
    ROOKIE_MISTAKE_PT_MODS_KEY,
    IronscaleHydraPreventAndCounterIntent,
    RookieMistakeIntent,
    bind_p2_b7_17_effect,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from tests.common import resolve_pinned_card_db

ROOKIE_MISTAKE_OID = "e51680d1-3e6c-4d1b-9705-36f73d7328cf"
IRONSCALE_HYDRA_OID = "cef72b9b-91b1-47ff-ab6e-91d3c548e98b"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"
LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
LIGHTNING_BOLT_OID = "4457ed35-7c10-48c8-9776-456485fdf070"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"


def _make_state(
    card_db: CardDatabase,
    *,
    battlefield_cards: list[tuple[str, str, str, str]] = (),
    stack_cards: list[tuple[str, str, str, str]] = (),
    turn_sequence: int = 3,
) -> tuple[GameState, SimpleNamespace]:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for zone in ("battlefield", "hand", "library", "graveyard", "exile", "stack"):
            p.zones.setdefault(zone, [])
    cards: dict[str, CardInstance] = {}
    for oid, ref, oracle_id, controller in battlefield_cards:
        rec = card_db.by_oracle_id(oracle_id)
        name = rec.name if rec is not None else oracle_id
        ci = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations={},
            zone="battlefield",
            owner=controller,
            controller=controller,
        )
        cards[oid] = ci
        (p1 if controller == "p1" else p2).zones["battlefield"].append(oid)
    for oid, ref, oracle_id, controller in stack_cards:
        rec = card_db.by_oracle_id(oracle_id)
        name = rec.name if rec is not None else oracle_id
        ci = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations={},
            zone="stack",
            owner=controller,
            controller=controller,
        )
        cards[oid] = ci
        (p1 if controller == "p1" else p2).zones["stack"].append(oid)

    state = GameState(
        game_id="test-p2-sb-317",
        config=GameConfig(),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards=cards,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    host = SimpleNamespace(state=state, card_db=card_db)
    return state, host


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effects: list[dict[str, Any]],
    extra_context: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {"effects": effects}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2SB317(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_317(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b7_17.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        rookie_rec = self.card_db.by_oracle_id(ROOKIE_MISTAKE_OID)
        hydra_rec = self.card_db.by_oracle_id(IRONSCALE_HYDRA_OID)
        self.assertEqual(
            spec["handlers"][0]["nodes"][0]["match"]["exact_material"],
            rookie_rec.oracle_text,
        )
        self.assertEqual(
            spec["handlers"][1]["nodes"][0]["match"]["exact_material"],
            hydra_rec.oracle_text,
        )

        rookie_handler = self.registry.handler_for_operation(ROOKIE_MISTAKE_OP)
        hydra_handler = self.registry.handler_for_operation(IRONSCALE_HYDRA_OP)
        self.assertIsNotNone(rookie_handler)
        self.assertIsNotNone(hydra_handler)
        self.assertEqual(rookie_handler.capability, ROOKIE_MISTAKE_CAPABILITY)
        self.assertEqual(hydra_handler.capability, IRONSCALE_HYDRA_CAPABILITY)
        self.assertEqual(rookie_handler.schema_version, 1)
        self.assertEqual(hydra_handler.schema_version, 1)
        self.assertTrue(rookie_handler.rule_references)
        self.assertTrue(hydra_handler.rule_references)
        self.assertIn(ROOKIE_MISTAKE_CAPABILITY, rookie_handler.capability_dependencies)
        self.assertIn(IRONSCALE_HYDRA_CAPABILITY, hydra_handler.capability_dependencies)

    def test_rookie_mistake_dual_targets_apply_mods_p2_sb_317(self) -> None:
        state, host = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "bear_1", GRIZZLY_BEARS_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
                ("3", "island_1", ISLAND_OID, "p1"),
            ],
            stack_cards=[("4", "rookie_1", ROOKIE_MISTAKE_OID, "p1")],
            turn_sequence=5,
        )
        item = _make_stack_item(
            stack_id="1",
            ref="rookie_1",
            label="Rookie Mistake",
            kind="spell",
            controller="p1",
            source_object_id="4",
            effects=[{"op": ROOKIE_MISTAKE_OP}],
        )
        handler = self.registry.handler_for_operation(ROOKIE_MISTAKE_OP)
        prep = handler.prepare(host, item, {"op": ROOKIE_MISTAKE_OP, "controller": "p1", "source_ref": "rookie_1"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(set(prep.request.choice.legal_refs), {"bear_1", "giant_1"})

        comp = handler.complete(
            host,
            item,
            prep.continuation_effect,
            prep.request,
            {"boost_target_ref": "bear_1", "shrink_target_ref": "giant_1"},
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["boost_applied"])
        self.assertTrue(details["shrink_applied"])
        self.assertFalse(details["fizzled"])
        self.assertEqual(
            state.cards["1"].annotations[ROOKIE_MISTAKE_PT_MODS_KEY],
            [
                {
                    "power_delta": 0,
                    "toughness_delta": 2,
                    "duration": "until_end_of_turn",
                    "source_ref": "rookie_1",
                    "turn_sequence": 5,
                }
            ],
        )
        self.assertEqual(
            state.cards["2"].annotations[ROOKIE_MISTAKE_PT_MODS_KEY],
            [
                {
                    "power_delta": -2,
                    "toughness_delta": 0,
                    "duration": "until_end_of_turn",
                    "source_ref": "rookie_1",
                    "turn_sequence": 5,
                }
            ],
        )
        self.assertTrue(state.events)

    def test_rookie_mistake_rejects_duplicate_target_p2_sb_317(self) -> None:
        _, host = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "bear_1", GRIZZLY_BEARS_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
            ],
        )
        item = _make_stack_item(
            stack_id="1",
            ref="rookie_1",
            label="Rookie Mistake",
            kind="spell",
            controller="p1",
            source_object_id="4",
            effects=[{"op": ROOKIE_MISTAKE_OP}],
        )
        handler = self.registry.handler_for_operation(ROOKIE_MISTAKE_OP)
        prep = handler.prepare(host, item, {"op": ROOKIE_MISTAKE_OP, "controller": "p1", "source_ref": "rookie_1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                item,
                prep.continuation_effect,
                prep.request,
                {"boost_target_ref": "bear_1", "shrink_target_ref": "bear_1"},
            )
        with self.assertRaises(Exception):
            RookieMistakeIntent(
                controller="p1",
                source_ref="rookie_1",
                boost_target_ref="bear_1",
                shrink_target_ref="bear_1",
            )

    def test_rookie_mistake_prebound_boost_and_insufficient_targets_p2_sb_317(self) -> None:
        _, host_one = _make_state(
            self.card_db,
            battlefield_cards=[("1", "bear_1", GRIZZLY_BEARS_OID, "p1")],
        )
        item = _make_stack_item(
            stack_id="1",
            ref="rookie_1",
            label="Rookie Mistake",
            kind="spell",
            controller="p1",
            source_object_id="4",
            effects=[{"op": ROOKIE_MISTAKE_OP}],
        )
        handler = self.registry.handler_for_operation(ROOKIE_MISTAKE_OP)
        prep_one = handler.prepare(host_one, item, {"op": ROOKIE_MISTAKE_OP, "controller": "p1", "source_ref": "rookie_1"})
        self.assertIsNone(prep_one.request)
        self.assertEqual(prep_one.auto_continue.reason, "insufficient_distinct_targets")
        _, details_one = execute_creation_intent(host_one, prep_one.preparation_intents[0])
        self.assertEqual(details_one["reason"], "insufficient_distinct_targets")

        state_two, host_two = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "bear_1", GRIZZLY_BEARS_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
            ],
        )
        prep_two = handler.prepare(
            host_two,
            item,
            {
                "op": ROOKIE_MISTAKE_OP,
                "controller": "p1",
                "source_ref": "rookie_1",
                "boost_target_ref": "bear_1",
            },
        )
        self.assertIsNotNone(prep_two.request)
        self.assertEqual(prep_two.request.choice.field_name, "shrink_target_ref")
        self.assertEqual(prep_two.request.choice.legal_refs, ("giant_1",))
        comp_two = handler.complete(
            host_two,
            item,
            prep_two.continuation_effect,
            prep_two.request,
            "giant_1",
        )
        execute_creation_intent(host_two, comp_two.intents[0])
        self.assertIn(ROOKIE_MISTAKE_PT_MODS_KEY, state_two.cards["1"].annotations)
        self.assertIn(ROOKIE_MISTAKE_PT_MODS_KEY, state_two.cards["2"].annotations)

    def test_rookie_mistake_partial_resolution_and_fizzle_p2_sb_317(self) -> None:
        state, host = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "bear_1", GRIZZLY_BEARS_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
            ],
        )
        # Shrink target leaves battlefield before resolution (CR 608.2b).
        state.cards["2"].zone = "graveyard"
        intent = RookieMistakeIntent(
            controller="p1",
            source_ref="rookie_1",
            boost_target_ref="bear_1",
            shrink_target_ref="giant_1",
        )
        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["boost_applied"])
        self.assertFalse(details["shrink_applied"])
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["reason"], "applied_boost_only")

        # Both targets illegal -> fizzles.
        state.cards["1"].zone = "graveyard"
        _, fizzle_details = execute_creation_intent(host, intent)
        self.assertFalse(fizzle_details["boost_applied"])
        self.assertFalse(fizzle_details["shrink_applied"])
        self.assertTrue(fizzle_details["fizzled"])
        self.assertEqual(fizzle_details["reason"], "fizzled_all_targets_illegal")

    def test_rookie_mistake_stack_binding_p2_sb_317(self) -> None:
        _, host = _make_state(self.card_db)
        item = _make_stack_item(
            stack_id="1",
            ref="rookie_1",
            label="Rookie Mistake",
            kind="spell",
            controller="p1",
            source_object_id="4",
            effects=[{"op": ROOKIE_MISTAKE_OP}],
            extra_context={
                "boost_target_ref": "bear_1",
                "shrink_target_ref": "giant_1",
            },
        )
        bound = bind_p2_b7_17_effect(host, item, {"op": ROOKIE_MISTAKE_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["boost_target_ref"], "bear_1")
        self.assertEqual(bound["shrink_target_ref"], "giant_1")
        self.assertIsNone(bind_p2_b7_17_effect(host, item, {"op": "other_op"}))

        _, rebound = _bind_original_occurrence_result(host, item, {"op": ROOKIE_MISTAKE_OP})
        self.assertEqual(rebound["boost_target_ref"], "bear_1")

    def test_ironscale_hydra_prevents_combat_damage_and_adds_counter_p2_sb_317(self) -> None:
        state, host = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "hydra_1", IRONSCALE_HYDRA_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
                ("3", "elf_1", LLANOWAR_ELVES_OID, "p2"),
            ],
        )
        item = _make_stack_item(
            stack_id="1",
            ref="hydra_1",
            label="Ironscale Hydra",
            kind="replacement",
            controller="p1",
            source_object_id="1",
            effects=[{"op": IRONSCALE_HYDRA_OP}],
        )
        handler = self.registry.handler_for_operation(IRONSCALE_HYDRA_OP)
        prep1 = handler.prepare(
            host,
            item,
            {
                "op": IRONSCALE_HYDRA_OP,
                "controller": "p1",
                "source_ref": "hydra_1",
                "damage_source_ref": "giant_1",
                "recipient_ref": "hydra_1",
                "damage_amount": 3,
                "is_combat": True,
                "can_be_prevented": True,
            },
        )
        self.assertIsNone(prep1.request)
        _, d1 = execute_creation_intent(host, prep1.preparation_intents[0])
        self.assertTrue(d1["applies"])
        self.assertEqual(d1["prevented_damage"], 3)
        self.assertEqual(d1["remaining_damage"], 0)
        self.assertEqual(d1["counters_added"], 1)
        self.assertEqual(state.cards["1"].counters.get("+1/+1"), 1)

        # Second creature dealing combat damage adds another single +1/+1 counter.
        intent2 = IronscaleHydraPreventAndCounterIntent(
            controller="p1",
            source_ref="hydra_1",
            damage_source_ref="elf_1",
            recipient_ref="hydra_1",
            damage_amount=1,
            is_combat=True,
            can_be_prevented=True,
        )
        _, d2 = execute_creation_intent(host, intent2)
        self.assertTrue(d2["applies"])
        self.assertEqual(d2["prevented_damage"], 1)
        self.assertEqual(d2["remaining_damage"], 0)
        self.assertEqual(state.cards["1"].counters.get("+1/+1"), 2)

    def test_ironscale_hydra_unpreventable_still_adds_counter_p2_sb_317(self) -> None:
        state, host = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "hydra_1", IRONSCALE_HYDRA_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
            ],
        )
        intent = IronscaleHydraPreventAndCounterIntent(
            controller="p1",
            source_ref="hydra_1",
            damage_source_ref="giant_1",
            recipient_ref="hydra_1",
            damage_amount=3,
            is_combat=True,
            can_be_prevented=False,
        )
        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["applies"])
        self.assertEqual(details["prevented_damage"], 0)
        self.assertEqual(details["remaining_damage"], 3)
        self.assertEqual(details["counters_added"], 1)
        self.assertEqual(details["reason"], "unpreventable_still_added_counter")
        self.assertEqual(state.cards["1"].counters.get("+1/+1"), 1)

    def test_ironscale_hydra_ignores_noncombat_and_noncreature_p2_sb_317(self) -> None:
        state, host = _make_state(
            self.card_db,
            battlefield_cards=[
                ("1", "hydra_1", IRONSCALE_HYDRA_OID, "p1"),
                ("2", "giant_1", HILL_GIANT_OID, "p2"),
            ],
            stack_cards=[("3", "bolt_1", LIGHTNING_BOLT_OID, "p2")],
        )
        # Non-combat damage from a creature.
        _, d_noncombat = execute_creation_intent(
            host,
            IronscaleHydraPreventAndCounterIntent(
                controller="p1",
                source_ref="hydra_1",
                damage_source_ref="giant_1",
                recipient_ref="hydra_1",
                damage_amount=3,
                is_combat=False,
            ),
        )
        self.assertFalse(d_noncombat["applies"])
        self.assertEqual(d_noncombat["prevented_damage"], 0)
        self.assertEqual(d_noncombat["remaining_damage"], 3)
        self.assertEqual(d_noncombat["counters_added"], 0)

        # Non-creature source.
        _, d_noncreature = execute_creation_intent(
            host,
            IronscaleHydraPreventAndCounterIntent(
                controller="p1",
                source_ref="hydra_1",
                damage_source_ref="bolt_1",
                recipient_ref="hydra_1",
                damage_amount=3,
                is_combat=True,
            ),
        )
        self.assertFalse(d_noncreature["applies"])
        self.assertEqual(d_noncreature["counters_added"], 0)

        # Wrong recipient.
        _, d_other = execute_creation_intent(
            host,
            IronscaleHydraPreventAndCounterIntent(
                controller="p1",
                source_ref="hydra_1",
                damage_source_ref="giant_1",
                recipient_ref="other_1",
                damage_amount=3,
                is_combat=True,
            ),
        )
        self.assertFalse(d_other["applies"])
        self.assertEqual(state.cards["1"].counters.get("+1/+1", 0), 0)

    def test_ironscale_hydra_stack_binding_p2_sb_317(self) -> None:
        _, host = _make_state(self.card_db)
        item = _make_stack_item(
            stack_id="1",
            ref="hydra_1",
            label="Ironscale Hydra",
            kind="replacement",
            controller="p1",
            source_object_id="1",
            effects=[{"op": IRONSCALE_HYDRA_OP}],
            extra_context={
                "damage_source_ref": "giant_1",
                "recipient_ref": "hydra_1",
                "damage_amount": 4,
                "is_combat": True,
                "can_be_prevented": False,
            },
        )
        bound = bind_p2_b7_17_effect(host, item, {"op": IRONSCALE_HYDRA_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["damage_source_ref"], "giant_1")
        self.assertEqual(bound["damage_amount"], 4)
        self.assertFalse(bound["can_be_prevented"])


if __name__ == "__main__":
    unittest.main()
