"""Exact compiler wiring, fail-closed, and Scryfall ruling tests for p2-trample-men."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import random
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import (
    discover_p2_face_handlers,
    reset_p2_face_registry_cache,
)
from quorune.compiler.p2_wire_trample_menace import (
    CAP_UMARO,
    SOURCE,
    UMARO_DEPS,
    UMARO_TEMPLATE,
)

CAP_CRIMSON_HONOR_GUARD = "trigger.end_step.each_player_damage_unless_controls_commander"
CAP_MOLDGRAF_MONSTROSITY = "trigger.dies.self_exile_then_return_random_creatures"
CAP_ABADDON = "static.cast_from_hand.life_lost_cascade_grant"
CAP_KARI_ZEV = "trigger.attack.create_tapped_attacking_legendary_token_exile_eoc"
CAP_VINCENT = "trigger.combat_damage.chaos_power_threshold_other_opponents"
CAP_ANIKTHEA = "trigger.etb_or_attack.exile_graveyard_enchantment_zombie_token_copy"

CRIMSON_HONOR_GUARD_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_CRIMSON_HONOR_GUARD,
            "combat.damage.assignment.trample",
            "trigger.placement.apnap",
        }
    )
)
MOLDGRAF_MONSTROSITY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_MOLDGRAF_MONSTROSITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.return.random_own_graveyard_creature_branch",
        }
    )
)
ABADDON_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_ABADDON,
            "combat.damage.assignment.trample",
            "continuous.ability.conditional_stack_cascade",
            "trigger.keyword.cascade",
        }
    )
)
KARI_ZEV_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_KARI_ZEV,
            "combat.block.menace",
            "token.creation.fixed_attacking_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
VINCENT_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_VINCENT,
            "combat.block.menace",
            "counter.producer.fixed_effect",
            "damage.result.commander_combat_other_opponents",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)
ANIKTHEA_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_ANIKTHEA,
            "combat.block.menace",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

CRIMSON_HONOR_GUARD_TEMPLATE = "p2-trample-crimson-honor-guard-end-step-v1"
MOLDGRAF_MONSTROSITY_TEMPLATE = "p2-trample-moldgraf-monstrosity-dies-v1"
ABADDON_TEMPLATE = "p2-trample-abaddon-life-lost-cascade-v1"
KARI_ZEV_TEMPLATE = "p2-menace-kari-zev-attack-ragavan-v1"
VINCENT_TEMPLATE = "p2-menace-vincent-chaos-trigger-v1"
ANIKTHEA_TEMPLATE = "p2-menace-anikthea-etb-attack-token-copy-v1"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_trample_menace import (
    BlockerCombatState,
    UmaroMode,
    abaddon_grants_cascade,
    abaddon_life_lost_total,
    anikthea_grants_menace,
    assign_trample_damage,
    build_anikthea_token_copy,
    choose_umaro_mode_at_random,
    count_vincent_counter_triggers,
    create_ragavan_token_spec,
    exile_ragavan_at_end_of_combat,
    is_legal_anikthea_graveyard_target,
    is_legal_menace_block,
    resolve_crimson_honor_guard_end_step,
    resolve_moldgraf_monstrosity_dies,
    resolve_umaro_mode,
    resolve_vincent_chaos_trigger,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
PROFILE = "commander_review"

# (name, cap_id, target_idx, deps, template_id, expected_node_count, expected_generic_programs)
CARD_SPECS: tuple[tuple[str, str, int, tuple[str, ...], str, int, int], ...] = (
    (
        "Crimson Honor Guard",
        CAP_CRIMSON_HONOR_GUARD,
        1,
        CRIMSON_HONOR_GUARD_DEPS,
        CRIMSON_HONOR_GUARD_TEMPLATE,
        2,
        1,
    ),
    (
        "Moldgraf Monstrosity",
        CAP_MOLDGRAF_MONSTROSITY,
        1,
        MOLDGRAF_MONSTROSITY_DEPS,
        MOLDGRAF_MONSTROSITY_TEMPLATE,
        2,
        1,
    ),
    (
        "Umaro, Raging Yeti",
        CAP_UMARO,
        1,
        UMARO_DEPS,
        UMARO_TEMPLATE,
        2,
        1,
    ),
    (
        "Abaddon the Despoiler",
        CAP_ABADDON,
        1,
        ABADDON_DEPS,
        ABADDON_TEMPLATE,
        2,
        1,
    ),
    (
        "Kari Zev, Skyship Raider",
        CAP_KARI_ZEV,
        1,
        KARI_ZEV_DEPS,
        KARI_ZEV_TEMPLATE,
        2,
        1,
    ),
    (
        "Vincent, Vengeful Atoner",
        CAP_VINCENT,
        2,
        VINCENT_DEPS,
        VINCENT_TEMPLATE,
        3,
        2,
    ),
    (
        "Anikthea, Hand of Erebos",
        CAP_ANIKTHEA,
        2,
        ANIKTHEA_DEPS,
        ANIKTHEA_TEMPLATE,
        3,
        2,
    ),
)

EXPECTED_RULINGS_COUNTS: dict[str, int] = {
    "Crimson Honor Guard": 3,
    "Moldgraf Monstrosity": 2,
    "Umaro, Raging Yeti": 2,
    "Abaddon the Despoiler": 0,
    "Kari Zev, Skyship Raider": 3,
    "Vincent, Vengeful Atoner": 3,
    "Anikthea, Hand of Erebos": 4,
}


def _registry_with_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    caps: list[dict[str, object]] = raw["capabilities"]
    by_id = {entry["id"]: entry for entry in caps}

    for _, cap_id, _, deps, _, _, _ in CARD_SPECS:
        external_deps = [d for d in deps if d != cap_id]
        profiles = (
            ["commander_duel", "commander_review"]
            if cap_id == CAP_CRIMSON_HONOR_GUARD
            else ["traditional", "commander_duel", "commander_review"]
        )
        if cap_id in by_id:
            entry = by_id[cap_id]
            entry["status"] = "trusted"
            entry["blockers"] = []
            entry["dependencies"] = external_deps
            entry["supported_profiles"] = profiles
        else:
            caps.append(
                {
                    "id": cap_id,
                    "version": 1,
                    "status": "trusted",
                    "applicability": {
                        "summary": f"P2 wire handler for {cap_id}.",
                        "inputs": ["pinned catalog oracle text"],
                        "outputs": ["exact typed Oracle IR node"],
                        "exclusions": ["unmatched face text or missing capability"],
                    },
                    "official_rules": ["603.2"],
                    "supported_profiles": profiles,
                    "dependencies": external_deps,
                    "implementation_components": [
                        "quorune.compiler.p2_wire_trample_menace.P2_FACE_HANDLERS",
                    ],
                    "dependency_fail_closed_status": "passed",
                    "dependency_fail_closed_rationale": (
                        "Fails closed in test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed."
                    ),
                    "implementation_mutation_status": "killed",
                    "implementation_mutation_rationale": "Fails closed on mismatched text or missing capability.",
                    "required_evidence": [
                        "positive",
                        "negative",
                        "interaction",
                        "multiplayer",
                        "privacy",
                        "replay",
                    ],
                    "positive_tests": [
                        "test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed"
                    ],
                    "negative_tests": [
                        "test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed"
                    ],
                    "interaction_tests": [
                        "test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed"
                    ],
                    "multiplayer_tests": [
                        "test_p2_wire_trample_menace_crimson_honor_guard_and_vincent_rulings"
                    ],
                    "privacy_tests": [
                        "test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed"
                    ],
                    "replay_tests": [
                        "test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed"
                    ],
                    "blockers": [],
                }
            )
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = read_capability_registry_document(REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry.get("id") not in removed]
    for entry in raw["capabilities"]:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(card_ir: object) -> set[str]:
    return {
        blocker
        for residual in card_ir.material_residuals  # type: ignore[attr-defined]
        for blocker in residual.blockers
    }


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(f"file:{PINNED_DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY published_at, id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class P2WireTrampleMenaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_caps(cls.base_registry)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def tearDown(self) -> None:
        reset_p2_face_registry_cache()

    def test_p2_wire_trample_menace_handlers_discovered(self) -> None:
        reset_p2_face_registry_cache()
        handlers = discover_p2_face_handlers(refresh=True)
        owned = {
            name
            for h in handlers
            if h.source == SOURCE
            for name in h.face_names
        }
        expected = {spec[0] for spec in CARD_SPECS}
        self.assertEqual(expected, owned)

    def test_p2_wire_trample_menace_all_cards_compile_exact_and_fail_closed(self) -> None:
        for name, cap_id, target_idx, deps, template_id, node_count, expected_progs in CARD_SPECS:
            with self.subTest(card=name):
                rec = self.db.lookup(name, fuzzy=False)
                self.assertIsNotNone(rec)

                # Positive: compiles exact with zero residuals under reg_with_caps.
                ir = compile_oracle_card(
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual("exact", ir.status, f"{name} residuals={ir.material_residuals!r}")
                self.assertEqual((), ir.material_residuals)
                self.assertTrue(ir.faces[0].exact)
                self.assertEqual(node_count, len(ir.faces[0].nodes))

                wired = ir.faces[0].nodes[target_idx]
                self.assertTrue(wired.exact)
                self.assertFalse(wired.lowerable)
                self.assertEqual(template_id, wired.template_id)
                self.assertEqual(tuple(sorted(deps)), wired.capability_dependencies)
                self.assertEqual(PROFILE, wired.capability_profile)
                self.assertTrue(wired.capability_closure)

                # Already-exact sibling nodes remain exact.
                for idx, node in enumerate(ir.faces[0].nodes):
                    if idx != target_idx:
                        self.assertTrue(node.exact)
                        self.assertEqual((), node.residual_ids)

                # Generic SemanticProgram lowering remains clean (no invalid ops).
                programs = generated_programs(
                    self.db,
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual(expected_progs, len(programs))
                for program in programs:
                    self.assertEqual(rec.oracle_id, program.oracle_id)
                    self.assertTrue(program.key)
                    self.assertTrue(program.label)
                    self.assertTrue(program.active_zone)

                # Negative 1: fail closed when the card's required capability is missing.
                stripped = _registry_without(self.base_registry, cap_id)
                ir_stripped = compile_oracle_card(
                    rec,
                    capability_registry=stripped,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", ir_stripped.status)
                self.assertTrue(ir_stripped.material_residuals)
                self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

                # Negative 2: fail closed when no capability registry is supplied.
                ir_none = compile_oracle_card(
                    rec,
                    capability_registry=None,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", ir_none.status)
                self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_trample_menace_scryfall_rulings_inventory(self) -> None:
        for name, expected_count in EXPECTED_RULINGS_COUNTS.items():
            with self.subTest(card=name):
                rec = self.db.lookup(name, fuzzy=False)
                self.assertIsNotNone(rec)
                rulings = _fetch_rulings(rec.oracle_id)
                self.assertEqual(expected_count, len(rulings))

    def test_p2_wire_trample_menace_shared_combat_helpers(self) -> None:
        self.assertTrue(is_legal_menace_block(0))
        self.assertFalse(is_legal_menace_block(1))
        self.assertTrue(is_legal_menace_block(2))
        self.assertTrue(is_legal_menace_block(1, has_menace_kw=False))

        assignment = assign_trample_damage(
            6,
            (BlockerCombatState(ref="b1", toughness=3, marked_damage=1),),
            has_trample_kw=True,
        )
        self.assertEqual((("b1", 2),), assignment.blocker_damage)
        self.assertEqual(4, assignment.excess_to_defender)

    def test_p2_wire_trample_menace_crimson_honor_guard_and_vincent_rulings(self) -> None:
        # Crimson Honor Guard: any player's commander counts; controller takes 4 if none.
        stolen_commander = ({"controller": "p2", "is_commander": True, "zone": "battlefield"},)
        res_p2 = resolve_crimson_honor_guard_end_step("p2", stolen_commander)
        self.assertTrue(res_p2.controlled_a_commander)
        self.assertEqual(0, res_p2.damage_dealt)

        res_p1 = resolve_crimson_honor_guard_end_step("p1", stolen_commander)
        self.assertFalse(res_p1.controlled_a_commander)
        self.assertEqual(4, res_p1.damage_dealt)

        # Vincent: batches combat damage per damaged player; Chaos checks power >= 7 at resolution.
        self.assertEqual(
            2,
            count_vincent_counter_triggers(
                "p1",
                (
                    {"source_controller": "p1", "damaged_player": "p2", "amount": 2},
                    {"source_controller": "p1", "damaged_player": "p2", "amount": 3},
                    {"source_controller": "p1", "damaged_player": "p3", "amount": 1},
                ),
            ),
        )
        chaos_miss = resolve_vincent_chaos_trigger(
            controller="p1",
            damaged_opponent="p2",
            combat_damage_amount=5,
            vincent_power_at_resolution=6,
            all_seats=("p1", "p2", "p3", "p4"),
        )
        self.assertFalse(chaos_miss.triggered)
        self.assertEqual((), chaos_miss.damage_by_opponent)

        chaos_hit = resolve_vincent_chaos_trigger(
            controller="p1",
            damaged_opponent="p2",
            combat_damage_amount=7,
            vincent_power_at_resolution=7,
            all_seats=("p1", "p2", "p3", "p4"),
        )
        self.assertTrue(chaos_hit.triggered)
        self.assertEqual((("p3", 7), ("p4", 7)), chaos_hit.damage_by_opponent)

    def test_p2_wire_trample_menace_moldgraf_and_umaro_rulings(self) -> None:
        # Moldgraf: still returns up to 2 creature cards even when self was already moved out of GY.
        gy = (
            {"ref": "c1", "type_line": "Creature — Elf"},
            {"ref": "c2", "type_line": "Creature — Beast"},
            {"ref": "l1", "type_line": "Land — Forest"},
        )
        res = resolve_moldgraf_monstrosity_dies(
            "moldgraf-1",
            gy,
            choose_indices=lambda n, k: (0, 1),
        )
        self.assertFalse(res.exiled_self)
        self.assertEqual(("c1", "c2"), res.returned_refs)

        # Umaro: burn mode cannot be chosen if no legal target exists (2025-06-06 ruling).
        for seed in range(20):
            picked = choose_umaro_mode_at_random(
                rng=random.Random(seed),
                burn_has_legal_target=False,
            )
            self.assertIn(picked, (UmaroMode.PUMP_TRAMPLE, UmaroMode.WHEEL))

        # Verify choose_index receives count=2 when burn has no legal target.
        seen_counts: list[int] = []
        picked_idx = choose_umaro_mode_at_random(
            choose_index=lambda count: (seen_counts.append(count) or 1),
            burn_has_legal_target=False,
        )
        self.assertEqual([2], seen_counts)
        self.assertEqual(UmaroMode.WHEEL, picked_idx)

        pump = resolve_umaro_mode(
            UmaroMode.PUMP_TRAMPLE,
            source_ref="umaro-1",
            controller="p1",
            battlefield_permanents=(
                {"ref": "umaro-1", "controller": "p1", "type_line": "Legendary Creature — Yeti Berserker"},
                {"ref": "ally-1", "controller": "p1", "type_line": "Creature — Bear"},
            ),
        )
        self.assertEqual(("ally-1",), pump.buffed_creature_refs)
        self.assertEqual(3, pump.power_delta)
        self.assertEqual(("trample",), pump.granted_keywords)

    def test_p2_wire_trample_menace_abaddon_kari_zev_and_anikthea_rulings(self) -> None:
        # Abaddon: cumulative opponent life lost (ignores controller).
        life_lost = {"p1": 10, "p2": 3, "p3": 2}
        self.assertEqual(5, abaddon_life_lost_total("p1", life_lost))
        self.assertTrue(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p1",
                spell_controller="p1",
                spell_origin="hand",
                spell_mana_value=5,
                life_lost_by_seat=life_lost,
            )
        )
        self.assertFalse(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p1",
                spell_controller="p1",
                spell_origin="graveyard",
                spell_mana_value=2,
                life_lost_by_seat=life_lost,
            )
        )

        # Kari Zev: Ragavan enters tapped and attacking, doesn't trigger attack abilities, exiled at EOC.
        ragavan = create_ragavan_token_spec(
            token_ref="rag-1",
            controller="p1",
            attacking_target_ref="p3",
        )
        self.assertTrue(ragavan.tapped)
        self.assertTrue(ragavan.attacking)
        self.assertFalse(ragavan.triggers_attack_abilities)
        self.assertEqual("p3", ragavan.attacking_target_ref)
        exiled, remaining = exile_ragavan_at_end_of_combat(
            "rag-1",
            ({"ref": "rag-1", "name": "Ragavan"}, {"ref": "other-tok", "name": "Treasure"}),
        )
        self.assertTrue(exiled)
        self.assertEqual(1, len(remaining))
        self.assertEqual("other-tok", remaining[0]["ref"])

        # Anikthea: menace lord static + 3/3 black Zombie token copy with X=0 & printed characteristics.
        self.assertTrue(
            anikthea_grants_menace(
                anikthea_ref="anik-1",
                anikthea_controller="p1",
                candidate_permanent={
                    "ref": "enc-1",
                    "controller": "p1",
                    "type_line": "Enchantment Creature — Spirit",
                },
            )
        )
        self.assertFalse(
            is_legal_anikthea_graveyard_target(
                {"zone": "graveyard", "owner": "p1", "type_line": "Enchantment — Aura"},
                controller="p1",
            )
        )
        token = build_anikthea_token_copy(
            {
                "ref": "gy-enc-1",
                "name": "Hydra's Growth",
                "zone": "graveyard",
                "owner": "p1",
                "type_line": "Enchantment — Shrine",
                "mana_cost": "{X}{W}{B}",
                "oracle_text": "Shrine text",
            },
            token_ref="tok-1",
            controller="p1",
        )
        self.assertEqual(("B",), token["colors"])
        self.assertEqual(3, token["power"])
        self.assertEqual(3, token["toughness"])
        self.assertIn("Creature", token["types"])
        self.assertIn("Zombie", token["subtypes"])
        self.assertTrue(token["copies_printed_characteristics_only"])
        self.assertTrue(token["x_is_zero"])
        self.assertEqual("{X}{W}{B}", token["mana_cost"])


if __name__ == "__main__":
    unittest.main()
