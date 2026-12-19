from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
HATEFUL_EIDOLON_CAPABILITY = 'trigger.dies.enchanted_creature_draw_per_controlled_aura'
HATEFUL_EIDOLON_CAPS: tuple[str, ...] = (
    'attachment.aura.simple_object',
    'trigger.dies.enchanted_creature_draw_per_controlled_aura',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
HERALD_OF_AMITY_CAPABILITY = 'trigger.etb.exile_top_eight_may_cast_aura_free_rest_bottom_random'
HERALD_OF_AMITY_CAPS: tuple[str, ...] = (
    'attachment.aura.simple_object',
    'trigger.etb.exile_top_eight_may_cast_aura_free_rest_bottom_random',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'zone.impulse_access.declared_count',
)
INSPIRED_SKYPAINTER_CAPABILITY = 'trigger.etb_and_token_combat_damage.become_prepared'
INSPIRED_SKYPAINTER_CAPS: tuple[str, ...] = (
    'card.preparation.fixed_entry_spell',
    'card.preparation.source_result',
    'trigger.etb_and_token_combat_damage.become_prepared',
    'trigger.event.normalized_damage',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY = 'trigger.first_life_loss_each_turn.put_plus_one_counter_target_creature'
INTERMEDIATE_CHIROGRAPHY_L2_CAPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'trigger.event.normalized_life_loss',
    'trigger.first_life_loss_each_turn.put_plus_one_counter_target_creature',
    'trigger.placement.apnap',
)
INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY = 'trigger.end_step.if_modified_creature_died_create_inkling'
INTERMEDIATE_CHIROGRAPHY_L3_CAPS: tuple[str, ...] = (
    'combat.block.flying',
    'permanent.class.fixed_lifecycle',
    'token.creation.fixed_definition',
    'trigger.end_step.if_modified_creature_died_create_inkling',
    'trigger.placement.apnap',
)
KILLIAN_ATTACK_CAPABILITY = 'trigger.attack.enchanted_by_controlled_aura_draw_card'
KILLIAN_ATTACK_CAPS: tuple[str, ...] = (
    'attachment.aura.simple_object',
    'trigger.attack.enchanted_by_controlled_aura_draw_card',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
KILLIAN_ETB_CAPABILITY = 'trigger.enchantment_enters.tap_up_to_one_and_goad'
KILLIAN_ETB_CAPS: tuple[str, ...] = (
    'combat.goad.fixed_instruction',
    'trigger.enchantment_enters.tap_up_to_one_and_goad',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
LEITMOTIF_CAST_CAPABILITY = 'trigger.spell_cast.instant_or_sorcery_mv5_create_self_copy_token'
LEITMOTIF_CAST_CAPS: tuple[str, ...] = (
    'token.creation.fixed_copy',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
    'trigger.spell_cast.instant_or_sorcery_mv5_create_self_copy_token',
)
LEITMOTIF_UNBLOCKABLE_CAPABILITY = 'activated.creatures_named_self_cant_be_blocked_this_turn'
LEITMOTIF_UNBLOCKABLE_CAPS: tuple[str, ...] = (
    'activated.creatures_named_self_cant_be_blocked_this_turn',
    'continuous.resolution.source_optional_unblockable',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_34 import (
    ALREADY_EXACT_FACES,
    FAMILY_CARDS,
    is_modified_creature,
    resolve_hateful_eidolon_dies_trigger,
    resolve_herald_of_amity_etb_trigger,
    resolve_inspired_skypainter_prepare_trigger,
    resolve_intermediate_chirography_level2_trigger,
    resolve_intermediate_chirography_level3_trigger,
    resolve_killian_attack_trigger,
    resolve_killian_enchantment_etb_trigger,
    resolve_leitmotif_composer_cast_trigger,
    resolve_leitmotif_composer_unblockable_activation,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_34_capabilities.json"
)

_CARD_NAMES: tuple[str, ...] = (
    "Hateful Eidolon",
    "Herald of Amity",
    "Inspired Skypainter // Maestro's Gift",
    "Intermediate Chirography",
    "Killian, Decisive Mentor",
    "Leitmotif Composer",
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Hateful Eidolon",
        HATEFUL_EIDOLON_CAPABILITY,
        tuple(c for c in HATEFUL_EIDOLON_CAPS if c != HATEFUL_EIDOLON_CAPABILITY),
    ),
    (
        "Herald of Amity",
        HERALD_OF_AMITY_CAPABILITY,
        tuple(c for c in HERALD_OF_AMITY_CAPS if c != HERALD_OF_AMITY_CAPABILITY),
    ),
    (
        "Inspired Skypainter // Maestro's Gift",
        INSPIRED_SKYPAINTER_CAPABILITY,
        tuple(c for c in INSPIRED_SKYPAINTER_CAPS if c != INSPIRED_SKYPAINTER_CAPABILITY),
    ),
    (
        "Intermediate Chirography",
        INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY,
        tuple(
            c
            for c in INTERMEDIATE_CHIROGRAPHY_L2_CAPS
            if c != INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY
        ),
    ),
    (
        "Intermediate Chirography",
        INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY,
        tuple(
            c
            for c in INTERMEDIATE_CHIROGRAPHY_L3_CAPS
            if c != INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY
        ),
    ),
    (
        "Killian, Decisive Mentor",
        KILLIAN_ETB_CAPABILITY,
        tuple(c for c in KILLIAN_ETB_CAPS if c != KILLIAN_ETB_CAPABILITY),
    ),
    (
        "Killian, Decisive Mentor",
        KILLIAN_ATTACK_CAPABILITY,
        tuple(c for c in KILLIAN_ATTACK_CAPS if c != KILLIAN_ATTACK_CAPABILITY),
    ),
    (
        "Leitmotif Composer",
        LEITMOTIF_CAST_CAPABILITY,
        tuple(c for c in LEITMOTIF_CAST_CAPS if c != LEITMOTIF_CAST_CAPABILITY),
    ),
    (
        "Leitmotif Composer",
        LEITMOTIF_UNBLOCKABLE_CAPABILITY,
        tuple(c for c in LEITMOTIF_UNBLOCKABLE_CAPS if c != LEITMOTIF_UNBLOCKABLE_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2c"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_34",
                    "quorune.rules.p2_sa_34",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-34 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-34 clause"],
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
                "positive_tests": ["test_p2_wire_sa_34_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_34_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_34_preserves_exact_nodes_and_faces"],
                "multiplayer_tests": ["test_p2_wire_sa_34_ruling_killian_etb_and_attack"],
                "privacy_tests": ["test_p2_wire_sa_34_ruling_herald_of_amity_etb"],
                "replay_tests": ["test_p2_wire_sa_34_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_34.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA34CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_34_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_34"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_face in ALREADY_EXACT_FACES:
            self.assertNotIn(exact_face, claimed)

    def test_p2_wire_sa_34_all_cards_exact_with_caps(self) -> None:
        for card_name in _CARD_NAMES:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(card, capability_registry=self.reg_with_caps)
            self.assertEqual(ir.status, "exact", f"{card_name} should compile exact with caps")
            for face in ir.faces:
                self.assertTrue(face.exact, f"{card_name} face {face.face_name} not exact")
                self.assertEqual(face.residuals, ())
            programs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertTrue(prog.key)
                self.assertTrue(prog.oracle_id)

    def test_p2_wire_sa_34_preserves_exact_nodes_and_faces(self) -> None:
        eidolon = compile_oracle_card(
            self.db.lookup("Hateful Eidolon"), capability_registry=self.reg_with_caps
        )
        self.assertEqual(eidolon.faces[0].nodes[0].template_id, "printed-keyword-list-v1")

        herald = compile_oracle_card(
            self.db.lookup("Herald of Amity"), capability_registry=self.reg_with_caps
        )
        self.assertEqual(herald.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(
            herald.faces[0].nodes[2].template_id,
            "fixed-typed-effect-source-attacks-trigger-v1",
        )

        skypainter = compile_oracle_card(
            self.db.lookup("Inspired Skypainter // Maestro's Gift"),
            capability_registry=self.reg_with_caps,
        )
        self.assertEqual(skypainter.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(
            skypainter.faces[1].nodes[0].template_id, "create-copiable-token-recipe-v1"
        )

        chirography = compile_oracle_card(
            self.db.lookup("Intermediate Chirography"), capability_registry=self.reg_with_caps
        )
        node_tpls = {n.node_id: n.template_id for n in chirography.faces[0].nodes}
        self.assertEqual(node_tpls["front:class-reminder"], "class-lifecycle-reminder-v1")
        self.assertEqual(node_tpls["front:n2"], "create-fixed-creature-token-v2")
        self.assertEqual(node_tpls["front:class-level:2"], "class-level-activation-v1")
        self.assertEqual(node_tpls["front:class-level:3"], "class-level-activation-v1")

        composer = compile_oracle_card(
            self.db.lookup("Leitmotif Composer"), capability_registry=self.reg_with_caps
        )
        self.assertEqual(
            composer.faces[0].nodes[0].template_id,
            "fixed-typed-effect-source-combat-damage-player-trigger-v1",
        )

    def test_p2_wire_sa_34_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = compile_oracle_card(card, capability_registry=reg_missing)
            self.assertNotEqual(ir_missing.status, "exact")
            blockers_missing = {
                b for face in ir_missing.faces for res in face.residuals for b in res.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = compile_oracle_card(card, capability_registry=None)
            self.assertNotEqual(ir_none.status, "exact")
            blockers_none = {
                b for face in ir_none.faces for res in face.residuals for b in res.blockers
            }
            self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_34_fragment_matches_wired_caps(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["status"], "ready-to-wire")
        frag_ids = {cap["id"] for cap in fragment["capabilities"]}
        self.assertEqual(frag_ids, {cap_id for _c, cap_id, _d in _WIRED_CAP_SPECS})
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])


class P2WireSA34RulesTests(unittest.TestCase):
    def test_p2_wire_sa_34_ruling_hateful_eidolon_lki(self) -> None:
        res = resolve_hateful_eidolon_dies_trigger(
            controller="p1",
            dying_creature_id="eidolon",
            attached_auras_lki=[
                {"controller": "p1", "is_aura": True},
                {"controller": "p1", "is_aura": True},
                {"controller": "p2", "is_aura": True},
            ],
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.draw_count, 2)

        unench = resolve_hateful_eidolon_dies_trigger(
            controller="p1",
            dying_creature_id="bear",
            attached_auras_lki=[],
        )
        self.assertFalse(unench.triggered)
        self.assertEqual(unench.draw_count, 0)

    def test_p2_wire_sa_34_ruling_herald_of_amity_etb(self) -> None:
        top = [{"id": f"c{i}", "is_aura": i == 2, "has_x_in_cost": i == 2} for i in range(10)]
        res = resolve_herald_of_amity_etb_trigger(top_cards=top, chosen_aura_id="c2", chosen_x=0)
        self.assertEqual(len(res.exiled_ids), 8)
        self.assertEqual(res.cast_aura_id, "c2")
        self.assertEqual(res.chosen_x, 0)
        self.assertEqual(len(res.bottom_library_ids), 7)
        self.assertTrue(res.ignores_timing_restrictions)
        self.assertFalse(res.allows_alternative_cost)

        with self.assertRaises(ValueError):
            resolve_herald_of_amity_etb_trigger(top_cards=top, chosen_aura_id="c2", chosen_x=3)
        with self.assertRaises(ValueError):
            resolve_herald_of_amity_etb_trigger(
                top_cards=top, chosen_aura_id="c2", chosen_alternative_cost=True
            )
        with self.assertRaises(ValueError):
            resolve_herald_of_amity_etb_trigger(
                top_cards=top, chosen_aura_id="c2", mandatory_additional_costs_paid=False
            )

    def test_p2_wire_sa_34_ruling_inspired_skypainter_prepare(self) -> None:
        etb = resolve_inspired_skypainter_prepare_trigger(
            event="etb", has_prepare_spell=True, controller="p1"
        )
        self.assertTrue(etb.triggered)
        self.assertTrue(etb.is_prepared)
        self.assertFalse(etb.prepare_spell_copiable)

        no_spell = resolve_inspired_skypainter_prepare_trigger(
            event="etb", has_prepare_spell=False, controller="p1"
        )
        self.assertFalse(no_spell.is_prepared)

        dmg = resolve_inspired_skypainter_prepare_trigger(
            event="combat_damage_player",
            has_prepare_spell=True,
            controller="p1",
            token_damage_events=[
                {"controller": "p1", "is_creature_token": True, "damage": 2}
            ],
        )
        self.assertTrue(dmg.is_prepared)

    def test_p2_wire_sa_34_ruling_intermediate_chirography(self) -> None:
        self.assertTrue(
            is_modified_creature(
                controller="p1", attachments=[{"kind": "equipment", "controller": "p2"}]
            )
        )
        self.assertFalse(
            is_modified_creature(
                controller="p1", attachments=[{"kind": "aura", "controller": "p2"}]
            )
        )
        self.assertTrue(
            is_modified_creature(controller="p1", counters={"-1/-1": 1})
        )

        l2_first = resolve_intermediate_chirography_level2_trigger(
            has_level_2=True,
            life_lost_this_turn_before_event=False,
            amount_lost=5,
            target_creature_id="c1",
        )
        self.assertTrue(l2_first.triggered)
        self.assertEqual(l2_first.counters_added, 1)

        l2_second = resolve_intermediate_chirography_level2_trigger(
            has_level_2=True,
            life_lost_this_turn_before_event=True,
            amount_lost=1,
            target_creature_id="c1",
        )
        self.assertFalse(l2_second.triggered)

        l3_ok = resolve_intermediate_chirography_level3_trigger(
            has_level_3=True, modified_creature_died_under_your_control_this_turn=True
        )
        self.assertTrue(l3_ok.create_inkling_token)
        self.assertEqual((l3_ok.token_power, l3_ok.token_toughness), (2, 1))
        l3_no = resolve_intermediate_chirography_level3_trigger(
            has_level_3=True, modified_creature_died_under_your_control_this_turn=False
        )
        self.assertFalse(l3_no.triggered)

    def test_p2_wire_sa_34_ruling_killian_etb_and_attack(self) -> None:
        etb = resolve_killian_enchantment_etb_trigger(
            controller="p1",
            entering_permanent_controller="p1",
            is_enchantment=True,
            target_creature_id="opp_c1",
        )
        self.assertTrue(etb.triggered)
        self.assertEqual(etb.tapped_creature_id, "opp_c1")
        self.assertEqual(etb.goaded_creature_id, "opp_c1")
        self.assertFalse(etb.goad_is_ability)

        atk = resolve_killian_attack_trigger(
            controller="p1",
            attacking_creatures=[
                {"attached_auras": [{"is_aura": True, "controller": "p1"}]},
                {"attached_auras": [{"is_aura": True, "controller": "p1"}]},
            ],
        )
        self.assertTrue(atk.triggered)
        self.assertEqual(atk.draw_count, 1)

    def test_p2_wire_sa_34_ruling_leitmotif_composer(self) -> None:
        hit_x = resolve_leitmotif_composer_cast_trigger(
            spell_types=("Sorcery",),
            base_mana_value=2,
            x_value=3,
            x_count=1,
            spell_countered=True,
        )
        self.assertTrue(hit_x.triggered)
        self.assertTrue(hit_x.creates_copy_token)
        self.assertTrue(hit_x.resolves_if_spell_countered)

        miss = resolve_leitmotif_composer_cast_trigger(
            spell_types=("Instant",), base_mana_value=4
        )
        self.assertFalse(miss.triggered)

        unblockable = resolve_leitmotif_composer_unblockable_activation(
            creatures=[
                {"id": "c1", "name": "Leitmotif Composer"},
                {"id": "c2", "name": "Other Bard"},
                {"id": "c3", "name": "Leitmotif Composer"},
            ]
        )
        self.assertEqual(unblockable, ("c1", "c3"))
