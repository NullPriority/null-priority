from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
FANTASTICAR_ANIMATE_CAPABILITY = 'trigger.cast_noncreature.optional_vehicle_become_artifact_creature_eot'
FANTASTICAR_CAPS: tuple[str, ...] = ('continuous.resolution.target_vehicle_animation', 'trigger.cast_noncreature.optional_vehicle_become_artifact_creature_eot', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SILVER_SURFER_CAPS: tuple[str, ...] = ('trigger.combat_damage_player.force_target_attack_player_until_next_turn', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY = 'trigger.combat_damage_player.force_target_attack_player_until_next_turn'
STILT_MAN_CAPS: tuple[str, ...] = ('trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.villain_combat_damage_player.steal_noncreature_nonland_no_sac_until_next_turn')
STILT_MAN_VILLAIN_STEAL_CAPABILITY = 'trigger.villain_combat_damage_player.steal_noncreature_nonland_no_sac_until_next_turn'
STORM_ATTACK_CAPS: tuple[str, ...] = ('combat.block.flying', 'trigger.attack.another_attacker_flying_and_power_pump', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
STORM_ATTACK_FLYING_PUMP_CAPABILITY = 'trigger.attack.another_attacker_flying_and_power_pump'
STORM_DEFEND_CAPS: tuple[str, ...] = ('combat.block.flying', 'trigger.event.normalized_public_action', 'trigger.flying_attacks_you.source_deals_power_damage_to_attacker', 'trigger.placement.apnap')
STORM_DEFEND_FLYING_DAMAGE_CAPABILITY = 'trigger.flying_attacks_you.source_deals_power_damage_to_attacker'
SUPERIOR_FOES_CAPS: tuple[str, ...] = ('trigger.cast_mv_four_or_more.optional_exile_top_play_until_next_exile', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.impulse_access.declared_count')
SUPERIOR_FOES_IMPULSE_CAPABILITY = 'trigger.cast_mv_four_or_more.optional_exile_top_play_until_next_exile'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_28 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    resolve_fantasticar_noncreature_cast_trigger,
    resolve_silver_surfer_combat_damage_trigger,
    resolve_stilt_man_combat_damage_trigger,
    resolve_storm_attack_trigger,
    resolve_storm_flying_attacks_you_trigger,
    resolve_superior_foes_cast_trigger,
    superior_foes_can_play_exiled_card,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_28_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Silver Surfer, Galactus's Herald",
        SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY,
        tuple(c for c in SILVER_SURFER_CAPS if c != SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY),
    ),
    (
        "Stilt-Man, Towering Terror",
        STILT_MAN_VILLAIN_STEAL_CAPABILITY,
        tuple(c for c in STILT_MAN_CAPS if c != STILT_MAN_VILLAIN_STEAL_CAPABILITY),
    ),
    (
        "Storm, Queen of Wakanda",
        STORM_ATTACK_FLYING_PUMP_CAPABILITY,
        tuple(c for c in STORM_ATTACK_CAPS if c != STORM_ATTACK_FLYING_PUMP_CAPABILITY),
    ),
    (
        "Storm, Queen of Wakanda",
        STORM_DEFEND_FLYING_DAMAGE_CAPABILITY,
        tuple(c for c in STORM_DEFEND_CAPS if c != STORM_DEFEND_FLYING_DAMAGE_CAPABILITY),
    ),
    (
        "Superior Foes of Spider-Man",
        SUPERIOR_FOES_IMPULSE_CAPABILITY,
        tuple(c for c in SUPERIOR_FOES_CAPS if c != SUPERIOR_FOES_IMPULSE_CAPABILITY),
    ),
    (
        "The Fantasticar",
        FANTASTICAR_ANIMATE_CAPABILITY,
        tuple(c for c in FANTASTICAR_CAPS if c != FANTASTICAR_ANIMATE_CAPABILITY),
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
                    "quorune.compiler.p2_wire_sa_28",
                    "quorune.rules.p2_sa_28",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-28 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-28 clause"],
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
                "positive_tests": ["test_p2_wire_sa_28_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_28_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_28_preserves_exact_nodes_and_cards"],
                "multiplayer_tests": ["test_p2_wire_sa_28_ruling_silver_surfer_and_stilt_man"],
                "privacy_tests": ["test_p2_wire_sa_28_ruling_superior_foes_impulse_and_timing"],
                "replay_tests": ["test_p2_wire_sa_28_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_28.",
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


class P2WireSA28CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_28_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_28"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_28_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_28_preserves_exact_nodes_and_cards(self) -> None:
        default_reg = load_default_capability_registry()
        shuri_ir = compile_oracle_card(
            self.db.lookup("Shuri, the Black Panther"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(shuri_ir.status, "exact")
        self.assertEqual(shuri_ir.material_residuals, ())

        ss_ir = compile_oracle_card(
            self.db.lookup("Silver Surfer, Galactus's Herald"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        ss_nodes = {n.node_id: n for n in ss_ir.faces[0].nodes}
        self.assertEqual(ss_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(ss_nodes["front:n1"].lowerable)
        self.assertEqual(ss_nodes["front:n2"].template_id, "fixed-optional-effect-ad2ecc532f0fd6b5-v1")
        self.assertTrue(ss_nodes["front:n2"].lowerable)
        self.assertEqual(ss_nodes["front:n3"].template_id, "p2-sa-28-silver-surfer-force-attack-v1")
        self.assertFalse(ss_nodes["front:n3"].lowerable)

        stilt_ir = compile_oracle_card(
            self.db.lookup("Stilt-Man, Towering Terror"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        stilt_nodes = {n.node_id: n for n in stilt_ir.faces[0].nodes}
        self.assertEqual(stilt_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(stilt_nodes["front:n1"].lowerable)
        self.assertEqual(stilt_nodes["front:n2"].template_id, "p2-sa-28-stilt-man-villain-steal-v1")
        self.assertFalse(stilt_nodes["front:n2"].lowerable)

        storm_ir = compile_oracle_card(
            self.db.lookup("Storm, Queen of Wakanda"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        storm_nodes = {n.node_id: n for n in storm_ir.faces[0].nodes}
        self.assertEqual(storm_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(storm_nodes["front:n1"].lowerable)
        self.assertEqual(storm_nodes["front:n2"].template_id, "p2-sa-28-storm-attack-flying-pump-v1")
        self.assertFalse(storm_nodes["front:n2"].lowerable)
        self.assertEqual(storm_nodes["front:n3"].template_id, "p2-sa-28-storm-defend-flying-damage-v1")
        self.assertFalse(storm_nodes["front:n3"].lowerable)

        foes_ir = compile_oracle_card(
            self.db.lookup("Superior Foes of Spider-Man"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        foes_nodes = {n.node_id: n for n in foes_ir.faces[0].nodes}
        self.assertEqual(foes_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(foes_nodes["front:n1"].lowerable)
        self.assertEqual(foes_nodes["front:n2"].template_id, "p2-sa-28-superior-foes-impulse-v1")
        self.assertFalse(foes_nodes["front:n2"].lowerable)

        car_ir = compile_oracle_card(
            self.db.lookup("The Fantasticar"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        car_nodes = {n.node_id: n for n in car_ir.faces[0].nodes}
        self.assertEqual(car_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(car_nodes["front:n1"].lowerable)
        self.assertEqual(car_nodes["front:n2"].template_id, "p2-sa-28-fantasticar-animate-v1")
        self.assertFalse(car_nodes["front:n2"].lowerable)
        self.assertEqual(car_nodes["front:n3"].template_id, "fixed-typed-effect-spell-cast-trigger-v1")
        self.assertTrue(car_nodes["front:n3"].lowerable)

    def test_p2_wire_sa_28_fail_closed_without_caps_or_none(self) -> None:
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

    def test_p2_wire_sa_28_fragment_manifest_well_formed(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-28")
        self.assertEqual(fragment["status"], "ready-to-wire")
        cap_ids = {cap["id"] for cap in fragment["capabilities"]}
        expected_ids = {spec[1] for spec in _WIRED_CAP_SPECS}
        self.assertEqual(cap_ids, expected_ids)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA28RulesTests(unittest.TestCase):
    def test_p2_wire_sa_28_ruling_silver_surfer_and_stilt_man(self) -> None:
        ss = resolve_silver_surfer_combat_damage_trigger(
            controller="p1",
            active_player="p1",
            damaged_player="p2",
            target_creature_id="c1",
            legal_creature_ids=("c1", "c2"),
        )
        self.assertTrue(ss.triggered)
        self.assertEqual(ss.must_attack_player, "p2")
        self.assertEqual(ss.remaining_controller_end_steps, 2)

        ss_opp_turn = resolve_silver_surfer_combat_damage_trigger(
            controller="p1",
            active_player="p2",
            damaged_player="p3",
            target_creature_id="c1",
            legal_creature_ids=("c1",),
        )
        self.assertEqual(ss_opp_turn.remaining_controller_end_steps, 1)

        with self.assertRaises(ValueError):
            resolve_silver_surfer_combat_damage_trigger(
                controller="p1",
                active_player="p1",
                damaged_player="p2",
                target_creature_id="missing",
                legal_creature_ids=("c1",),
            )

        steal = resolve_stilt_man_combat_damage_trigger(
            controller="p1",
            active_player="p1",
            damaged_player="p2",
            damage_dealers=(
                {"controller": "p1", "type_line": "Creature — Human Rogue Villain", "combat_damage_to_player": 4},
            ),
            target_permanent={"object_id": "a1", "controller": "p2", "type_line": "Artifact"},
        )
        self.assertTrue(steal.triggered)
        self.assertEqual(steal.new_controller, "p1")
        self.assertTrue(steal.cannot_be_sacrificed)
        self.assertEqual(steal.remaining_controller_end_steps, 2)

        no_villain = resolve_stilt_man_combat_damage_trigger(
            controller="p1",
            active_player="p1",
            damaged_player="p2",
            damage_dealers=(
                {"controller": "p1", "type_line": "Creature — Human Hero", "combat_damage_to_player": 2},
            ),
            target_permanent={"object_id": "a1", "controller": "p2", "type_line": "Artifact"},
        )
        self.assertFalse(no_villain.triggered)

        with self.assertRaises(ValueError):
            resolve_stilt_man_combat_damage_trigger(
                controller="p1",
                active_player="p1",
                damaged_player="p2",
                damage_dealers=(
                    {"controller": "p1", "type_line": "Creature — Villain", "combat_damage_to_player": 1},
                ),
                target_permanent={"object_id": "l1", "controller": "p2", "type_line": "Basic Land — Island"},
            )

    def test_p2_wire_sa_28_ruling_storm_triggers(self) -> None:
        buff = resolve_storm_attack_trigger(
            storm_id="storm",
            storm_power=4,
            target_creature_id="ally",
            attacking_creature_ids=("storm", "ally"),
        )
        self.assertTrue(buff.triggered)
        self.assertEqual((buff.power_delta, buff.toughness_delta), (4, 0))
        self.assertEqual(buff.granted_keywords, ("flying",))

        with self.assertRaises(ValueError):
            resolve_storm_attack_trigger(
                storm_id="storm",
                storm_power=4,
                target_creature_id="storm",
                attacking_creature_ids=("storm", "ally"),
            )

        dmg = resolve_storm_flying_attacks_you_trigger(
            controller="p1",
            defending_player="p1",
            storm_power=4,
            attacking_creature={"object_id": "bird", "keywords": ("Flying",)},
        )
        self.assertTrue(dmg.triggered)
        self.assertEqual(dmg.target_creature_id, "bird")
        self.assertEqual(dmg.damage_amount, 4)

        non_flying = resolve_storm_flying_attacks_you_trigger(
            controller="p1",
            defending_player="p1",
            storm_power=4,
            attacking_creature={"object_id": "bear", "keywords": ()},
        )
        self.assertFalse(non_flying.triggered)

    def test_p2_wire_sa_28_ruling_superior_foes_impulse_and_timing(self) -> None:
        first = resolve_superior_foes_cast_trigger(
            spell_mana_value=4,
            choose_exile=True,
            library_top_to_bottom=("c1", "c2"),
        )
        self.assertTrue(first.triggered)
        self.assertEqual(first.exiled_card_id, "c1")
        self.assertEqual(first.playable_card_ids, ("c1",))

        second = resolve_superior_foes_cast_trigger(
            spell_mana_value=5,
            choose_exile=True,
            library_top_to_bottom=first.remaining_library_ids,
            previously_exiled_card_id=first.exiled_card_id,
        )
        self.assertEqual(second.exiled_card_id, "c2")
        self.assertEqual(second.replaced_card_id, "c1")
        self.assertEqual(second.playable_card_ids, ("c2",))

        too_small = resolve_superior_foes_cast_trigger(
            spell_mana_value=3,
            choose_exile=True,
            library_top_to_bottom=("c3",),
            previously_exiled_card_id="c2",
        )
        self.assertFalse(too_small.triggered)
        self.assertEqual(too_small.playable_card_ids, ("c2",))

        # Scryfall ruling (2025-09-19): normal timing rules apply.
        self.assertTrue(
            superior_foes_can_play_exiled_card(
                {"type_line": "Instant"},
                is_current_linked_exile=True,
                controller_has_priority=True,
                is_controller_turn=False,
                stack_is_empty=False,
                is_main_phase=False,
            )
        )
        self.assertFalse(
            superior_foes_can_play_exiled_card(
                {"type_line": "Sorcery"},
                is_current_linked_exile=True,
                controller_has_priority=True,
                is_controller_turn=False,
                stack_is_empty=True,
                is_main_phase=True,
            )
        )
        self.assertTrue(
            superior_foes_can_play_exiled_card(
                {"type_line": "Basic Land — Mountain"},
                is_current_linked_exile=True,
                controller_has_priority=True,
                is_controller_turn=True,
                stack_is_empty=True,
                is_main_phase=True,
                land_plays_remaining=1,
            )
        )
        self.assertFalse(
            superior_foes_can_play_exiled_card(
                {"type_line": "Basic Land — Mountain"},
                is_current_linked_exile=True,
                controller_has_priority=True,
                is_controller_turn=True,
                stack_is_empty=True,
                is_main_phase=True,
                land_plays_remaining=0,
            )
        )

    def test_p2_wire_sa_28_ruling_fantasticar_animate(self) -> None:
        anim = resolve_fantasticar_noncreature_cast_trigger(
            spell={"type_line": "Instant"},
            choose_animate=True,
            current_types=("artifact",),
        )
        self.assertTrue(anim.triggered)
        self.assertTrue(anim.animated)
        self.assertEqual(anim.resulting_types, ("artifact", "creature"))
        self.assertEqual(anim.duration, "until_end_of_turn")

        declined = resolve_fantasticar_noncreature_cast_trigger(
            spell={"type_line": "Artifact"},
            choose_animate=False,
            current_types=("artifact",),
        )
        self.assertTrue(declined.triggered)
        self.assertFalse(declined.animated)

        creature = resolve_fantasticar_noncreature_cast_trigger(
            spell={"type_line": "Creature — Human"},
            choose_animate=True,
            current_types=("artifact",),
        )
        self.assertFalse(creature.triggered)
        self.assertFalse(creature.animated)
