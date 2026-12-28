"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_tokens_costmods.py``."""

from __future__ import annotations
from capability_registry_support import build_cap_entry
from quorune.rules.capabilities import read_capability_registry_document

import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers

COBRA_TRAP_NAME = "Cobra Trap"
KITT_KANTO_NAME = "Kitt Kanto, Mayhem Diva"
RUKARUMEL_NAME = "Rukarumel, Biologist"
ALISTAIR_NAME = "Alistair, the Brigadier"
EMET_SELCH_NAME = "Emet-Selch of the Third Seat"
ADVANCED_RECONSTRUCTION_NAME = "Advanced Reconstruction"

COBRA_TRAP_CAPABILITY = "casting.alternative_cost.trap_noncreature_destroyed_by_opponent"
KITT_KANTO_CAPABILITY = "trigger.combat.tap_two_reflexive_pump_trample_goad"
RUKARUMEL_CAPABILITY = "continuous.layer4.chosen_creature_type_addition_multi_zone"
ALISTAIR_CAPABILITY = "trigger.attack.optional_mana_payment_historic_anthem"
EMET_SELCH_CAPABILITY = "trigger.life_loss.once_per_turn_graveyard_cast_exile_rider"
ADVANCED_RECONSTRUCTION_CAPABILITY = "trigger.first_main.mill_random_graveyard_exile_play"

COBRA_TRAP_TEMPLATE_ID = "cobra-trap-alternative-cost-v1"
KITT_KANTO_TEMPLATE_ID = "kitt-kanto-combat-tap-two-goad-v1"
RUKARUMEL_TEMPLATE_ID = "rukarumel-layer4-chosen-type-v1"
ALISTAIR_TEMPLATE_ID = "alistair-attack-pay-eight-historic-anthem-v1"
EMET_SELCH_TEMPLATE_ID = "emet-selch-life-loss-gy-cast-exile-v1"
ADVANCED_RECONSTRUCTION_TEMPLATE_ID = "advanced-reconstruction-l1-mill-random-exile-v1"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_tokens_costmods import (
    ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION,
    AdvancedReconstructionState,
    DestructionEvent,
    EMET_SELCH_COST_REDUCTION,
    EmetSelchTurnState,
    advance_reconstruction_level,
    advanced_reconstruction_active_reductions,
    advanced_reconstruction_graveyard_leave_trigger,
    advanced_reconstruction_main_phase_effect,
    alistair_attack_anthem_resolution,
    alistair_historic_cast_trigger,
    cast_cobra_trap,
    cobra_trap_alternative_cost_available,
    compute_total_spell_cost,
    emet_selch_opponent_life_loss_trigger,
    kitt_kanto_combat_trigger,
    kitt_kanto_etb_effect,
    rukarumel_activated_token_effect,
    rukarumel_effective_subtypes,
    validate_chosen_creature_type,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS: tuple[str, ...] = (
    ADVANCED_RECONSTRUCTION_CAPABILITY,
    ALISTAIR_CAPABILITY,
    COBRA_TRAP_CAPABILITY,
    EMET_SELCH_CAPABILITY,
    KITT_KANTO_CAPABILITY,
    RUKARUMEL_CAPABILITY,
)

_CARD_SPECS: tuple[tuple[str, str, str, int, int], ...] = (
    # (name, cap_id, template_id, expected_node_count, wired_node_index)
    (COBRA_TRAP_NAME, COBRA_TRAP_CAPABILITY, COBRA_TRAP_TEMPLATE_ID, 2, 0),
    (KITT_KANTO_NAME, KITT_KANTO_CAPABILITY, KITT_KANTO_TEMPLATE_ID, 2, 1),
    (RUKARUMEL_NAME, RUKARUMEL_CAPABILITY, RUKARUMEL_TEMPLATE_ID, 3, 1),
    (ALISTAIR_NAME, ALISTAIR_CAPABILITY, ALISTAIR_TEMPLATE_ID, 2, 1),
    (EMET_SELCH_NAME, EMET_SELCH_CAPABILITY, EMET_SELCH_TEMPLATE_ID, 2, 1),
    (
        ADVANCED_RECONSTRUCTION_NAME,
        ADVANCED_RECONSTRUCTION_CAPABILITY,
        ADVANCED_RECONSTRUCTION_TEMPLATE_ID,
        8,
        1,
    ),
)

_CAP_DEPS: dict[str, list[str]] = {
    COBRA_TRAP_CAPABILITY: [
        "casting.additional_cost.fixed_alternative",
        "casting.cost.modifier.fixed_query",
    ],
    KITT_KANTO_CAPABILITY: [
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
    ],
    RUKARUMEL_CAPABILITY: [],
    ALISTAIR_CAPABILITY: [
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
    ],
    EMET_SELCH_CAPABILITY: [
        "casting.cost.modifier.fixed_query",
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
    ],
    ADVANCED_RECONSTRUCTION_CAPABILITY: [
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
        "zone.mill.graveyard_arrival_history",
    ],
}


def _cap_entry(cap_id: str, dependencies: list[str] | None = None) -> dict[str, Any]:
    return build_cap_entry(
        cap_id=cap_id,
        official_rules=["111.1", "118.7a", "118.9", "601.2f", "603.1", "613.1d", "701.38"],
        dependencies=list(dependencies or []),
        implementation_components=[ "quorune.rules.p2_tokens_costmods", "quorune.compiler.p2_wire_tokens_costmods", ],
        summary=f"Bounded contract for {cap_id}.",
        inputs=["card state"],
        positive_tests=["test_p2_wire_tokens_costmods_all_cards_compile_exact"],
        negative_tests=["test_p2_wire_tokens_costmods_fail_closed_missing_capability"],
        interaction_tests=["test_p2_wire_tokens_costmods_all_cards_compile_exact"],
        multiplayer_tests=["test_p2_wire_tokens_costmods_kitt_kanto_goad_until_controller"],
        privacy_tests=["test_p2_wire_tokens_costmods_all_cards_compile_exact"],
        replay_tests=["test_p2_wire_tokens_costmods_all_cards_compile_exact"],
        dependency_fail_closed_rationale="Missing capabilities emit capability:missing blockers.",
        supported_profiles=list(_PROFILES),
        required_evidence=[ "positive", "negative", "interaction", "multiplayer", "privacy", "replay", ],
    )


def _build_registry(*, include_caps: tuple[str, ...] = _ALL_CAPS) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    dropped = set(_ALL_CAPS) - keep
    if dropped:
        changed = True
        while changed:
            changed = False
            for row in raw["capabilities"]:
                cid = row["id"]
                if cid not in dropped and dropped.intersection(row.get("dependencies", ())):
                    dropped.add(cid)
                    changed = True
    existing = [c for c in raw["capabilities"] if c["id"] not in set(_ALL_CAPS) and c["id"] not in dropped]
    added = [_cap_entry(cid, _CAP_DEPS[cid]) for cid in _ALL_CAPS if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))


def _legacy_scope(name):
    """Exercise the registered fallback only when its production grammar is unavailable."""
    if name == RUKARUMEL_NAME:
        return patch("quorune.compiler.cross_zone_type_addition_templates.cross_zone_type_addition_handler",
                     return_value=None)
    return nullcontext()


class TestP2WireTokensCostmodsCompiler(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    def test_p2_wire_tokens_costmods_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        by_face = {face: h for h in handlers for face in h.face_names}
        for name, cap_id, _template_id, _node_count, _wired_idx in _CARD_SPECS:
            self.assertIn(name, by_face)
            self.assertEqual(by_face[name].required_capabilities, (cap_id,))

    def test_production_type_addition_precedes_the_legacy_spec_with_or_without_its_capability(self):
        card = self.db.lookup(RUKARUMEL_NAME)
        for registry in (self.reg_with_caps, _registry_without_cap(RUKARUMEL_CAPABILITY)):
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            entry, addition, activation = ir.faces[0].nodes
            self.assertTrue(all(node.lowerable and node.exact for node in (entry, addition, activation)))
            self.assertEqual("static-cross-zone-chosen-subtype-and-nontoken-v1", addition.template_id)
            self.assertNotIn(RUKARUMEL_CAPABILITY, addition.capability_dependencies)
            self.assertIn("continuous.characteristics.cross_zone_chosen_creature_type",
                          addition.capability_dependencies)

    def test_p2_wire_tokens_costmods_all_cards_compile_exact(self) -> None:
        for name, cap_id, template_id, node_count, wired_idx in _CARD_SPECS:
            with self.subTest(card=name), _legacy_scope(name):
                card = self.db.lookup(name)
                self.assertIsNotNone(card)
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                self.assertEqual(len(ir.faces), 1)
                face = ir.faces[0]
                self.assertTrue(face.exact)
                self.assertEqual(len(face.nodes), node_count)
                wired = face.nodes[wired_idx]
                self.assertTrue(wired.exact)
                self.assertFalse(wired.lowerable)
                self.assertEqual(wired.template_id, template_id)
                self.assertIn(cap_id, wired.capability_dependencies)
                for idx, node in enumerate(face.nodes):
                    if idx != wired_idx:
                        self.assertTrue(node.exact)
                        self.assertTrue(node.lowerable)

                programs = generated_programs(
                    self.db,
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                for program in programs:
                    self.assertTrue(program.key)
                    self.assertTrue(program.label)
                    self.assertEqual(program.oracle_id, card.oracle_id)
                    self.assertTrue(program.ability_id)
                    self.assertTrue(program.active_zone)
                    self.assertTrue(program.event)

    def test_p2_wire_tokens_costmods_fail_closed_missing_capability(self) -> None:
        for name, cap_id, _template_id, _node_count, _wired_idx in _CARD_SPECS:
            with self.subTest(card=name, missing_cap=cap_id), _legacy_scope(name):
                card = self.db.lookup(name)
                reg = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    card,
                    capability_registry=reg,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertTrue(any(cap_id in b for b in blockers))

    def test_p2_wire_tokens_costmods_fail_closed_none_registry(self) -> None:
        for name, cap_id, _template_id, _node_count, _wired_idx in _CARD_SPECS:
            with self.subTest(card=name), _legacy_scope(name):
                card = self.db.lookup(name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertTrue(any(cap_id in b for b in blockers))


class TestP2WireTokensCostmodsRulings(unittest.TestCase):
    def test_p2_wire_tokens_costmods_cobra_trap_rulings(self) -> None:
        opp_destroy = DestructionEvent(
            controller="p1",
            was_noncreature_permanent=True,
            cause_verb="destroy",
            cause_controller="p2",
            turn_number=3,
        )
        exile_evt = DestructionEvent("p1", True, "exile", "p2", 3)
        sac_evt = DestructionEvent("p1", True, "sacrifice", "p2", 3)
        sba_evt = DestructionEvent("p1", True, "sba_loyalty", "p2", 3)
        self_destroy = DestructionEvent("p1", True, "destroy", "p1", 3)
        creature_destroy = DestructionEvent("p1", False, "destroy", "p2", 3)
        old_turn = DestructionEvent("p1", True, "destroy", "p2", 2)

        for bad in (exile_evt, sac_evt, sba_evt, self_destroy, creature_destroy, old_turn):
            self.assertFalse(
                cobra_trap_alternative_cost_available([bad], caster="p1", current_turn=3, opponents=["p2"])
            )
        self.assertTrue(
            cobra_trap_alternative_cost_available([opp_destroy], caster="p1", current_turn=3, opponents=["p2"])
        )

        # Alternative cost preserves mana value 6, applies cost increases/reductions to {G}
        alt_res = cast_cobra_trap(
            caster="p1",
            events=[opp_destroy],
            current_turn=3,
            opponents=["p2"],
            use_alternative_cost=True,
            generic_increases=(2,),
            extra_generic_reductions=(1,),
        )
        self.assertEqual(alt_res["pricing"]["mana_value"], 6)
        self.assertEqual({k: v for k, v in alt_res["pricing"]["total_cost"].items() if v}, {"GENERIC": 1, "G": 1})
        self.assertEqual(alt_res["effect"]["quantity"], 4)

        # Player may always decline alternative cost and pay normal cost
        normal_res = cast_cobra_trap(
            caster="p1",
            events=[opp_destroy],
            current_turn=3,
            opponents=["p2"],
            use_alternative_cost=False,
        )
        self.assertTrue(normal_res["alternative_available"])
        self.assertFalse(normal_res["pricing"]["used_alternative_cost"])
        self.assertEqual({k: v for k, v in normal_res["pricing"]["total_cost"].items() if v}, {"GENERIC": 4, "G": 2})

    def test_p2_wire_tokens_costmods_kitt_kanto_goad_until_controller(self) -> None:
        etb = kitt_kanto_etb_effect()
        self.assertEqual(etb["quantity"], 1)
        self.assertEqual(etb["characteristics"]["colors"], ["G", "W"])

        creatures = [
            {"object_id": "c1", "controller": "p1", "tapped": False, "types": ("creature",)},
            {"object_id": "c2", "controller": "p1", "tapped": False, "types": ("creature",)},
        ]
        target = {"object_id": "t1", "controller": "p2", "types": ("creature",)}
        res = kitt_kanto_combat_trigger(
            controller="p1",
            active_player="p2",
            creatures_to_tap=creatures,
            target_creature=target,
            pay_cost=True,
        )
        self.assertTrue(res["paid"])
        self.assertTrue(res["reflexive_triggered"])
        self.assertEqual(res["power_bonus"], 2)
        self.assertEqual(res["toughness_bonus"], 2)
        self.assertEqual(res["granted_keywords"], ("trample",))
        self.assertEqual(res["goaded_by"], "p1")
        # CR 701.38a: goaded until the goading player's (controller's) next turn
        self.assertEqual(res["goad_until"], "p1_next_turn")

    def test_p2_wire_tokens_costmods_rukarumel_rulings(self) -> None:
        self.assertEqual(validate_chosen_creature_type("Vampire"), "Vampire")
        for invalid in ("", "Vampire Knight", "artifact", "Jace", "Vehicle", "Treasure"):
            with self.assertRaises(ValueError):
                validate_chosen_creature_type(invalid)

        sliver_token = {
            "controller": "p1",
            "owner": "p1",
            "zone": "battlefield",
            "is_token": True,
            "types": ("creature",),
            "subtypes": ("Sliver",),
        }
        other_token = {
            "controller": "p1",
            "owner": "p1",
            "zone": "battlefield",
            "is_token": True,
            "types": ("creature",),
            "subtypes": ("Citizen",),
        }
        card_in_gy = {
            "controller": "p1",
            "owner": "p1",
            "zone": "graveyard",
            "is_token": False,
            "types": ("creature",),
            "subtypes": ("Bear",),
        }
        self.assertEqual(
            rukarumel_effective_subtypes(sliver_token, chosen_type="Warrior", source_controller="p1"),
            ("Sliver", "Warrior"),
        )
        self.assertEqual(
            rukarumel_effective_subtypes(other_token, chosen_type="Warrior", source_controller="p1"),
            ("Citizen",),
        )
        self.assertEqual(
            rukarumel_effective_subtypes(card_in_gy, chosen_type="Warrior", source_controller="p1"),
            ("Bear", "Warrior"),
        )
        self.assertEqual(rukarumel_activated_token_effect()["characteristics"]["subtypes"], ["Sliver"])

    def test_p2_wire_tokens_costmods_alistair_rulings(self) -> None:
        saga = {"types": ("enchantment",), "subtypes": ("Saga",)}
        artifact = {"types": ("artifact",), "subtypes": ()}
        legend = {"supertypes": ("legendary",), "types": ("creature",)}
        plain = {"types": ("creature",), "subtypes": ("Bear",)}
        self.assertIsNotNone(alistair_historic_cast_trigger(saga, caster="p1", controller="p1"))
        self.assertIsNone(alistair_historic_cast_trigger(plain, caster="p1", controller="p1"))

        res = alistair_attack_anthem_resolution(
            permanents_you_control=[saga, artifact, legend, plain],
            pay_eight=True,
            available_mana=8,
        )
        self.assertEqual(res["bonus"], 3)
        self.assertEqual(res["mana_spent"], 8)

        declined = alistair_attack_anthem_resolution(
            permanents_you_control=[saga, artifact, legend],
            pay_eight=False,
            available_mana=8,
        )
        self.assertFalse(declined["paid"])
        self.assertEqual(declined["bonus"], 0)

    def test_p2_wire_tokens_costmods_emet_selch_rulings(self) -> None:
        pricing = compute_total_spell_cost(
            "{3}{U}{U}",
            generic_increases=(1,),
            reduction_specs=(EMET_SELCH_COST_REDUCTION,),
            origin_zone="graveyard",
        )
        self.assertEqual(pricing["mana_value"], 5)
        self.assertEqual({k: v for k, v in pricing["total_cost"].items() if v}, {"GENERIC": 2, "U": 2})

        state = EmetSelchTurnState(turn_number=4)
        card = {"object_id": "i1", "owner": "p1", "zone": "graveyard", "types": ("sorcery",)}
        state2, out1 = emet_selch_opponent_life_loss_trigger(
            state,
            current_turn=4,
            opponents_who_lost_life=("p2", "p3"),
            target_card=card,
            controller="p1",
            cast_now=True,
        )
        self.assertTrue(out1["cast"])
        self.assertTrue(out1["ignore_timing_restrictions"])
        self.assertEqual(out1["replacement_destination_from_stack"], "exile")

        _, out2 = emet_selch_opponent_life_loss_trigger(
            state2,
            current_turn=4,
            opponents_who_lost_life=("p2",),
            target_card=card,
            controller="p1",
            cast_now=True,
        )
        self.assertFalse(out2["triggered"])

    def test_p2_wire_tokens_costmods_advanced_reconstruction_rulings(self) -> None:
        st = AdvancedReconstructionState(level=1, controller="p1")
        st_after_l1, l1_out = advanced_reconstruction_main_phase_effect(
            st,
            library=("lib1", "lib2"),
            graveyard=("gy1",),
            random_index=0,
        )
        self.assertEqual(l1_out["milled"], "lib1")
        self.assertTrue(l1_out["playable_this_turn"])
        self.assertTrue(l1_out["follow_normal_timing_rules"])

        st_l2 = advance_reconstruction_level(
            st_after_l1,
            is_active_player_turn=True,
            is_main_phase=True,
            stack_empty=True,
            available_red_mana=1,
            available_generic_mana=1,
        )
        l2_out = advanced_reconstruction_graveyard_leave_trigger(
            st_l2,
            cards_left_graveyard=("a", "b", "c"),
            opponents=("p2", "p3"),
        )
        self.assertIsNotNone(l2_out)
        self.assertEqual(l2_out["trigger_count"], 1)
        self.assertEqual(l2_out["damage_each_opponent"], 2)

        st_l3 = advance_reconstruction_level(
            st_l2,
            is_active_player_turn=True,
            is_main_phase=True,
            stack_empty=True,
            available_red_mana=1,
            available_generic_mana=1,
        )
        reductions = advanced_reconstruction_active_reductions(st_l3)
        self.assertEqual(reductions, (ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION,))
        exile_cost = compute_total_spell_cost("{3}{R}", reduction_specs=reductions, origin_zone="exile")
        hand_cost = compute_total_spell_cost("{3}{R}", reduction_specs=reductions, origin_zone="hand")
        self.assertEqual({k: v for k, v in exile_cost["total_cost"].items() if v}, {"GENERIC": 1, "R": 1})
        self.assertEqual({k: v for k, v in hand_cost["total_cost"].items() if v}, {"GENERIC": 3, "R": 1})


if __name__ == "__main__":
    unittest.main()
