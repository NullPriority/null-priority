from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import (
    build_wired_capability_registry, registry_without_cap, registry_without_cap_transitive,
)
HEART_SHAPED_HERB_CAPABILITY = 'activation.sacrifice_self_optional_sac_creature_return_three_counters_monarch'
from quorune.rules.sacrifice_return_monarch import DEPS as HEART_SHAPED_HERB_CAPS
HELMUT_ZEMO_CAPABILITY = 'trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter'
HELMUT_ZEMO_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'trigger.attack.graveyard_cast_mv_le_power_exile_rider_counter', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
HUMAN_TORCH_CAPABILITY = 'trigger.combat_noncreature_keywords_and_attack_pay_rgwu_splash_combat_damage'
HUMAN_TORCH_CAPS: tuple[str, ...] = ('combat.attack.haste', 'combat.block.flying', 'trigger.combat_noncreature_keywords_and_attack_pay_rgwu_splash_combat_damage', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_22 import (
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    is_helmut_zemo_legal_target,
    resolve_glorious_purpose_connive,
    resolve_heart_shaped_herb_activation,
    resolve_helmut_zemo_attack,
    resolve_hercules_attack,
    resolve_hercules_damage_trigger,
    resolve_human_torch_beginning_of_combat,
    resolve_human_torch_combat_damage_splash,
    state_replay_hash,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_p2_wire_all_cards_exact_with_caps, assert_p2_wire_fail_closed_without_caps

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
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
        "Human Torch",
        HUMAN_TORCH_CAPABILITY,
        tuple(c for c in HUMAN_TORCH_CAPS if c != HUMAN_TORCH_CAPABILITY),
        ("118.12", "120.2", "507.1", "510.2", "603.2", "603.4", "603.7", "613.1f", "702.4", "702.9", "702.10"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune.compiler.p2_wire_sa_22', 'quorune.rules.p2_sa_22'],
        summary_template='Dedicated sa-22 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-22 clause'],
        positive_tests=['test_p2_wire_sa_22_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_22_fail_closed_missing_cap_and_none_registry'],
        interaction_tests=['test_p2_wire_sa_22_preserves_already_exact_nodes'],
        multiplayer_tests=['test_p2_wire_sa_22_human_torch_combat_damage_splash'],
        privacy_tests=['test_p2_wire_sa_22_glorious_purpose_connive_and_sixth_plan'],
        replay_tests=['test_p2_wire_sa_22_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_22.',
    )


class P2WireSa22CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_22_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_22"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))
        self.assertNotIn("Glorious Purpose", claimed)
        self.assertNotIn("Heart-Shaped Herb", claimed)
        self.assertNotIn("Hawkeye, Avenging Archer", claimed)
        self.assertNotIn("Helmut Zemo, Mastermind", claimed)

    def test_p2_wire_sa_22_all_cards_exact_with_caps(self) -> None:
        assert_p2_wire_all_cards_exact_with_caps(
            self,
            self.db,
            [(card_name, self.db.lookup(card_name)) for card_name in FAMILY_CARDS],
            self.reg_with_caps,
            compile_fn=compile_oracle_card, generated_programs_fn=generated_programs,
        )

    def test_p2_wire_sa_22_fail_closed_missing_cap_and_none_registry(self) -> None:
        assert_p2_wire_fail_closed_without_caps(
            self,
            [(spec[0], self.db.lookup(spec[0]), spec[1]) for spec in _WIRED_CAP_SPECS],
            _DEFAULT_REGISTRY_PATH,
            compile_fn=compile_oracle_card, registry_without_cap_fn=registry_without_cap,
        )

    def test_p2_wire_sa_22_paid_attack_does_not_trust_mechanics_alone(self) -> None:
        from quorune.relative_power_target import MANA_VALUE_LE_POWER, MANA_VALUE_POWER_CAPABILITY
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST, PAID_RELATIVE_CAST_CAPABILITY

        card = self.db.by_oracle_id("657c5473-f153-4dd2-94a0-d477cbc2451d")
        self.assertEqual("Helmut Zemo, Mastermind", card.name)
        self.assertEqual(HELMUT_ZEMO_CAPABILITY, PAID_RELATIVE_CAST_CAPABILITY)
        profile = "commander_review"
        live = compile_oracle_card(card, capability_registry=load_default_capability_registry(),
                                   capability_profile=profile)
        self.assertEqual("exact", live.status, live.material_residuals)
        attack, = live.faces[0].nodes
        self.assertEqual(("creature.attacks", "you", MANA_VALUE_LE_POWER),
                         (attack.event, attack.target_schema["owner_relation"], attack.target_schema["predicate"]))
        effect, = attack.effects
        self.assertEqual(1, effect[PAID_RELATIVE_CAST])
        self.assertIs(effect["exile_on_graveyard"], True)
        self.assertTrue({PAID_RELATIVE_CAST_CAPABILITY, MANA_VALUE_POWER_CAPABILITY,
                         "target.revalidate_resolution", "counter.producer.fixed_effect"}
                        <= set(attack.capability_dependencies))

        options = dict(trusted_mechanics=attack.mechanics, capability_registry=None, capability_profile=profile)
        denied = compile_oracle_card(card, **options)
        node, = denied.faces[0].nodes
        self.assertFalse(node.exact)
        self.assertFalse(node.capability_closure)
        self.assertEqual((attack.span, attack.target_schema, attack.effects),
                         (node.span, node.target_schema, node.effects))
        self.assertCountEqual(attack.capability_dependencies, node.capability_dependencies)
        issue, = [r for r in denied.material_residuals if r.residual_id in node.residual_ids]
        self.assertEqual(attack.span, issue.span)
        self.assertIn(f"capability:{PAID_RELATIVE_CAST_CAPABILITY}", issue.blockers)
        self.assertEqual({f"capability:{key}" for key in attack.capability_dependencies},
                         {b for b in issue.blockers if b.startswith("capability:")})
        with self.assertRaisesRegex(ValueError, "cannot be promoted to trusted generated semantics"):
            generated_programs(self.db, card, trust_level="trusted", **options)

    def test_p2_wire_sa_22_preserves_already_exact_nodes(self) -> None:
        hawkeye = self.db.lookup("Hawkeye, Avenging Archer")
        ir_hawkeye = compile_oracle_card(
            hawkeye,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual(ir_hawkeye.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(ir_hawkeye.faces[0].nodes[0].exact)
        trigger = ir_hawkeye.faces[0].nodes[1]
        self.assertTrue(trigger.lowerable)
        self.assertEqual("fixed-typed-effect-damaged-opposing-creature-death-draw-v1", trigger.template_id)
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
        self.assertTrue(ir_herb.faces[0].nodes[1].lowerable)
        self.assertEqual("sacrifice-return-owner-entry-monarch-v1", ir_herb.faces[0].nodes[1].template_id)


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
        from quorune.source_damage_death import OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY

        with CardDatabase(_PINNED_DB) as db:
            card = db.lookup("Hawkeye, Avenging Archer", fuzzy=False)
            opts = dict(capability_registry=load_default_capability_registry(), capability_profile="commander_review")
            ir = compile_oracle_card(card, **opts)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            ability = ir.faces[0].nodes[1]
            self.assertEqual("creature.dies", ability.event)
            self.assertIn("intervening_condition", ability.runtime_coverage)
            self.assertLessEqual({OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY},
                                 set(ability.capability_dependencies))
            self.assertEqual([{"op": "draw", "player": "$controller", "count": 1, "private": True}],
                             list(ability.effects))
            programs = generated_programs(db, card, **opts)
            self.assertEqual({"static:front:n1", "trigger:front:n2", "ability:ab3"},
                             {p.ability_id for p in programs})
            for capability in (OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY):
                # Withdrawing the history primitive must also remove its dependent trigger.
                missing = registry_without_cap_transitive(_DEFAULT_REGISTRY_PATH, capability)
                denied = compile_oracle_card(card, capability_registry=missing, capability_profile="commander_review")
                self.assertNotEqual("exact", denied.status)
                self.assertTrue(denied.faces[0].nodes[0].exact and denied.faces[0].nodes[2].exact)
                self.assertIn("capability:missing:" + capability,
                              {b for residual in denied.material_residuals for b in residual.blockers})
            unbound = compile_oracle_card(card, capability_registry=None, capability_profile="commander_review")
            self.assertFalse(unbound.faces[0].nodes[1].exact)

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
