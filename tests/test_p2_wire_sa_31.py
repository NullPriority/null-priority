from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
ARMORED_SKYHUNTER_CAPABILITY = 'trigger.attack.look_top_six_aura_or_equipment_bf_attach'
ARMORED_SKYHUNTER_CAPS: tuple[str, ...] = (
    'attachment.action.controlled_aura_or_equipment',
    'attachment.action.entering_equipment_to_target',
    'attachment.aura.simple_object',
    'trigger.attack.look_top_six_aura_or_equipment_bf_attach',
    'trigger.placement.apnap',
)
FRONTLINE_HEROISM_CAPABILITY = 'trigger.cast_spell_single_controlled_creature.create_soldier_haste_copy_spell'
FRONTLINE_HEROISM_CAPS: tuple[str, ...] = (
    'combat.attack.haste',
    'stack.copy.cast_event_spell',
    'stack.copy.permanent_spell.fixed_exception',
    'trigger.cast_spell_single_controlled_creature.create_soldier_haste_copy_spell',
    'trigger.placement.apnap',
)
GOBLIN_NEGOTIATION_CAPABILITY = 'spell.x_damage_target_creature.excess_damage_goblin_tokens'
GOBLIN_NEGOTIATION_CAPS: tuple[str, ...] = (
    'damage.combat.excess',
    'damage.result.creature_mark',
    'damage.result.deathtouch',
    'spell.x_damage_target_creature.excess_damage_goblin_tokens',
)
REDCAP_GUTTER_DWELLER_CAPABILITY = 'trigger.upkeep.may_sacrifice_other_creature_counter_and_impulse_play'
REDCAP_GUTTER_DWELLER_CAPS: tuple[str, ...] = (
    'counter.producer.chosen_kind',
    'trigger.placement.apnap',
    'trigger.upkeep.may_sacrifice_other_creature_counter_and_impulse_play',
    'zone.impulse_access.declared_count',
)
RUNDVELT_HORDEMASTER_CAPABILITY = 'trigger.goblin_dies.exile_top_goblin_creature_cast_next_turn'
RUNDVELT_HORDEMASTER_CAPS: tuple[str, ...] = (
    'trigger.event.normalized_public_action',
    'trigger.goblin_dies.exile_top_goblin_creature_cast_next_turn',
    'trigger.placement.apnap',
    'zone.impulse_access.declared_count',
)
SAZACAPS_BREW_DISCARD_CAPABILITY = 'spell.additional_cost.discard_card'
SAZACAPS_BREW_DISCARD_CAPS: tuple[str, ...] = (
    'casting.additional_cost.fixed_discard_sacrifice',
    'spell.additional_cost.discard_card',
)
SAZACAPS_BREW_EFFECT_CAPABILITY = 'spell.draw_two_and_gift_pump_two_zero'
SAZACAPS_BREW_EFFECT_CAPS: tuple[str, ...] = (
    'spell.draw_two_and_gift_pump_two_zero',
    'trigger.event.given_gift',
)
SAZACAPS_BREW_GIFT_CAPABILITY = 'spell.additional_cost.gift_tapped_fish'
SAZACAPS_BREW_GIFT_CAPS: tuple[str, ...] = (
    'spell.additional_cost.gift_tapped_fish',
    'trigger.event.given_gift',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_31 import (
    FAMILY_CARDS,
    frontline_heroism_triggers_for_spell,
    resolve_armored_skyhunter_attack,
    resolve_frontline_heroism_trigger,
    resolve_goblin_negotiation,
    resolve_redcap_gutter_dweller_upkeep,
    resolve_rundvelt_hordemaster_deaths,
    resolve_sazacaps_brew,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_31_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Frontline Heroism",
        FRONTLINE_HEROISM_CAPABILITY,
        tuple(c for c in FRONTLINE_HEROISM_CAPS if c != FRONTLINE_HEROISM_CAPABILITY),
    ),
    (
        "Goblin Negotiation",
        GOBLIN_NEGOTIATION_CAPABILITY,
        tuple(c for c in GOBLIN_NEGOTIATION_CAPS if c != GOBLIN_NEGOTIATION_CAPABILITY),
    ),
    (
        "Redcap Gutter-Dweller",
        REDCAP_GUTTER_DWELLER_CAPABILITY,
        tuple(c for c in REDCAP_GUTTER_DWELLER_CAPS if c != REDCAP_GUTTER_DWELLER_CAPABILITY),
    ),
    (
        "Rundvelt Hordemaster",
        RUNDVELT_HORDEMASTER_CAPABILITY,
        tuple(c for c in RUNDVELT_HORDEMASTER_CAPS if c != RUNDVELT_HORDEMASTER_CAPABILITY),
    ),
    (
        "Sazacap's Brew",
        SAZACAPS_BREW_GIFT_CAPABILITY,
        tuple(c for c in SAZACAPS_BREW_GIFT_CAPS if c != SAZACAPS_BREW_GIFT_CAPABILITY),
    ),
    (
        "Sazacap's Brew",
        SAZACAPS_BREW_DISCARD_CAPABILITY,
        tuple(c for c in SAZACAPS_BREW_DISCARD_CAPS if c != SAZACAPS_BREW_DISCARD_CAPABILITY),
    ),
    (
        "Sazacap's Brew",
        SAZACAPS_BREW_EFFECT_CAPABILITY,
        tuple(c for c in SAZACAPS_BREW_EFFECT_CAPS if c != SAZACAPS_BREW_EFFECT_CAPABILITY),
    ),
    (
        "Armored Skyhunter",
        ARMORED_SKYHUNTER_CAPABILITY,
        tuple(c for c in ARMORED_SKYHUNTER_CAPS if c != ARMORED_SKYHUNTER_CAPABILITY),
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
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_31",
                    "quorune.rules.p2_sa_31",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-31 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-31 clause"],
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
                "positive_tests": ["test_p2_wire_sa_31_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_31_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_31_preserves_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_31_ruling_sazacaps_brew_gift"],
                "privacy_tests": ["test_p2_wire_sa_31_ruling_armored_skyhunter_look_six"],
                "replay_tests": ["test_p2_wire_sa_31_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_31.",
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


class P2WireSA31CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_31_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_31"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_31_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_31_preserves_exact_nodes(self) -> None:
        fh_ir = compile_oracle_card(
            self.db.lookup("Frontline Heroism"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        fh_nodes = {n.node_id: n for n in fh_ir.faces[0].nodes}
        self.assertEqual(fh_nodes["front:n1"].template_id, "create-fixed-creature-token-v2")
        self.assertTrue(fh_nodes["front:n1"].lowerable)
        self.assertEqual(
            fh_nodes["front:n2"].template_id,
            "p2-sa-31-frontline-heroism-copy-to-token-v1",
        )
        self.assertFalse(fh_nodes["front:n2"].lowerable)

        rc_ir = compile_oracle_card(
            self.db.lookup("Redcap Gutter-Dweller"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        rc_nodes = {n.node_id: n for n in rc_ir.faces[0].nodes}
        self.assertEqual(rc_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(rc_nodes["front:n1"].lowerable)
        self.assertEqual(rc_nodes["front:n2"].template_id, "create-fixed-creature-token-v2")
        self.assertTrue(rc_nodes["front:n2"].lowerable)
        self.assertEqual(
            rc_nodes["front:n3"].template_id,
            "p2-sa-31-redcap-upkeep-sac-impulse-v1",
        )
        self.assertFalse(rc_nodes["front:n3"].lowerable)

        rh_ir = compile_oracle_card(
            self.db.lookup("Rundvelt Hordemaster"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        rh_nodes = {n.node_id: n for n in rh_ir.faces[0].nodes}
        self.assertEqual(rh_nodes["front:n1"].template_id, "continuous-fixed-query-anthem-v2")
        self.assertTrue(rh_nodes["front:n1"].lowerable)
        self.assertEqual(
            rh_nodes["front:n2"].template_id,
            "p2-sa-31-rundvelt-goblin-dies-impulse-v1",
        )
        self.assertFalse(rh_nodes["front:n2"].lowerable)

        as_ir = compile_oracle_card(
            self.db.lookup("Armored Skyhunter"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        as_nodes = {n.node_id: n for n in as_ir.faces[0].nodes}
        self.assertEqual(as_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(as_nodes["front:n1"].lowerable)
        self.assertEqual(
            as_nodes["front:n2"].template_id,
            "p2-sa-31-armored-skyhunter-attack-look-six-v1",
        )
        self.assertFalse(as_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_31_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_31_fragment_manifest_well_formed(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-31")
        self.assertEqual(fragment["status"], "ready-to-wire")
        cap_ids = {cap["id"] for cap in fragment["capabilities"]}
        expected_ids = {spec[1] for spec in _WIRED_CAP_SPECS}
        self.assertEqual(cap_ids, expected_ids)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA31RulesTests(unittest.TestCase):
    def test_p2_wire_sa_31_ruling_frontline_heroism_copy(self) -> None:
        self.assertTrue(
            frontline_heroism_triggers_for_spell(
                targets=("c1", "c1"),
                controlled_creature_ids=("c1", "c2"),
                is_cast=True,
            )
        )
        self.assertFalse(
            frontline_heroism_triggers_for_spell(
                targets=("c1", "c2"),
                controlled_creature_ids=("c1", "c2"),
                is_cast=True,
            )
        )
        self.assertFalse(
            frontline_heroism_triggers_for_spell(
                targets=("c1",),
                controlled_creature_ids=("c1",),
                is_cast=False,
            )
        )
        res = resolve_frontline_heroism_trigger(
            controller="p1",
            spell={
                "name": "Mutant Buff",
                "targets": ("c1", "c1"),
                "modes": ("pump",),
                "x_value": 3,
                "paid_additional_costs": ("kicker",),
            },
            controlled_creature_ids=("c1",),
            token_id="tok1",
            spell_is_permanent=True,
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.copy_targets, ("tok1", "tok1"))
        self.assertFalse(res.copy_is_cast)
        self.assertFalse(res.copy_counts_as_token_created)
        self.assertTrue(res.resolves_before_original)
        self.assertEqual(res.copied_spell["x_value"], 3)
        self.assertFalse(res.copied_spell["can_pay_additional_costs"])
        self.assertTrue(res.copied_spell["enters_as_token"])

    def test_p2_wire_sa_31_ruling_goblin_negotiation_excess_damage(self) -> None:
        normal = resolve_goblin_negotiation(damage_x=5, target_toughness=3)
        self.assertEqual(normal.excess_damage, 2)
        self.assertEqual(normal.goblin_tokens_created, 2)

        marked = resolve_goblin_negotiation(
            damage_x=4, target_toughness=5, already_marked_damage=3
        )
        self.assertEqual(marked.lethal_damage_needed, 2)
        self.assertEqual(marked.excess_damage, 2)

        deathtouch = resolve_goblin_negotiation(
            damage_x=3, target_toughness=8, source_has_deathtouch=True
        )
        self.assertEqual(deathtouch.lethal_damage_needed, 1)
        self.assertEqual(deathtouch.excess_damage, 2)

    def test_p2_wire_sa_31_ruling_redcap_gutter_dweller_upkeep(self) -> None:
        lib = ({"object_id": "top1"}, {"object_id": "top2"})
        left_bf = resolve_redcap_gutter_dweller_upkeep(
            source_id="redcap",
            source_on_battlefield=False,
            sacrifice_creature_id="rat1",
            library_top_to_bottom=lib,
        )
        self.assertFalse(left_bf.counter_placed)
        self.assertEqual(left_bf.exiled_card_id, "top1")
        self.assertTrue(left_bf.play_permission_this_turn)
        self.assertTrue(left_bf.follows_normal_costs_and_timing)

        with self.assertRaises(ValueError):
            resolve_redcap_gutter_dweller_upkeep(
                source_id="redcap",
                source_on_battlefield=True,
                sacrifice_creature_id="redcap",
                library_top_to_bottom=lib,
            )

    def test_p2_wire_sa_31_ruling_rundvelt_hordemaster_simultaneous_deaths(self) -> None:
        died = (
            {"object_id": "rh", "controller": "p1", "type_line": "Creature — Goblin Warrior"},
            {"object_id": "g2", "controller": "p1", "type_line": "Creature — Goblin"},
            {"object_id": "h3", "controller": "p1", "type_line": "Creature — Human"},
        )
        lib = (
            {"object_id": "c1", "type_line": "Creature — Goblin Scout"},
            {"object_id": "c2", "type_line": "Instant"},
        )
        results = resolve_rundvelt_hordemaster_deaths(
            controller="p1",
            died_permanents=died,
            source_id="rh",
            library_top_to_bottom=lib,
            active_player="p1",
        )
        self.assertEqual(len(results), 2)
        self.assertTrue(results[0].cast_permission_granted)
        self.assertEqual(results[0].remaining_controller_end_steps, 2)
        self.assertFalse(results[1].cast_permission_granted)
        self.assertEqual(results[1].remaining_controller_end_steps, 0)

    def test_p2_wire_sa_31_ruling_sazacaps_brew_gift(self) -> None:
        res = resolve_sazacaps_brew(
            caster="p1",
            gift_opponent="p2",
            legal_opponents=("p2", "p3"),
            target_player="p1",
            target_creature_id="c1",
            target_creature_controller="p1",
        )
        self.assertTrue(res.gift_token_before_other_effects)
        self.assertEqual(res.gift_recipient, "p2")
        self.assertTrue(res.gift_token_characteristics["tapped"])
        self.assertEqual(res.cards_drawn, 2)
        self.assertEqual((res.power_delta, res.toughness_delta), (2, 0))

        countered = resolve_sazacaps_brew(
            caster="p1",
            gift_opponent="p2",
            legal_opponents=("p2", "p3"),
            target_player="p1",
            spell_resolved=False,
        )
        self.assertFalse(countered.resolved)
        self.assertIsNone(countered.gift_recipient)
        self.assertEqual(countered.cards_drawn, 0)

        with self.assertRaises(ValueError):
            resolve_sazacaps_brew(
                caster="p1",
                gift_opponent="p2",
                legal_opponents=("p2",),
                target_player="p1",
                gift_count=2,
            )

    def test_p2_wire_sa_31_ruling_armored_skyhunter_look_six(self) -> None:
        lib = (
            {"object_id": "a1", "type_line": "Enchantment — Aura"},
            {"object_id": "e1", "type_line": "Artifact — Equipment"},
            {"object_id": "s1", "type_line": "Sorcery"},
            {"object_id": "l1", "type_line": "Land"},
            {"object_id": "c1", "type_line": "Creature — Bird"},
            {"object_id": "i1", "type_line": "Instant"},
            {"object_id": "r7", "type_line": "Land"},
        )
        aura_ok = resolve_armored_skyhunter_attack(
            library_top_to_bottom=lib,
            chosen_card_id="a1",
            has_legal_aura_target=True,
        )
        self.assertEqual(aura_ok.put_onto_battlefield_id, "a1")
        self.assertFalse(aura_ok.aura_targets)
        self.assertTrue(aura_ok.bottom_order_random)
        self.assertEqual(len(aura_ok.bottom_card_ids), 5)

        with self.assertRaises(ValueError):
            resolve_armored_skyhunter_attack(
                library_top_to_bottom=lib,
                chosen_card_id="a1",
                has_legal_aura_target=False,
            )

        eq_ok = resolve_armored_skyhunter_attack(
            library_top_to_bottom=lib,
            chosen_card_id="e1",
            attach_equipment_to="cat1",
            controlled_creature_ids=("cat1",),
        )
        self.assertEqual(eq_ok.attached_to_creature_id, "cat1")
