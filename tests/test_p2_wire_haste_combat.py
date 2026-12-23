"""Exact compiler wiring, fail-closed, and Scryfall ruling tests for p2-haste-atk."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import (
    discover_p2_face_handlers,
    reset_p2_face_registry_cache,
)
# Constants migrated from retired quorune.compiler.p2_wire_haste_combat to p2_wire_specs/sb_3.json.
CAP_CHAOS_DRAGON = 'trigger.combat_begin.each_player_d20_highest_opponent_cant_attack'
CAP_CLOUD_EX_SOLDIER = 'trigger.attack.draw_per_equipped_attacker_power_threshold_treasures'
CAP_GARNA = 'trigger.etb.return_graveyard_creatures_put_this_turn_to_hand'
CAP_HOSTILITY = 'replacement.damage.prevent_spell_to_opponent_create_elemental_shaman_tokens'
CAP_LIGHTNING_RUNNER = 'trigger.attack.energy_gain_optional_pay_eight_untap_extra_combat'
CAP_SKULLBRIAR = 'static.zone_change.retain_counters_except_hand_library'
CAP_TERRITORIAL_HELLKITE = 'trigger.combat_begin.random_unattacked_opponent_must_attack_or_tap'
CHAOS_DRAGON_DEPS = ('combat.declaration.typed_components', 'trigger.combat_begin.each_player_d20_highest_opponent_cant_attack', 'trigger.placement.apnap')
CHAOS_DRAGON_TEMPLATE = 'p2-chaos-dragon-begin-combat-d20-v1'
CLOUD_EX_SOLDIER_DEPS = ('attachment.action.targeted_equipment', 'trigger.attack.draw_per_equipped_attacker_power_threshold_treasures', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
CLOUD_EX_SOLDIER_TEMPLATE = 'p2-cloud-ex-soldier-attack-trigger-v1'
GARNA_DEPS = ('trigger.etb.return_graveyard_creatures_put_this_turn_to_hand', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap', 'zone.move.current_turn_graveyard_arrivals')
GARNA_TEMPLATE = 'p2-garna-etb-graveyard-return-v1'
HOSTILITY_DEPS = ('combat.attack.haste', 'damage.prevention.aftermath.token_creation', 'replacement.damage.prevent_spell_to_opponent_create_elemental_shaman_tokens')
HOSTILITY_TEMPLATE = 'p2-hostility-spell-damage-prevention-tokens-v1'
LIGHTNING_RUNNER_DEPS = ('cost.energy.fixed_resolution_payment', 'trigger.attack.energy_gain_optional_pay_eight_untap_extra_combat', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'turn.phase.extra_combat_after_current')
LIGHTNING_RUNNER_TEMPLATE = 'p2-lightning-runner-attack-energy-extra-combat-v1'
SKULLBRIAR_DEPS = ('counter.producer.fixed_effect', 'static.zone_change.retain_counters_except_hand_library', 'trigger.event.normalized_zone_change')
SKULLBRIAR_TEMPLATE = 'p2-skullbriar-retain-counters-zone-change-v1'
TERRITORIAL_HELLKITE_DEPS = ('combat.declaration.typed_components', 'trigger.combat_begin.random_unattacked_opponent_must_attack_or_tap', 'trigger.placement.apnap')
TERRITORIAL_HELLKITE_TEMPLATE = 'p2-territorial-hellkite-begin-combat-v1'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_haste_combat import (
    ELEMENTAL_SHAMAN_TOKEN_SPEC,
    GarnaReturnCandidate,
    chaos_dragon_attack_constraints,
    chaos_dragon_can_attack_recipient,
    choose_territorial_hellkite_opponent,
    evaluate_hostility_damage_prevention,
    evaluate_hostility_graveyard_shuffle,
    garna_grants_haste,
    hellkite_attack_requirement,
    lightning_runner_extra_combat_effect,
    resolve_chaos_dragon_d20_roll,
    resolve_cloud_attack_trigger,
    resolve_lightning_runner_attack_trigger,
    resolve_skullbriar_combat_damage,
    resolve_skullbriar_zone_change_counters,
    select_garna_return_cards,
    skullbriar_effective_pt,
    validate_equipment_attach_to_creature,
    validate_hellkite_attack_choice,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
PROFILE = "commander_review"

CARD_SPECS: tuple[tuple[str, str, int, tuple[str, ...], str, int, int], ...] = (
    # (name, cap_id, target_idx, deps, template_id, expected_node_count, expected_generic_programs)
    (
        "Territorial Hellkite",
        CAP_TERRITORIAL_HELLKITE,
        1,
        TERRITORIAL_HELLKITE_DEPS,
        TERRITORIAL_HELLKITE_TEMPLATE,
        2,
        1,
    ),
    (
        "Chaos Dragon",
        CAP_CHAOS_DRAGON,
        2,
        CHAOS_DRAGON_DEPS,
        CHAOS_DRAGON_TEMPLATE,
        3,
        2,
    ),
    (
        "Cloud, Ex-SOLDIER",
        CAP_CLOUD_EX_SOLDIER,
        2,
        CLOUD_EX_SOLDIER_DEPS,
        CLOUD_EX_SOLDIER_TEMPLATE,
        3,
        2,
    ),
    (
        "Garna, the Bloodflame",
        CAP_GARNA,
        1,
        GARNA_DEPS,
        GARNA_TEMPLATE,
        3,
        2,
    ),
    (
        "Hostility",
        CAP_HOSTILITY,
        1,
        HOSTILITY_DEPS,
        HOSTILITY_TEMPLATE,
        3,
        2,
    ),
    (
        "Lightning Runner",
        CAP_LIGHTNING_RUNNER,
        1,
        LIGHTNING_RUNNER_DEPS,
        LIGHTNING_RUNNER_TEMPLATE,
        2,
        1,
    ),
    (
        "Skullbriar, the Walking Grave",
        CAP_SKULLBRIAR,
        2,
        SKULLBRIAR_DEPS,
        SKULLBRIAR_TEMPLATE,
        3,
        2,
    ),
)

EXPECTED_RULINGS_COUNTS: dict[str, int] = {
    "Territorial Hellkite": 5,
    "Chaos Dragon": 11,
    "Cloud, Ex-SOLDIER": 1,
    "Garna, the Bloodflame": 1,
    "Hostility": 4,
    "Lightning Runner": 10,
    "Skullbriar, the Walking Grave": 7,
}


def _registry_with_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    caps: list[dict[str, object]] = raw["capabilities"]
    by_id = {entry["id"]: entry for entry in caps}

    for _, cap_id, _, deps, _, _, _ in CARD_SPECS:
        external_deps = [d for d in deps if d != cap_id]
        profiles = ["commander_review"] if cap_id == CAP_GARNA else [
            "traditional",
            "commander_duel",
            "commander_review",
        ]
        if cap_id in by_id:
            entry = by_id[cap_id]
            entry["status"] = "trusted"
            entry["blockers"] = []
            entry["dependencies"] = external_deps
            entry["supported_profiles"] = profiles
        else:
            caps.append({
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
                    "quorune.compiler.p2_wire_haste_combat.P2_FACE_HANDLERS",
                ],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Fails closed in test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed.",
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
                "positive_tests": ["test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed"],
                "negative_tests": ["test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed"],
                "interaction_tests": ["test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed"],
                "multiplayer_tests": ["test_p2_wire_haste_combat_territorial_hellkite_rulings"],
                "privacy_tests": ["test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed"],
                "replay_tests": ["test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed"],
                "blockers": [],
            })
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


class P2WireHasteCombatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_caps(cls.base_registry)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def tearDown(self) -> None:
        reset_p2_face_registry_cache()

    def test_p2_wire_haste_combat_handlers_discovered(self) -> None:
        reset_p2_face_registry_cache()
        handlers = discover_p2_face_handlers(refresh=True)
        owned = {
            name
            for h in handlers
            if h.source == "p2_wire_haste_combat"
            for name in h.face_names
        }
        expected = {spec[0] for spec in CARD_SPECS}
        self.assertEqual(expected, owned)

    def test_p2_wire_haste_combat_all_cards_compile_exact_and_fail_closed(self) -> None:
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

    def test_p2_wire_haste_combat_scryfall_rulings_inventory(self) -> None:
        total = 0
        for name, expected_count in EXPECTED_RULINGS_COUNTS.items():
            rec = self.db.lookup(name, fuzzy=False)
            self.assertIsNotNone(rec)
            rulings = _fetch_rulings(rec.oracle_id)
            self.assertEqual(expected_count, len(rulings), f"{name} ruling count mismatch")
            total += len(rulings)
        self.assertEqual(39, total)

    def test_p2_wire_haste_combat_territorial_hellkite_rulings(self) -> None:
        choice = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("A", "B", "C", "D"),
            attacked_last_combat=("B",),
            seed="seed-1",
            instruction_key="hellkite-1",
        )
        self.assertEqual(("C", "D"), choice.eligible_opponents)
        self.assertIn(choice.chosen_opponent, ("C", "D"))
        self.assertFalse(choice.tap_self)
        req = hellkite_attack_requirement("hk-1", choice)
        self.assertIsNotNone(req)

        # Tap fallback when no eligible opponent remains.
        tapped = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("A", "B"),
            attacked_last_combat=("B",),
            seed="seed-2",
            instruction_key="hellkite-2",
        )
        self.assertTrue(tapped.tap_self)
        self.assertIsNone(tapped.chosen_opponent)
        self.assertIsNone(hellkite_attack_requirement("hk-1", tapped))

        # 2017-08-25 rulings: planeswalker vs player, costs, can't attack.
        chosen = choice.chosen_opponent
        assert chosen is not None
        self.assertTrue(validate_hellkite_attack_choice(choice, declared_player=chosen).is_legal)
        self.assertFalse(
            validate_hellkite_attack_choice(
                choice, declared_player=chosen, declared_is_planeswalker=True
            ).is_legal
        )
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player=None, cost_to_attack_at_all=True
            ).is_legal
        )
        self.assertFalse(
            validate_hellkite_attack_choice(
                choice, declared_player="B", cost_to_attack_at_all=True
            ).is_legal
        )
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player="B", cost_to_attack_chosen_player=True
            ).is_legal
        )
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player=None, can_attack_chosen_player=False
            ).is_legal
        )

    def test_p2_wire_haste_combat_chaos_dragon_rulings(self) -> None:
        # Tie among opponents prohibits both tied opponents and their planeswalkers.
        tied = resolve_chaos_dragon_d20_roll(
            controller="A",
            active_players=("A", "B", "C", "D"),
            seed="seed-cd",
            instruction_key="cd-1",
            roll_overrides={"A": 10, "B": 18, "C": 18, "D": 5},
        )
        self.assertEqual(18, tied.highest)
        self.assertEqual(("B", "C"), tied.prohibited_players)
        self.assertFalse(chaos_dragon_can_attack_recipient(tied, defending_player="B"))
        self.assertFalse(chaos_dragon_can_attack_recipient(tied, defending_player="C", is_planeswalker=True))
        self.assertTrue(chaos_dragon_can_attack_recipient(tied, defending_player="D"))
        legal, req = chaos_dragon_attack_constraints(
            "cd-1",
            tied,
            (("player:B", "B"), ("pw:C", "C"), ("player:D", "D")),
        )
        self.assertEqual(("player:D",), legal)
        self.assertIsNotNone(req)

        # Controller winning strictly removes all restrictions.
        won = resolve_chaos_dragon_d20_roll(
            controller="A",
            active_players=("A", "B", "C"),
            seed="seed-cd",
            instruction_key="cd-2",
            roll_overrides={"A": 20, "B": 19, "C": 12},
        )
        self.assertFalse(won.has_restriction)
        self.assertEqual((), won.prohibited_players)

    def test_p2_wire_haste_combat_cloud_ex_soldier_rulings(self) -> None:
        # 2025-06-06 ruling: can't choose Equipment that can't legally attach.
        self.assertTrue(validate_equipment_attach_to_creature(controller="A", equipment_id=None))
        self.assertFalse(
            validate_equipment_attach_to_creature(
                controller="A",
                equipment_id="eq-1",
                equipment_controller="A",
                is_equipment=True,
                can_legally_attach=False,
            )
        )
        self.assertTrue(
            validate_equipment_attach_to_creature(
                controller="A",
                equipment_id="eq-1",
                equipment_controller="A",
                is_equipment=True,
                can_legally_attach=True,
            )
        )
        creatures = [
            {"controller": "A", "attacking": True, "equipped": True},
            {"controller": "A", "attacking": True, "equipped": False},
            {"controller": "A", "attacking": False, "equipped": True},
            {"controller": "A", "attacking": True, "equipped": True, "phased_out": True},
            {"controller": "B", "attacking": True, "equipped": True},
        ]
        res_low = resolve_cloud_attack_trigger(controller="A", cloud_power=6, creatures=creatures)
        self.assertEqual(1, res_low.draw_count)
        self.assertEqual(0, res_low.treasure_count)
        res_high = resolve_cloud_attack_trigger(controller="A", cloud_power=7, creatures=creatures)
        self.assertEqual(1, res_high.draw_count)
        self.assertEqual(2, res_high.treasure_count)

    def test_p2_wire_haste_combat_garna_rulings(self) -> None:
        self.assertFalse(
            garna_grants_haste(
                source_object_id="g1",
                source_controller="A",
                candidate_object_id="g1",
                candidate_controller="A",
                candidate_is_creature=True,
            )
        )
        self.assertTrue(
            garna_grants_haste(
                source_object_id="g1",
                source_controller="A",
                candidate_object_id="c2",
                candidate_controller="A",
                candidate_is_creature=True,
            )
        )
        # 2018-12-07 ruling: if Garna itself is in graveyard from this turn, it returns too.
        cards = [
            GarnaReturnCandidate("garna", "A", True, False, "graveyard", 5),
            GarnaReturnCandidate("bear", "A", True, False, "graveyard", 5),
            GarnaReturnCandidate("old-bear", "A", True, False, "graveyard", 4),
            GarnaReturnCandidate("token", "A", True, True, "graveyard", 5),
            GarnaReturnCandidate("bolt", "A", False, False, "graveyard", 5),
            GarnaReturnCandidate("opp", "B", True, False, "graveyard", 5),
        ]
        self.assertEqual(("bear", "garna"), select_garna_return_cards(cards, owner="A", current_turn=5))

    def test_p2_wire_haste_combat_hostility_rulings(self) -> None:
        prev = evaluate_hostility_damage_prevention(
            hostility_controller="A",
            source_controller="A",
            is_spell=True,
            recipient_player="B",
            damage_amount=3,
        )
        self.assertTrue(prev.applies)
        self.assertEqual(0, prev.remaining_damage)
        self.assertEqual(3, prev.tokens_to_create)
        self.assertEqual(ELEMENTAL_SHAMAN_TOKEN_SPEC, prev.token_spec)

        # Unpreventable damage or non-spell damage does not apply.
        self.assertFalse(
            evaluate_hostility_damage_prevention(
                hostility_controller="A",
                source_controller="A",
                is_spell=True,
                recipient_player="B",
                damage_amount=3,
                damage_preventable=False,
            ).applies
        )
        self.assertFalse(
            evaluate_hostility_damage_prevention(
                hostility_controller="A",
                source_controller="A",
                is_spell=False,
                recipient_player="B",
                damage_amount=3,
            ).applies
        )

        # 2007-10-01 rulings for graveyard shuffle trigger.
        self.assertFalse(evaluate_hostility_graveyard_shuffle(entered_graveyard=False).triggered)
        self.assertFalse(
            evaluate_hostility_graveyard_shuffle(
                entered_graveyard=True, has_ability_in_graveyard=False
            ).triggered
        )
        removed = evaluate_hostility_graveyard_shuffle(
            entered_graveyard=True, still_in_graveyard_at_resolution=False
        )
        self.assertTrue(removed.triggered)
        self.assertFalse(removed.move_card_to_library)
        self.assertTrue(removed.shuffle_library)

    def test_p2_wire_haste_combat_lightning_runner_rulings(self) -> None:
        paid = resolve_lightning_runner_attack_trigger(
            controller="A",
            current_energy=6,
            pay_energy=True,
            controlled_creature_ids=("lr", "helper-nonattacker"),
        )
        self.assertEqual(8, paid.energy_after_gain)
        self.assertEqual(0, paid.energy_final)
        self.assertEqual(("helper-nonattacker", "lr"), paid.untap_creature_ids)
        self.assertEqual(1, paid.extra_combat_phases_added)
        self.assertTrue(lightning_runner_extra_combat_effect())

        declined = resolve_lightning_runner_attack_trigger(
            controller="A",
            current_energy=6,
            pay_energy=False,
            controlled_creature_ids=("lr",),
        )
        self.assertEqual(8, declined.energy_final)
        self.assertEqual(0, declined.extra_combat_phases_added)

        with self.assertRaises(ValueError):
            resolve_lightning_runner_attack_trigger(
                controller="A",
                current_energy=5,
                pay_energy=True,
                controlled_creature_ids=("lr",),
            )

    def test_p2_wire_haste_combat_skullbriar_rulings(self) -> None:
        self.assertEqual(
            1,
            resolve_skullbriar_combat_damage(
                is_combat_damage=True, recipient_is_player=True, damage_amount=10
            ),
        )
        self.assertEqual(
            0,
            resolve_skullbriar_combat_damage(
                is_combat_damage=False, recipient_is_player=True, damage_amount=5
            ),
        )
        # 2011-09-22 rulings: retains all counters except hand/library; not placed; copy stops retaining.
        kept = resolve_skullbriar_zone_change_counters(
            origin_zone="battlefield",
            destination_zone="command",
            counters={"+1/+1": 2, "shield": 1},
        )
        self.assertTrue(kept.counters_retained)
        self.assertFalse(kept.counts_as_placed)
        self.assertTrue(kept.retains_on_future_moves)
        self.assertEqual({"+1/+1": 2, "shield": 1}, kept.counter_dict())

        lost_hand = resolve_skullbriar_zone_change_counters(
            origin_zone="battlefield",
            destination_zone="hand",
            counters={"+1/+1": 2},
        )
        self.assertFalse(lost_hand.counters_retained)
        self.assertEqual({}, lost_hand.counter_dict())

        copy_move = resolve_skullbriar_zone_change_counters(
            origin_zone="battlefield",
            destination_zone="graveyard",
            counters={"+1/+1": 2},
            is_copy=True,
        )
        self.assertTrue(copy_move.counters_retained)
        self.assertFalse(copy_move.retains_on_future_moves)

        yixlid = resolve_skullbriar_zone_change_counters(
            origin_zone="graveyard",
            destination_zone="battlefield",
            counters={"+1/+1": 2},
            has_ability_in_origin_zone=False,
        )
        self.assertFalse(yixlid.counters_retained)
        self.assertEqual((2, 2), skullbriar_effective_pt(1, 1, {"+1/+1": 1}))


if __name__ == "__main__":
    unittest.main()
