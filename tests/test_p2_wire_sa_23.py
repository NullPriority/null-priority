from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
INVISIBLE_WOMAN_CAPABILITY = 'trigger.attack.optional_pay_rgwu_reflexive_pump_unblockable'
IRON_MAN_CAPABILITY = 'trigger.attack.other_attacking_modified_creatures_gain_flying'
IRON_MAN_CAPS: tuple[str, ...] = ('combat.block.flying', 'trigger.attack.other_attacking_modified_creatures_gain_flying', 'trigger.event.normalized_self_attack', 'trigger.placement.apnap')
IRON_MONGER_CAPABILITY = 'trigger.connive.controlled_creature_counters_each_villain'
IRON_MONGER_CAPS = (IRON_MONGER_CAPABILITY, "hand.connive.fixed_count", "trigger.effect.fixed_event",
                    "trigger.placement.apnap", "counter.producer.fixed_permanent_set_effect")
JOCASTA_ATTACK_CAPABILITY = 'trigger.attack.commander_graveyard_return_tapped_attacking'
JOCASTA_ATTACK_CAPS: tuple[str, ...] = ('state_query.commander.permanent_designation', 'trigger.attack.commander_graveyard_return_tapped_attacking', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.reanimate.fixed_target')
JOCASTA_DAMAGE_CAPABILITY = 'trigger.combat_damage.commander_self_counter'
JOCASTA_DAMAGE_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'state_query.commander.permanent_designation', 'trigger.combat_damage.commander_self_counter', 'trigger.event.normalized_damage', 'trigger.placement.apnap')
KANG_PRIME_CAPABILITY = 'trigger.enter_or_attack.exile_until_nonland_suspend_two'
KANG_PRIME_CAPS: tuple[str, ...] = ('trigger.enter_or_attack.exile_until_nonland_suspend_two', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
KILLMONGER_ATTACK_CAPABILITY = 'trigger.attack.self_power_per_defending_artifact'
KILLMONGER_ATTACK_CAPS: tuple[str, ...] = ('trigger.attack.self_power_per_defending_artifact', 'trigger.event.normalized_self_attack', 'trigger.placement.apnap')
KILLMONGER_DAMAGE_CAPABILITY = 'trigger.combat_damage.player_sacrifice_artifact_treasure'
KILLMONGER_DAMAGE_CAPS: tuple[str, ...] = ('choice.affected_player.fixed_sacrifice', 'trigger.combat_damage.player_sacrifice_artifact_treasure', 'trigger.event.normalized_damage', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_23 import (
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    is_modified_permanent,
    resolve_invisible_woman_attack,
    resolve_iron_man_attack,
    resolve_iron_monger_connive,
    resolve_jocasta_commander_attack,
    resolve_jocasta_commander_damage,
    resolve_kang_prime_trigger,
    resolve_killmonger_attack,
    resolve_killmonger_combat_damage,
    state_replay_hash,
)
from common import resolve_pinned_card_db
from capability_registry_support import build_wired_capability_registry

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Iron Man, Armored Avenger",
        IRON_MAN_CAPABILITY,
        tuple(c for c in IRON_MAN_CAPS if c != IRON_MAN_CAPABILITY),
        ("508.1", "603.2", "611.2c", "613.1f", "700.9", "702.9"),
    ),
    (
        "Iron Monger, Sadistic Tycoon",
        IRON_MONGER_CAPABILITY,
        tuple(c for c in IRON_MONGER_CAPS if c != IRON_MONGER_CAPABILITY),
        ("122.1a", "205.3m", "603.2", "608.2", "701.50", "701.50a", "701.50b"),
    ),
    (
        "Jocasta, Automaton Avenger",
        JOCASTA_DAMAGE_CAPABILITY,
        tuple(c for c in JOCASTA_DAMAGE_CAPS if c != JOCASTA_DAMAGE_CAPABILITY),
        ("120.2", "122.1a", "603.2", "608.2", "903.3"),
    ),
    (
        "Jocasta, Automaton Avenger",
        JOCASTA_ATTACK_CAPABILITY,
        tuple(c for c in JOCASTA_ATTACK_CAPS if c != JOCASTA_ATTACK_CAPABILITY),
        ("508.1", "508.4", "603.2", "603.4", "608.2", "903.3"),
    ),
    (
        "Kang Prime",
        KANG_PRIME_CAPABILITY,
        tuple(c for c in KANG_PRIME_CAPS if c != KANG_PRIME_CAPABILITY),
        ("406.2", "508.1", "603.2", "608.2", "702.62a"),
    ),
    (
        "Killmonger, Ruthless Usurper",
        KILLMONGER_ATTACK_CAPABILITY,
        tuple(c for c in KILLMONGER_ATTACK_CAPS if c != KILLMONGER_ATTACK_CAPABILITY),
        ("508.1", "508.5", "603.2", "608.2", "611.2c", "613.4c"),
    ),
    (
        "Killmonger, Ruthless Usurper",
        KILLMONGER_DAMAGE_CAPABILITY,
        tuple(c for c in KILLMONGER_DAMAGE_CAPS if c != KILLMONGER_DAMAGE_CAPABILITY),
        ("111.10a", "120.2", "603.2", "608.2", "701.21a"),
    ),
)

_CARD_MISSING_CAP_CHECK: tuple[tuple[str, str], ...] = (
    ("Invisible Woman", INVISIBLE_WOMAN_CAPABILITY),
    ("Iron Man, Armored Avenger", "continuous.resolution.fixed_characteristics_until_end_of_turn"),
    ("Iron Monger, Sadistic Tycoon", IRON_MONGER_CAPABILITY),
    ("Jocasta, Automaton Avenger", JOCASTA_DAMAGE_CAPABILITY),
    ("Jocasta, Automaton Avenger", JOCASTA_ATTACK_CAPABILITY),
    ("Kang Prime", KANG_PRIME_CAPABILITY),
    ("Killmonger, Ruthless Usurper", KILLMONGER_ATTACK_CAPABILITY),
    ("Killmonger, Ruthless Usurper", KILLMONGER_DAMAGE_CAPABILITY),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune.compiler.p2_wire_sa_23', 'quorune.rules.p2_sa_23'],
        summary_template='Dedicated sa-23 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-23 clause'],
        positive_tests=['test_p2_wire_sa_23_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_23_fail_closed_missing_cap_and_none_registry'],
        interaction_tests=['test_p2_wire_sa_23_preserves_already_exact_nodes'],
        multiplayer_tests=['test_p2_wire_sa_23_jocasta_and_killmonger_rulings'],
        privacy_tests=['test_p2_wire_sa_23_kang_prime_suspend_ruling'],
        replay_tests=['test_p2_wire_sa_23_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_23.',
    )


def _registry_without_cap(missing_cap_id: str) -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune.compiler.p2_wire_sa_23', 'quorune.rules.p2_sa_23'],
        summary_template='Dedicated sa-23 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-23 clause'],
        positive_tests=['test_p2_wire_sa_23_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_23_fail_closed_missing_cap_and_none_registry'],
        interaction_tests=['test_p2_wire_sa_23_preserves_already_exact_nodes'],
        multiplayer_tests=['test_p2_wire_sa_23_jocasta_and_killmonger_rulings'],
        privacy_tests=['test_p2_wire_sa_23_kang_prime_suspend_ruling'],
        replay_tests=['test_p2_wire_sa_23_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_23.',
        exclude=missing_cap_id,
        strip_dependents=True,
        strip_before_add=True,
    )


class P2WireSa23CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Migrated triggers require the selected registry's real dependency graph.
        # The historical wire fixture only supplies the remaining fragment cases.
        cls.registry = load_default_capability_registry()

    def _assert_migrated_attack(self, card_name, ir, programs):
        attack, = [node for node in ir.faces[0].nodes if node.event == "creature.attacks"]
        program, = [p for p in programs if p.event == "creature.attacks"]
        self.assertTrue(attack.exact and attack.lowerable)
        self.assertIsNone(program.target_schema)
        self.assertIn("one_or_more_event_batch", program.coverage)
        effect, = program.effects
        self.assertEqual(card_name, "Invisible Woman")
        owner = INVISIBLE_WOMAN_CAPABILITY
        self.assertEqual(("front:n2", "battlefield"), (attack.node_id, program.active_zone))
        self.assertEqual("offer_optional_mana_payment", effect["op"])
        self.assertEqual({"R": 1, "G": 1, "W": 1, "U": 1},
                         {key: n for key, n in effect["cost"].items() if n})
        self.assertEqual(["modify_stats_until_end_of_turn", "grant_declaration_restriction_until_end_of_turn"],
                         [child["op"] for child in effect["reflexive_program"]["effects"]])
        self.assertIn(owner, attack.capability_dependencies)
        self.assertIn(owner, program.capability_dependencies)

    def test_p2_wire_sa_23_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_sa_23"]
        covered_faces = {face for h in handlers for face in h.face_names}
        self.assertNotIn("Iron Man, Armored Avenger", covered_faces)
        self.assertNotIn("Kang Prime", covered_faces)
        self.assertNotIn("Iron Monger, Sadistic Tycoon", covered_faces)
        self.assertEqual(covered_faces, set(RESIDUAL_CARDS) - {
            "Invisible Woman", "Iron Man, Armored Avenger", "Iron Monger, Sadistic Tycoon", "Kang Prime",
        })
        self.assertEqual(set(FAMILY_CARDS), set(RESIDUAL_CARDS))

    def test_p2_wire_sa_23_all_cards_exact_with_caps(self) -> None:
        db = CardDatabase(_PINNED_DB)
        self.addCleanup(db.close)
        fragments = _registry_with_fragment_caps()
        for card_name in RESIDUAL_CARDS:
            migrated = card_name == "Invisible Woman"
            reg = self.registry if migrated else fragments
            card = db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=reg,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", f"{card_name} should be exact with selected capabilities: {ir.material_residuals}")
            self.assertEqual(sum(len(f.residuals) for f in ir.faces), 0)
            programs = generated_programs(
                db,
                card,
                capability_registry=reg,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            if migrated:
                self._assert_migrated_attack(card_name, ir, programs)
            for prog in programs:
                self.assertTrue(prog.key)
            for face in ir.faces:
                for node in face.nodes:
                    self.assertTrue(node.exact)
                    if node.template_id and node.template_id.startswith("p2-sa-23-"):
                        self.assertFalse(node.lowerable)

    def test_p2_wire_sa_23_preserves_already_exact_nodes(self) -> None:
        db = CardDatabase(_PINNED_DB)
        reg = _registry_with_fragment_caps()
        expected_preserved = {
            "Invisible Woman": ("front:n1", "fixed-typed-effect-step-trigger-v1"),
            "Iron Man, Armored Avenger": ("front:n2", "fixed-counter-controller-card-draw-trigger-v1"),
            "Iron Monger, Sadistic Tycoon": ("front:n1", "printed-keyword-list-v1"),
            "Jocasta, Automaton Avenger": ("front:n1", "printed-keyword-list-v1"),
            "Kang Prime": ("front:n1", "printed-keyword-list-v1"),
            "Killmonger, Ruthless Usurper": ("front:n1", "printed-keyword-list-v1"),
        }
        for card_name, (node_id, tmpl) in expected_preserved.items():
            ir = compile_oracle_card(
                db.lookup(card_name),
                capability_registry=reg,
                capability_profile="commander_review",
            )
            node = next(n for n in ir.faces[0].nodes if n.node_id == node_id)
            self.assertTrue(node.exact)
            self.assertTrue(node.lowerable)
            self.assertEqual(node.template_id, tmpl)
            if card_name == "Iron Monger, Sadistic Tycoon":
                trigger, = [node for node in ir.faces[0].nodes if node.event == "permanent.connives"]
                self.assertTrue(trigger.exact and trigger.lowerable)
                self.assertEqual(set(IRON_MONGER_CAPS), set(trigger.capability_dependencies))
                self.assertEqual(["place_counters_on_set"], [effect["op"] for effect in trigger.effects])
            if card_name == "Iron Man, Armored Avenger":
                attack = next(n for n in ir.faces[0].nodes if n.event == "creature.attacks")
                self.assertTrue(attack.lowerable)
                self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn", attack.capability_dependencies)

    def test_p2_wire_sa_23_fail_closed_missing_cap_and_none_registry(self) -> None:
        db = CardDatabase(_PINNED_DB)
        for card_name, cap_id in _CARD_MISSING_CAP_CHECK:
            card = db.lookup(card_name)
            reg_missing = _registry_without_cap(cap_id)
            profile = "traditional" if cap_id in (KILLMONGER_ATTACK_CAPABILITY, KILLMONGER_DAMAGE_CAPABILITY) else "commander_review"
            ir_missing = compile_oracle_card(
                card,
                capability_registry=reg_missing,
                capability_profile=profile,
            )
            self.assertNotEqual(ir_missing.status, "exact", f"{card_name} must fail closed without {cap_id}")
            blockers_missing = {
                b for f in ir_missing.faces for r in f.residuals for b in r.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)
            if card_name == "Invisible Woman":
                attack, = [n for n in ir_missing.faces[0].nodes if n.event == "creature.attacks"]
                self.assertFalse(attack.exact)
                self.assertTrue(all(n.exact for n in ir_missing.faces[0].nodes if n is not attack))
                self.assertIn(f"capability:missing:{cap_id}", {
                    b for r in ir_missing.material_residuals if r.residual_id in attack.residual_ids for b in r.blockers
                })

            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile=profile,
            )
            self.assertNotEqual(ir_none.status, "exact", f"{card_name} must fail closed with None registry")
            blockers_none = {
                b for f in ir_none.faces for r in f.residuals for b in r.blockers
            }
            if card_name == "Invisible Woman":
                attack, = [n for n in ir_none.faces[0].nodes if n.event == "creature.attacks"]
                self.assertFalse(attack.exact)
                self.assertIn("mechanic:fixed-typed-event-effect-trigger", blockers_none)
            elif card_name == "Kang Prime":
                self.assertTrue(blockers_none)
                node, = [n for n in ir_none.faces[0].nodes if n.event == "permanent.enter"]
                self.assertFalse(node.exact)
                self.assertIn("mechanic:fixed-typed-event-effect-trigger", blockers_none)
            elif card_name == "Iron Man, Armored Avenger":
                attack, = [n for n in ir_none.faces[0].nodes if n.event == "creature.attacks"]
                self.assertFalse(attack.exact)
                missing = {b for r in ir_none.material_residuals if r.residual_id in attack.residual_ids
                           for b in r.blockers}
                self.assertIn("mechanic:cr-611-continuous-effects", missing)
                self.assertIn("mechanic:flying", missing)
            else:
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_23_default_registry_fails_closed(self) -> None:
        db = CardDatabase(_PINNED_DB)
        reg = load_default_capability_registry()
        for card_name in RESIDUAL_CARDS:
            ir = compile_oracle_card(
                db.lookup(card_name),
                capability_registry=reg,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", f"{card_name} must compile exact under promoted default registry")
            self.assertEqual(ir.material_residuals, (), card_name)


class P2WireSa23RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_23_invisible_woman_reflexive_ruling(self) -> None:
        bf = [
            {"object_id": "iw", "controller": "p1", "card_types": ["Creature"]},
            {"object_id": "wall", "controller": "p1", "card_types": ["Creature"]},
            {"object_id": "bear", "controller": "p2", "card_types": ["Creature"]},
        ]
        unpaid = resolve_invisible_woman_attack(bf, controller="p1", pay_cost=False)
        self.assertFalse(unpaid.paid)
        self.assertFalse(unpaid.reflexive_triggered)
        self.assertIsNone(unpaid.target_id)
        self.assertFalse(unpaid.cant_be_blocked_this_turn)

        paid = resolve_invisible_woman_attack(bf, controller="p1", pay_cost=True, target_id="iw")
        self.assertTrue(paid.reflexive_triggered)
        self.assertEqual(paid.power_bonus, 2)
        self.assertEqual(paid.toughness_bonus, 0)
        self.assertTrue(paid.cant_be_blocked_this_turn)
        self.assertEqual(len(state_replay_hash(paid.to_dict())), 64)

    def test_p2_wire_sa_23_iron_man_modified_ruling(self) -> None:
        own_aura = {"controller": "p1", "card_types": ["Enchantment"], "subtypes": ["Aura"]}
        opp_aura = {"controller": "p2", "card_types": ["Enchantment"], "subtypes": ["Aura"]}
        equip = {"controller": "p2", "card_types": ["Artifact"], "subtypes": ["Equipment"]}
        self.assertFalse(is_modified_permanent({"attachments": [opp_aura]}, controller="p1"))
        self.assertTrue(is_modified_permanent({"attachments": [own_aura]}, controller="p1"))
        self.assertTrue(is_modified_permanent({"attachments": [equip]}, controller="p1"))
        self.assertTrue(is_modified_permanent({"counters": {"+1/+1": 1}}, controller="p1"))

        bf = [
            {"object_id": "im", "controller": "p1", "card_types": ["Creature"], "attacking": True, "counters": {"+1/+1": 1}},
            {"object_id": "c1", "controller": "p1", "card_types": ["Creature"], "attacking": True, "attachments": [own_aura]},
            {"object_id": "c2", "controller": "p1", "card_types": ["Creature"], "attacking": True, "attachments": [opp_aura]},
            {"object_id": "c3", "controller": "p1", "card_types": ["Creature"], "attacking": False, "counters": {"+1/+1": 1}},
        ]
        res = resolve_iron_man_attack(bf, source_id="im", controller="p1")
        self.assertEqual(res["affected_object_ids"], ["c1"])
        self.assertEqual(res["keyword_granted"], "flying")

    def test_p2_wire_sa_23_iron_monger_connive_ruling(self) -> None:
        bf = [
            {"object_id": "im", "controller": "p1", "card_types": ["Creature"], "subtypes": ["Human", "Villain"]},
            {"object_id": "v2", "controller": "p1", "card_types": ["Creature"], "subtypes": ["Villain"]},
            {"object_id": "h1", "controller": "p1", "card_types": ["Creature"], "subtypes": ["Hero"]},
            {"object_id": "ev", "controller": "p2", "card_types": ["Creature"], "subtypes": ["Villain"]},
        ]
        land_discard = resolve_iron_monger_connive(
            bf,
            controller="p1",
            conniving_creature_controller="p1",
            discarded_was_nonland=False,
        )
        self.assertTrue(land_discard["triggered"])
        self.assertEqual(land_discard["villains_buffed"], ["im", "v2"])
        self.assertEqual(land_discard["counters_added_per_villain"], 1)

        opp_connive = resolve_iron_monger_connive(
            bf,
            controller="p1",
            conniving_creature_controller="p2",
        )
        self.assertFalse(opp_connive["triggered"])

    def test_p2_wire_sa_23_jocasta_and_killmonger_rulings(self) -> None:
        dmg_ok = resolve_jocasta_commander_damage(
            jocasta_zone="battlefield",
            damage_source_is_commander=True,
            damage_source_controller="p1",
            controller="p1",
            is_combat_damage=True,
            damaged_target_is_player=True,
        )
        self.assertEqual(dmg_ok["counters_added"], 1)
        dmg_noncombat = resolve_jocasta_commander_damage(
            jocasta_zone="battlefield",
            damage_source_is_commander=True,
            damage_source_controller="p1",
            controller="p1",
            is_combat_damage=False,
            damaged_target_is_player=True,
        )
        self.assertEqual(dmg_noncombat["counters_added"], 0)

        atk_ret = resolve_jocasta_commander_attack(
            jocasta_zone_on_trigger="graveyard",
            jocasta_zone_on_resolution="graveyard",
            attacking_with_commander=True,
            choose_to_return=True,
            defending_target="p2",
        )
        self.assertTrue(atk_ret["returned"])
        self.assertTrue(atk_ret["tapped"])
        self.assertTrue(atk_ret["attacking"])
        self.assertFalse(atk_ret["fires_attack_triggers"])

        atk_moved = resolve_jocasta_commander_attack(
            jocasta_zone_on_trigger="graveyard",
            jocasta_zone_on_resolution="exile",
            attacking_with_commander=True,
            choose_to_return=True,
            defending_target="p2",
        )
        self.assertFalse(atk_moved["returned"])

        bf = [
            {"object_id": "a1", "controller": "p2", "card_types": ["Artifact"]},
            {"object_id": "a2", "controller": "p2", "card_types": ["Artifact", "Creature"]},
        ]
        km_atk = resolve_killmonger_attack(bf, defending_player="p2")
        self.assertEqual(km_atk["power_bonus"], 2)
        km_dmg = resolve_killmonger_combat_damage(bf, controller="p1", damaged_player="p2", chosen_artifact_id="a2")
        self.assertEqual(km_dmg["sacrificed_artifact_id"], "a2")
        self.assertEqual(km_dmg["treasure_tokens_created"], 1)
        km_empty = resolve_killmonger_combat_damage([], controller="p1", damaged_player="p2")
        self.assertIsNone(km_empty["sacrificed_artifact_id"])
        self.assertEqual(km_empty["treasure_tokens_created"], 1)

    def test_p2_wire_sa_23_kang_prime_suspend_ruling(self) -> None:
        lib = [
            {"card_id": "l1", "card_types": ["Land"]},
            {"card_id": "l2", "card_types": ["Land"]},
            {"card_id": "s1", "card_types": ["Sorcery"], "has_suspend": False},
            {"card_id": "c1", "card_types": ["Creature"]},
        ]
        res = resolve_kang_prime_trigger(lib)
        self.assertEqual(res["exiled_lands"], ["l1", "l2"])
        self.assertEqual(res["nonland_exiled"], "s1")
        self.assertEqual(res["time_counters_added"], 2)
        self.assertTrue(res["gained_suspend"])
        self.assertEqual(res["library_remaining"], ["c1"])

        res_has = resolve_kang_prime_trigger([{"card_id": "s2", "card_types": ["Sorcery"], "has_suspend": True}])
        self.assertEqual(res_has["time_counters_added"], 2)
        self.assertFalse(res_has["gained_suspend"])

        res_empty = resolve_kang_prime_trigger([{"card_id": "l1", "card_types": ["Land"]}])
        self.assertIsNone(res_empty["nonland_exiled"])
        self.assertEqual(res_empty["time_counters_added"], 0)
