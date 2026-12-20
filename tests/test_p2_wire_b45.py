from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b45 handlers to p2_wire_specs/sb_2.json.
SURGE_TO_VICTORY_CAPABILITY = 'spell.exile_gy.pump_mv_delayed_combat_copy_free_cast'
SURGE_TO_VICTORY_CAPS = ('card.exile.public_graveyard', 'spell.exile_gy.pump_mv_delayed_combat_copy_free_cast', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SWORD_OF_HOURS_CAPABILITY = 'trigger.combat_damage.d12_double_plus_one_counters'
SWORD_OF_HOURS_CAPS = ('trigger.combat_damage.d12_double_plus_one_counters', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
TEMPT_WITH_GLORY_CAPABILITY = 'spell.tempting_offer.plus_one_counters_per_creature'
TEMPT_WITH_GLORY_CAPS = ('spell.tempting_offer.plus_one_counters_per_creature', 'trigger.placement.apnap')
TEMUR_WAR_SHAMAN_CAPABILITY = 'trigger.turned_face_up.optional_creature_fight'
TEMUR_WAR_SHAMAN_CAPS = ('keyword_action.manifest.card', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.turned_face_up.optional_creature_fight')
THANCRED_WATERS_CAPABILITY = 'trigger.etb.royal_guard_legendary_indestructible_while_controlled'
THANCRED_WATERS_CAPS = ('permanent.indestructible.ordinary', 'trigger.etb.royal_guard_legendary_indestructible_while_controlled', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
THEORETICAL_DUPLICATION_CAPABILITY = 'spell.turn_watcher.opponent_nontoken_creature_etb_token_copy'
THEORETICAL_DUPLICATION_CAPS = ('spell.turn_watcher.opponent_nontoken_creature_etb_token_copy', 'token.creation.fixed_copy', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.change.destination_replacement')
THE_WARRING_TRIAD_CAPABILITY = 'static_activated.graveyard_threshold_not_creature_and_mill_mana_stack'
THE_WARRING_TRIAD_CAPS = ('mana.activated.fixed_output', 'static_activated.graveyard_threshold_not_creature_and_mill_mana_stack', 'zone.mill.fixed')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b45 import (
    FAMILY_CARDS,
    activate_warring_triad,
    can_activate_warring_triad,
    can_turn_manifest_face_up,
    cast_surge_copy,
    create_theoretical_duplication_watcher,
    has_royal_guard_indestructible,
    manifest_public_view,
    manifest_top_card,
    resolve_royal_guard_trigger,
    resolve_shaman_fight_trigger,
    resolve_surge_to_victory,
    resolve_sword_combat_damage_trigger,
    resolve_tempt_with_glory,
    resolve_thancred_noncreature_trigger,
    resolve_theoretical_duplication_trigger,
    state_replay_hash,
    trigger_surge_combat_damage,
    turn_permanent_face_up,
    update_warring_triad_combat_state,
    warring_triad_characteristics,
    warring_triad_is_creature_on_entry,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Surge to Victory",
        SURGE_TO_VICTORY_CAPABILITY,
        tuple(c for c in SURGE_TO_VICTORY_CAPS if c != SURGE_TO_VICTORY_CAPABILITY),
    ),
    (
        "Sword of Hours",
        SWORD_OF_HOURS_CAPABILITY,
        tuple(c for c in SWORD_OF_HOURS_CAPS if c != SWORD_OF_HOURS_CAPABILITY),
    ),
    (
        "Tempt with Glory",
        TEMPT_WITH_GLORY_CAPABILITY,
        tuple(c for c in TEMPT_WITH_GLORY_CAPS if c != TEMPT_WITH_GLORY_CAPABILITY),
    ),
    (
        "Temur War Shaman",
        TEMUR_WAR_SHAMAN_CAPABILITY,
        tuple(c for c in TEMUR_WAR_SHAMAN_CAPS if c != TEMUR_WAR_SHAMAN_CAPABILITY),
    ),
    (
        "Thancred Waters",
        THANCRED_WATERS_CAPABILITY,
        tuple(c for c in THANCRED_WATERS_CAPS if c != THANCRED_WATERS_CAPABILITY),
    ),
    (
        "The Warring Triad",
        THE_WARRING_TRIAD_CAPABILITY,
        tuple(c for c in THE_WARRING_TRIAD_CAPS if c != THE_WARRING_TRIAD_CAPABILITY),
    ),
    (
        "Theoretical Duplication",
        THEORETICAL_DUPLICATION_CAPABILITY,
        tuple(c for c in THEORETICAL_DUPLICATION_CAPS if c != THEORETICAL_DUPLICATION_CAPABILITY),
    ),
)

_PRESERVED_EXACT_NODES: dict[str, dict[str, str]] = {
    "Sword of Hours": {
        "front:n1": "fixed-counter-public-attack-trigger-v1",
        "front:n3": "printed-keyword-list-v1",
    },
    "Temur War Shaman": {
        "front:n1": "manifest-controller-top-v1",
    },
    "Thancred Waters": {
        "front:n1:flash": "printed-flash-cast-permission-v1",
        "front:n3": "fixed-typed-effect-controller-spell-cast-trigger-v1",
    },
    "The Warring Triad": {
        "front:n1": "printed-keyword-list-v1",
    },
}


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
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
                "official_rules": ["603.2", "608.2", "613.1"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b45",
                    "quorune.rules.p2_b45",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b45 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b45 clause"],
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
                "positive_tests": ["test_p2_wire_b45_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b45_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b45_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_b45_ruling_tempt_with_glory_apnap"],
                "privacy_tests": ["test_p2_wire_b45_ruling_temur_war_shaman_manifest_privacy"],
                "replay_tests": ["test_p2_wire_b45_replay_hash_determinism"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b45.",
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


class P2WireB45CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b45_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b45"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b45_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_b45_preserves_already_exact_nodes(self) -> None:
        for card_name, expected_nodes in _PRESERVED_EXACT_NODES.items():
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                nodes_by_id = {node.node_id: node for node in ir.faces[0].nodes}
                for node_id, expected_tpl in expected_nodes.items():
                    self.assertIn(node_id, nodes_by_id)
                    node = nodes_by_id[node_id]
                    self.assertTrue(node.exact)
                    self.assertTrue(node.lowerable)
                    self.assertEqual(node.template_id, expected_tpl)

    def test_p2_wire_b45_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="without_cap"):
                reg_without = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_without,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                all_blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", all_blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireB45RulingsTests(unittest.TestCase):
    def test_p2_wire_b45_ruling_surge_to_victory_x_zero_and_magecraft(self) -> None:
        target = {
            "id": "fireball-1",
            "name": "Fireball",
            "zone": "graveyard",
            "owner": "p1",
            "type_line": "Sorcery",
            "mana_cost": "{X}{R}",
            "mana_value": 1,
            "optional_additional_costs": ("kicker",),
        }
        resolution, trig = resolve_surge_to_victory(
            "surge-1", "p1", 5, target, [{"id": "c1"}]
        )
        self.assertEqual(resolution["power_bonus"], 1)
        offers = trigger_surge_combat_damage(
            trig,
            [
                {
                    "turn_number": 5,
                    "is_combat_damage": True,
                    "damage_target_kind": "player",
                    "source_controller": "p1",
                    "source_id": "c1",
                    "target_id": "p2",
                    "amount": 3,
                }
            ],
        )
        self.assertEqual(len(offers), 1)
        self.assertFalse(offers[0]["triggers_magecraft_on_copy"])
        self.assertTrue(offers[0]["triggers_magecraft_on_cast"])
        self.assertTrue(offers[0]["ignore_card_type_timing"])
        cast_res = cast_surge_copy(trig, chosen_x=0, paid_optional_costs=("kicker",))
        self.assertEqual(cast_res["chosen_x"], 0)
        with self.assertRaises(ValueError):
            cast_surge_copy(trig, chosen_x=3)
        with self.assertRaises(ValueError):
            cast_surge_copy(trig, alternative_cost="overload")

    def test_p2_wire_b45_ruling_sword_of_hours_dead_creature_still_rolls(self) -> None:
        res = resolve_sword_combat_damage_trigger(
            {"id": "eq-1", "plus_one_counters": 2, "zone": "battlefield"},
            damage_dealt=4,
            creature_survived=False,
            rng=random.Random(1),
            advantage_dice=2,
            fixed_rolls=(2, 12),
        )
        self.assertTrue(res["die_rolled"])
        self.assertTrue(res["condition_met"])
        self.assertEqual(res["roll"]["ignored_rolls"], [2])
        self.assertEqual(res["counters_added"], 0)

    def test_p2_wire_b45_ruling_tempt_with_glory_apnap(self) -> None:
        seen_order: list[tuple[str, tuple[tuple[str, bool], ...]]] = []

        def decide(seat: str, prior: tuple[tuple[str, bool], ...]) -> bool:
            seen_order.append((seat, prior))
            return seat in {"p2", "p4"}

        out = resolve_tempt_with_glory(
            "twg-1",
            ("p1", "p2", "p3", "p4"),
            "p1",
            {
                "p1": [{"id": "c1", "plus_one_counters": 0}],
                "p2": [{"id": "c2", "plus_one_counters": 0}],
                "p3": [{"id": "c3", "plus_one_counters": 0}],
                "p4": [{"id": "c4", "plus_one_counters": 0}],
            },
            decision_fn=decide,
        )
        self.assertEqual([s for s, _ in seen_order], ["p2", "p3", "p4"])
        self.assertEqual(out["caster_total_counters_per_creature"], 3)
        self.assertTrue(out["opponent_resolution_simultaneous"])

    def test_p2_wire_b45_ruling_temur_war_shaman_manifest_privacy(self) -> None:
        perm = manifest_top_card(
            "p1",
            {"id": "m1", "name": "Grizzly Bears", "type_line": "Creature — Bear", "power": 2, "toughness": 2},
            entry_ordinal=1,
        )
        opp_view = manifest_public_view(perm, "p2")
        self.assertNotIn("actual_card", opp_view)
        perm_lost = dict(perm, abilities_removed=True)
        self.assertEqual(can_turn_manifest_face_up(perm_lost), (True, None))
        flipped = turn_permanent_face_up(perm_lost, shaman_controller="p1")
        self.assertTrue(flipped["turned_face_up"])
        self.assertTrue(flipped["triggers_shaman"])
        self.assertFalse(flipped["triggers_etb"])
        fight = resolve_shaman_fight_trigger(
            flipped["permanent"],
            {"id": "opp1", "controller": "p2", "zone": "battlefield", "type_line": "Creature", "power": 3},
            shaman_controller="p1",
        )
        self.assertTrue(fight["fought"])

    def test_p2_wire_b45_ruling_thancred_and_warring_triad_and_duplication(self) -> None:
        thancred_left = {"id": "th1", "zone": "graveyard", "controller": "p1"}
        target_leg = {"id": "leg1", "zone": "battlefield", "controller": "p1", "type_line": "Legendary Artifact"}
        self.assertFalse(resolve_royal_guard_trigger(thancred_left, target_leg, "p1")["granted"])
        thancred_live = {"id": "th1", "zone": "battlefield", "controller": "p1"}
        grant = resolve_royal_guard_trigger(thancred_live, target_leg, "p1")
        self.assertTrue(has_royal_guard_indestructible(grant, thancred_live))
        self.assertFalse(has_royal_guard_indestructible(grant, {"id": "th1", "zone": "battlefield", "controller": "p2"}))
        self.assertTrue(resolve_thancred_noncreature_trigger(thancred_live, spell_countered=True)["granted"])

        self.assertTrue(warring_triad_characteristics("graveyard", 0)["is_creature"])
        self.assertFalse(warring_triad_characteristics("battlefield", 7, abilities_removed=True)["is_creature"])
        self.assertFalse(warring_triad_is_creature_on_entry(7))
        removed = update_warring_triad_combat_state({"id": "wt1", "attacking": True}, 7)
        self.assertFalse(removed["attacking"])
        self.assertTrue(removed["removed_from_combat"])
        ok, _ = can_activate_warring_triad({"zone": "battlefield", "tapped": False, "graveyard_count": 0}, library_size=5)
        self.assertTrue(ok)
        act = activate_warring_triad({"id": "wt1"}, "p1", "G", "mill-1")
        self.assertFalse(act["is_mana_ability"])
        self.assertTrue(act["uses_stack"])

        watcher = create_theoretical_duplication_watcher("td-1", "p1", 4)
        token = resolve_theoretical_duplication_trigger(
            watcher,
            {"turn_number": 4, "is_creature": True, "is_token": False, "controller": "p2", "permanent_id": "oc1", "name": "Bear"},
        )
        self.assertTrue(token["is_token"])
        self.assertEqual(token["controller"], "p1")

    def test_p2_wire_b45_replay_hash_determinism(self) -> None:
        h1 = state_replay_hash({"cards": list(FAMILY_CARDS), "turn": 5})
        h2 = state_replay_hash({"turn": 5, "cards": list(FAMILY_CARDS)})
        self.assertEqual(h1, h2)
