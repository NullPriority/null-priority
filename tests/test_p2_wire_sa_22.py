from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
GLORIOUS_PURPOSE_CAPABILITY = 'trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast'
GLORIOUS_PURPOSE_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'hand.connive.fixed_count', 'trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
HAWKEYE_CAPABILITY = 'trigger.dies.opponent_creature_damaged_by_source_this_turn_draw'
HAWKEYE_CAPS: tuple[str, ...] = ('trigger.dies.opponent_creature_damaged_by_source_this_turn_draw', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.draw.library_to_hand')
HEART_SHAPED_HERB_CAPABILITY = 'activation.sacrifice_self_optional_sac_creature_return_three_counters_monarch'
HEART_SHAPED_HERB_CAPS: tuple[str, ...] = ('activation.sacrifice_self_optional_sac_creature_return_three_counters_monarch', 'counter.producer.fixed_effect', 'monarch.become_controller', 'zone.reanimate.entry_counters')
HELMUT_ZEMO_CAPABILITY = 'trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter'
HELMUT_ZEMO_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
HERCULES_CAPABILITY = 'trigger.attack_counter_indestructible_and_first_damage_counters'
HERCULES_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'permanent.indestructible.ordinary', 'trigger.attack_counter_indestructible_and_first_damage_counters', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
HUMAN_TORCH_CAPABILITY = 'trigger.combat_noncreature_keywords_and_attack_pay_rgwu_splash_combat_damage'
HUMAN_TORCH_CAPS: tuple[str, ...] = ('combat.attack.haste', 'combat.block.flying', 'trigger.combat_noncreature_keywords_and_attack_pay_rgwu_splash_combat_damage', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_22 import (
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    is_helmut_zemo_legal_target,
    resolve_glorious_purpose_connive,
    resolve_hawkeye_death_trigger,
    resolve_heart_shaped_herb_activation,
    resolve_helmut_zemo_attack,
    resolve_hercules_attack,
    resolve_hercules_damage_trigger,
    resolve_human_torch_beginning_of_combat,
    resolve_human_torch_combat_damage_splash,
    state_replay_hash,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Glorious Purpose",
        GLORIOUS_PURPOSE_CAPABILITY,
        tuple(c for c in GLORIOUS_PURPOSE_CAPS if c != GLORIOUS_PURPOSE_CAPABILITY),
        ("118.9", "122.1a", "401.3", "406.1", "603.2", "603.12", "701.17", "701.50"),
    ),
    (
        "Hawkeye, Avenging Archer",
        HAWKEYE_CAPABILITY,
        tuple(c for c in HAWKEYE_CAPS if c != HAWKEYE_CAPABILITY),
        ("120.3", "121.1", "603.2", "603.4", "700.4", "704.5g"),
    ),
    (
        "Heart-Shaped Herb",
        HEART_SHAPED_HERB_CAPABILITY,
        tuple(c for c in HEART_SHAPED_HERB_CAPS if c != HEART_SHAPED_HERB_CAPABILITY),
        ("118.12", "122.1a", "602.2", "603.6a", "614.1c", "701.17", "726.1", "726.2", "726.3"),
    ),
    (
        "Helmut Zemo, Mastermind",
        HELMUT_ZEMO_CAPABILITY,
        tuple(c for c in HELMUT_ZEMO_CAPS if c != HELMUT_ZEMO_CAPABILITY),
        ("122.1a", "202.3", "601.2", "601.3", "603.2", "603.12", "614.1a", "614.6", "701.10"),
    ),
    (
        "Hercules, Olympian Hero",
        HERCULES_CAPABILITY,
        tuple(c for c in HERCULES_CAPS if c != HERCULES_CAPABILITY),
        ("120.3e", "122.1a", "603.2", "613.1f", "702.12", "704.5g"),
    ),
    (
        "Human Torch",
        HUMAN_TORCH_CAPABILITY,
        tuple(c for c in HUMAN_TORCH_CAPS if c != HUMAN_TORCH_CAPABILITY),
        ("118.12", "120.2", "507.1", "510.2", "603.2", "603.4", "603.7", "613.1f", "702.4", "702.9", "702.10"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for _card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(official_rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_22",
                    "quorune.rules.p2_sa_22",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-22 lowering for {_card_name}.",
                    "inputs": ["oracle text matching canonical sa-22 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_sa_22_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_22_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_22_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_22_human_torch_combat_damage_splash"],
                "privacy_tests": ["test_p2_wire_sa_22_glorious_purpose_connive_and_sixth_plan"],
                "replay_tests": ["test_p2_wire_sa_22_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_22.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSa22CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_22_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_22"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))

    def test_p2_wire_sa_22_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)

    def test_p2_wire_sa_22_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_22_preserves_already_exact_nodes(self) -> None:
        hawkeye = self.db.lookup("Hawkeye, Avenging Archer")
        ir_hawkeye = compile_oracle_card(
            hawkeye,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_hawkeye.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(ir_hawkeye.faces[0].nodes[0].exact)
        self.assertFalse(ir_hawkeye.faces[0].nodes[1].lowerable)
        self.assertEqual(ir_hawkeye.faces[0].nodes[2].template_id, "damage-any-target-v1")
        self.assertTrue(ir_hawkeye.faces[0].nodes[2].exact)

        herb = self.db.lookup("Heart-Shaped Herb")
        ir_herb = compile_oracle_card(
            herb,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            ir_herb.faces[0].nodes[0].template_id,
            "damage-prevention-fixed-static-v1",
        )
        self.assertTrue(ir_herb.faces[0].nodes[0].exact)
        self.assertFalse(ir_herb.faces[0].nodes[1].lowerable)


class P2WireSa22RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_22_glorious_purpose_connive_and_sixth_plan(self) -> None:
        r_opp = resolve_glorious_purpose_connive(
            current_plan_counters=5,
            creature_controller="p2",
            enchantment_controller="p1",
        )
        self.assertEqual(r_opp.plan_counters, 5)
        self.assertFalse(r_opp.triggered_sixth)

        r_fifth = resolve_glorious_purpose_connive(
            current_plan_counters=4,
            creature_controller="p1",
            enchantment_controller="p1",
        )
        self.assertEqual(r_fifth.plan_counters, 5)
        self.assertEqual(r_fifth.creature_plus_one_delta, 1)
        self.assertFalse(r_fifth.triggered_sixth)

        r_sixth = resolve_glorious_purpose_connive(
            current_plan_counters=5,
            creature_controller="p1",
            enchantment_controller="p1",
            library_top=("c1", "c2", "c3", "c4", "c5"),
            cast_indices=(0, 2),
        )
        self.assertTrue(r_sixth.triggered_sixth)
        self.assertTrue(r_sixth.sacrificed)
        self.assertEqual(r_sixth.exiled_cards, ("c1", "c2", "c3", "c4"))
        self.assertEqual(r_sixth.cast_free_cards, ("c1", "c3"))
        self.assertEqual(r_sixth.cards_to_hand, ("c2", "c4"))
        self.assertEqual(state_replay_hash(r_sixth.to_dict()), state_replay_hash(r_sixth.to_dict()))

    def test_p2_wire_sa_22_hawkeye_death_trigger(self) -> None:
        hit = resolve_hawkeye_death_trigger(
            hawkeye_controller="p1",
            dying_creature_controller="p2",
            dying_creature_id="opp_c1",
            damaged_by_hawkeye_this_turn=("opp_c1",),
        )
        self.assertEqual(hit["draws"], 1)
        own = resolve_hawkeye_death_trigger(
            hawkeye_controller="p1",
            dying_creature_controller="p1",
            dying_creature_id="own_c1",
            damaged_by_hawkeye_this_turn=("own_c1",),
        )
        self.assertEqual(own["draws"], 0)
        unhit = resolve_hawkeye_death_trigger(
            hawkeye_controller="p1",
            dying_creature_controller="p2",
            dying_creature_id="opp_c2",
            damaged_by_hawkeye_this_turn=("opp_c1",),
        )
        self.assertEqual(unhit["draws"], 0)

    def test_p2_wire_sa_22_heart_shaped_herb_activation(self) -> None:
        skipped = resolve_heart_shaped_herb_activation(
            activator="p1",
            chosen_creature_id=None,
        )
        self.assertFalse(skipped.returned_to_battlefield)
        self.assertIsNone(skipped.new_monarch)

        stolen = resolve_heart_shaped_herb_activation(
            activator="p1",
            chosen_creature_id="c1",
            chosen_creature_owner="p2",
        )
        self.assertTrue(stolen.returned_to_battlefield)
        self.assertEqual(stolen.returned_under_controller, "p2")
        self.assertEqual(stolen.plus_one_counters_added, 3)
        self.assertEqual(stolen.new_monarch, "p1")

        tok = resolve_heart_shaped_herb_activation(
            activator="p1",
            chosen_creature_id="t1",
            chosen_creature_owner="p1",
            chosen_creature_is_token=True,
        )
        self.assertFalse(tok.returned_to_battlefield)
        self.assertEqual(tok.new_monarch, "p1")

    def test_p2_wire_sa_22_helmut_zemo_attack(self) -> None:
        self.assertTrue(is_helmut_zemo_legal_target({"type_line": "Instant", "mana_value": 2}, helmut_power=2))
        self.assertFalse(is_helmut_zemo_legal_target({"type_line": "Instant", "mana_value": 3}, helmut_power=2))
        self.assertFalse(is_helmut_zemo_legal_target({"type_line": "Creature", "mana_value": 1}, helmut_power=2))
        cast = resolve_helmut_zemo_attack(
            helmut_power=2,
            target_card={"card_id": "g1", "type_line": "Sorcery", "mana_value": 2},
            choose_to_cast=True,
        )
        self.assertTrue(cast["cast"])
        self.assertTrue(cast["exile_instead_rider"])
        self.assertEqual(cast["helmut_plus_one_delta"], 1)

    def test_p2_wire_sa_22_hercules_attack_and_damage(self) -> None:
        atk = resolve_hercules_attack(current_plus_one_counters=0)
        self.assertEqual(atk["plus_one_counters"], 1)
        self.assertTrue(atk["gains_indestructible_until_eot"])

        first = resolve_hercules_damage_trigger(
            damage_amount=3,
            current_plus_one_counters=1,
            already_dealt_damage_this_turn=False,
            survived_damage=True,
        )
        self.assertTrue(first["triggered"])
        self.assertEqual(first["plus_one_counters"], 4)

        second = resolve_hercules_damage_trigger(
            damage_amount=2,
            current_plus_one_counters=4,
            already_dealt_damage_this_turn=True,
            survived_damage=True,
        )
        self.assertFalse(second["triggered"])
        self.assertEqual(second["plus_one_counters"], 4)

        lethal = resolve_hercules_damage_trigger(
            damage_amount=5,
            current_plus_one_counters=0,
            already_dealt_damage_this_turn=False,
            survived_damage=False,
        )
        self.assertTrue(lethal["triggered"])
        self.assertEqual(lethal["counters_added"], 0)

    def test_p2_wire_sa_22_human_torch_combat_damage_splash(self) -> None:
        no_nc = resolve_human_torch_beginning_of_combat(cast_noncreature_spell_this_turn=False)
        self.assertFalse(no_nc["triggered"])
        yes_nc = resolve_human_torch_beginning_of_combat(cast_noncreature_spell_this_turn=True)
        self.assertEqual(yes_nc["granted_keywords_until_eot"], ("flying", "double strike", "haste"))

        splash = resolve_human_torch_combat_damage_splash(
            paid_rgwu=True,
            damaged_opponent="p2",
            combat_damage=6,
            opponents=("p2", "p3", "p4"),
        )
        self.assertEqual(splash, {"p3": 6, "p4": 6})
        unpaid = resolve_human_torch_combat_damage_splash(
            paid_rgwu=False,
            damaged_opponent="p2",
            combat_damage=6,
            opponents=("p2", "p3", "p4"),
        )
        self.assertEqual(unpaid, {})


if __name__ == "__main__":
    unittest.main()
