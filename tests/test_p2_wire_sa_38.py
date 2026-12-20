from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
COIN_OF_MASTERY_CAPS: tuple[str, ...] = (
    'counter.placement.quantity_replacement',
    'replacement.entry.creature_artifact_mana_plus_one_counters',
    'trigger.event.normalized_public_action',
    'zone.change.destination_replacement',
)
COIN_OF_MASTERY_DEPS: tuple[str, ...] = (
    'counter.placement.quantity_replacement',
    'trigger.event.normalized_public_action',
    'zone.change.destination_replacement',
)
ELECTRIC_SEAWEED_CAPS: tuple[str, ...] = (
    'trigger.etb.delayed_dies_damage_non_wall_creatures',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
)
ELECTRIC_SEAWEED_DEPS: tuple[str, ...] = (
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
)
FAST_FORWARD_CAPS: tuple[str, ...] = (
    'casting.cost.modifier.fixed_query',
    'casting.cost.self_reduction_per_opponent_attacked_this_turn',
    'trigger.event.normalized_public_action',
)
FAST_FORWARD_DEPS: tuple[str, ...] = (
    'casting.cost.modifier.fixed_query',
    'trigger.event.normalized_public_action',
)
FOOT_CHOPPER_CAPS: tuple[str, ...] = (
    'attachment.equip.fixed_mana',
    'permanent.sacrifice.fixed_source',
    'trigger.combat_damage.equipped_optional_sacrifice_draw_last_power',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
FOOT_CHOPPER_DEPS: tuple[str, ...] = (
    'attachment.equip.fixed_mana',
    'permanent.sacrifice.fixed_source',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
HERO_CAPS: tuple[str, ...] = (
    'spell.draw_x_and_copy_token_mv_le_x',
    'token.creation.fixed_copy',
    'zone.change.destination_replacement',
)
HERO_DEPS: tuple[str, ...] = (
    'token.creation.fixed_copy',
    'zone.change.destination_replacement',
)
PIZZASAUR_CAPS: tuple[str, ...] = (
    'counter.placement.quantity_replacement',
    'trigger.etb.counters_reflexive_destroy_mv_le_total_counters',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
PIZZASAUR_DEPS: tuple[str, ...] = (
    'counter.placement.quantity_replacement',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_38 import (
    CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS,
    CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE,
    CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION,
    CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW,
    CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN,
    CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY,
    FAMILY_CARDS,
    FAMILY_ORACLE_IDS,
    apply_coin_of_mastery_entry_counters,
    coin_of_mastery_extra_counters,
    electric_seaweed_create_delayed_trigger,
    electric_seaweed_non_wall_damage_targets,
    electric_seaweed_should_fire_delayed_trigger,
    fast_forward_generic_cost_reduction,
    fast_forward_goaded_targets,
    fast_forward_total_cost,
    foot_chopper_resolve_saboteur,
    foot_chopper_should_trigger,
    hero_build_copy_token_spec,
    hero_effective_mana_value,
    hero_validate_copy_target,
    is_food_artifact,
    pizzasaur_resolve_etb_counters,
    pizzasaur_resolve_reflexive_destroy,
    pizzasaur_total_counters_among_controlled,
    pizzasaur_validate_reflexive_target,
    resolve_here_comes_a_new_hero,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Coin of Mastery", CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS, COIN_OF_MASTERY_DEPS, COIN_OF_MASTERY_CAPS),
    ("Dimension X Pizzasaur", CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY, PIZZASAUR_DEPS, PIZZASAUR_CAPS),
    ("Electric Seaweed", CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE, ELECTRIC_SEAWEED_DEPS, ELECTRIC_SEAWEED_CAPS),
    ("Fast Forward", CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION, FAST_FORWARD_DEPS, FAST_FORWARD_CAPS),
    ("Foot Chopper", CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW, FOOT_CHOPPER_DEPS, FOOT_CHOPPER_CAPS),
    ("Here Comes a New Hero!", CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN, HERO_DEPS, HERO_CAPS),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, _ in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "707.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_38",
                    "quorune.rules.p2_sa_38",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-38 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-38 clause"],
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
                "positive_tests": ["test_p2_wire_sa_38_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_38_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_38_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_38_ruling_fast_forward_cost_and_goad"],
                "privacy_tests": ["test_p2_wire_sa_38_ruling_foot_chopper_last_known_power"],
                "replay_tests": ["test_p2_wire_sa_38_ruling_hero_copy_and_x_mv"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_38.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(missing_cap: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [entry for entry in raw["capabilities"] if entry["id"] != missing_cap]
    for card_name, cap_id, deps, _ in _WIRED_CAP_SPECS:
        if cap_id == missing_cap or cap_id in {entry["id"] for entry in caps}:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "707.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_38",
                    "quorune.rules.p2_sa_38",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-38 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-38 clause"],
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
                "positive_tests": ["test_p2_wire_sa_38_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_38_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_38_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_38_ruling_fast_forward_cost_and_goad"],
                "privacy_tests": ["test_p2_wire_sa_38_ruling_foot_chopper_last_known_power"],
                "replay_tests": ["test_p2_wire_sa_38_ruling_hero_copy_and_x_mv"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed test.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA38Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(str(_PINNED_DB))
        cls.reg_with_caps = _registry_with_fragment_caps()

    def test_p2_wire_sa_38_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        sa38_handlers = [h for h in handlers if h.source == "p2_wire_sa_38"]
        self.assertEqual(len(sa38_handlers), 6)
        covered = {name for h in sa38_handlers for name in h.face_names}
        self.assertEqual(covered, set(FAMILY_CARDS))

    def test_p2_wire_sa_38_all_cards_exact_with_caps(self) -> None:
        for card_name, cap_id, _, _ in _WIRED_CAP_SPECS:
            rec = self.db.lookup(card_name)
            self.assertEqual(rec.oracle_id, FAMILY_ORACLE_IDS[card_name])
            for profile in ("traditional", "commander_duel", "commander_review"):
                ir = compile_oracle_card(
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=profile,
                )
                self.assertEqual(ir.status, "exact", f"{card_name} ({profile}) status={ir.status}")
                self.assertTrue(all(f.exact for f in ir.faces), card_name)
                self.assertTrue(all(not f.residuals for f in ir.faces), card_name)
                wired = [n for f in ir.faces for n in f.nodes if n.template_id and n.template_id.startswith("sa-38-")]
                if card_name == "Fast Forward" and profile == "commander_review":
                    # On commander_review, quantity_expression.opponents_attacked_this_turn is trusted
                    # natively so p2_wire_sa_38 intentionally leaves front:n1 untouched.
                    self.assertEqual(len(wired), 0, f"{card_name} ({profile}) should stay untouched")
                    continue
                self.assertEqual(len(wired), 1, f"{card_name} expected exactly 1 sa-38 wired node")
                self.assertFalse(wired[0].lowerable, card_name)
                self.assertIn(cap_id, wired[0].capability_dependencies, card_name)

    def test_p2_wire_sa_38_preserves_already_exact_nodes(self) -> None:
        expected_templates = {
            "Coin of Mastery": {"front:n2": "create-fixed-treasure-token-v1"},
            "Dimension X Pizzasaur": {"front:n2": "bound-effect-program-v1"},
            "Electric Seaweed": {
                "front:n1": "printed-keyword-list-v1",
                "front:n3": "damage-any-target-self-creature-v1",
            },
            "Fast Forward": {"front:n2": "fixed-goad-public-set-v2"},
            "Foot Chopper": {
                "front:n1": "create-token-then-attach-source-v1",
                "front:n2": "continuous-attached-fixed-characteristics-v1",
                "front:n4": "printed-keyword-list-v1",
            },
        }
        for card_name, preserved_map in expected_templates.items():
            rec = self.db.lookup(card_name)
            ir = compile_oracle_card(rec, capability_registry=self.reg_with_caps)
            nodes_by_id = {n.node_id: n for f in ir.faces for n in f.nodes}
            for node_id, expected_tpl in preserved_map.items():
                self.assertIn(node_id, nodes_by_id)
                self.assertTrue(nodes_by_id[node_id].exact)
                self.assertEqual(nodes_by_id[node_id].template_id, expected_tpl)

    def test_p2_wire_sa_38_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _, _ in _WIRED_CAP_SPECS:
            rec = self.db.lookup(card_name)
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = compile_oracle_card(rec, capability_registry=reg_missing)
            self.assertNotEqual(ir_missing.status, "exact", card_name)
            blockers_missing = {b for f in ir_missing.faces for r in f.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing, card_name)

            ir_none = compile_oracle_card(rec, capability_registry=None)
            self.assertNotEqual(ir_none.status, "exact", card_name)
            blockers_none = {b for f in ir_none.faces for r in f.residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none, card_name)

    def test_p2_wire_sa_38_generated_programs(self) -> None:
        for card_name in FAMILY_CARDS:
            rec = self.db.lookup(card_name)
            ir = compile_oracle_card(rec, capability_registry=self.reg_with_caps)
            programs = generated_programs(self.db, rec, capability_registry=self.reg_with_caps)
            for prog in programs:
                self.assertEqual(prog.oracle_id, FAMILY_ORACLE_IDS[card_name])
                self.assertTrue(prog.key)
                for eff in prog.effects:
                    if isinstance(eff, dict):
                        self.assertNotIn("p2_sa_38_version", eff)

    def test_p2_wire_sa_38_ruling_coin_of_mastery(self) -> None:
        payments = [
            {"amount": 2, "source_type_line": "Artifact Land"},
            {"amount": 1, "from_artifact_source": True, "source_type_line": "Treasure"},
            {"amount": 2, "source_type_line": "Basic Land — Forest"},
        ]
        self.assertEqual(
            coin_of_mastery_extra_counters(
                controller="p1", entry_controller="p1", is_creature=True, was_cast=True, mana_payments=payments
            ),
            3,
        )
        # Non-cast entry, opponent creature, or non-creature get 0 counters
        self.assertEqual(
            coin_of_mastery_extra_counters(
                controller="p1", entry_controller="p1", is_creature=True, was_cast=False, mana_payments=payments
            ),
            0,
        )
        self.assertEqual(
            coin_of_mastery_extra_counters(
                controller="p1", entry_controller="p2", is_creature=True, was_cast=True, mana_payments=payments
            ),
            0,
        )
        card_state = {"type_line": "Creature — Mutant", "counters": {"+1/+1": 1}}
        added = apply_coin_of_mastery_entry_counters(
            card_state, controller="p1", entry_controller="p1", mana_payments=payments
        )
        self.assertEqual(added, 3)
        self.assertEqual(card_state["counters"]["+1/+1"], 4)

    def test_p2_wire_sa_38_ruling_pizzasaur_reflexive_and_food(self) -> None:
        self.assertTrue(is_food_artifact("Artifact Creature — Food Alien Mutant"))
        self.assertTrue(is_food_artifact("Artifact — Food"))
        self.assertFalse(is_food_artifact("Creature — Food"))

        target = {"object_id": "c1", "type_line": "Creature — Ninja", "counters": {}}
        etb = pizzasaur_resolve_etb_counters(target)
        self.assertEqual(etb, {"counters_placed": 2, "reflexive_triggered": True, "target_chosen_now": False})
        self.assertEqual(target["counters"]["+1/+1"], 2)

        perms = [
            {"controller": "p1", "counters": {"+1/+1": 2}},
            {"controller": "p1", "counters": {"charge": 1}},
            {"controller": "p2", "counters": {"+1/+1": 10}},
        ]
        self.assertEqual(pizzasaur_total_counters_among_controlled(perms, controller="p1"), 3)
        self.assertTrue(pizzasaur_validate_reflexive_target(None, permanents=perms, controller="p1"))
        ok_target = {"object_id": "opp1", "type_line": "Creature — Bear", "mana_cost": "{2}{G}", "zone": "battlefield"}
        self.assertEqual(
            pizzasaur_resolve_reflexive_destroy(ok_target, permanents=perms, controller="p1"),
            {"destroyed": True, "target_id": "opp1"},
        )
        self.assertEqual(ok_target["zone"], "graveyard")
        too_big = {"object_id": "opp2", "type_line": "Creature — Wurm", "mana_cost": "{4}{G}", "zone": "battlefield"}
        with self.assertRaises(GameRuleError):
            pizzasaur_resolve_reflexive_destroy(too_big, permanents=perms, controller="p1")

    def test_p2_wire_sa_38_ruling_electric_seaweed(self) -> None:
        watcher = electric_seaweed_create_delayed_trigger("seaweed-1", controller="p1", turn_number=4)
        self.assertTrue(
            electric_seaweed_should_fire_delayed_trigger(watcher, dying_creature_id="other-1", current_turn=4)
        )
        self.assertFalse(
            electric_seaweed_should_fire_delayed_trigger(watcher, dying_creature_id="seaweed-1", current_turn=4)
        )
        self.assertFalse(
            electric_seaweed_should_fire_delayed_trigger(watcher, dying_creature_id="other-1", current_turn=5)
        )
        creatures = [
            {"object_id": "w1", "type_line": "Creature — Plant Wall", "zone": "battlefield"},
            {"object_id": "c1", "type_line": "Creature — Goblin", "zone": "battlefield"},
            {"object_id": "c2", "type_line": "Creature — Elf", "zone": "graveyard"},
        ]
        self.assertEqual(
            electric_seaweed_non_wall_damage_targets(creatures),
            ({"object_id": "c1", "damage": 1},),
        )

    def test_p2_wire_sa_38_ruling_fast_forward_cost_and_goad(self) -> None:
        self.assertEqual(fast_forward_generic_cost_reduction(["p2", "p3", "p2"]), 2)
        cost = fast_forward_total_cost(cost_increases=1, opponents_attacked_this_turn=["p2", "p3", "p4"])
        self.assertEqual(cost["generic"], 2)
        self.assertEqual(cost["mana_cost"], "{2}{R}")
        self.assertEqual(cost["mana_value"], 5)
        creatures = [
            {"object_id": "mine", "controller": "p1", "type_line": "Creature — Ninja", "zone": "battlefield"},
            {"object_id": "opp", "controller": "p2", "type_line": "Creature — Orc", "zone": "battlefield"},
        ]
        self.assertEqual(fast_forward_goaded_targets(creatures, controller="p1"), ("opp",))

    def test_p2_wire_sa_38_ruling_foot_chopper_last_known_power(self) -> None:
        self.assertTrue(
            foot_chopper_should_trigger(
                equipped_creature_id="eq1",
                damage_source_id="eq1",
                recipient_is_player=True,
                is_combat_damage=True,
            )
        )
        self.assertFalse(
            foot_chopper_should_trigger(
                equipped_creature_id="eq1",
                damage_source_id="eq1",
                recipient_is_player=True,
                is_combat_damage=False,
            )
        )
        ninja = {"object_id": "eq1", "power": 5, "zone": "battlefield"}
        declined = foot_chopper_resolve_saboteur(ninja, choose_sacrifice=False)
        self.assertEqual(declined, {"sacrificed": False, "cards_to_draw": 0, "last_known_power": None})
        self.assertEqual(ninja["zone"], "battlefield")
        accepted = foot_chopper_resolve_saboteur(ninja, choose_sacrifice=True)
        self.assertEqual(accepted, {"sacrificed": True, "cards_to_draw": 5, "last_known_power": 5})
        self.assertEqual(ninja["zone"], "graveyard")

    def test_p2_wire_sa_38_ruling_hero_copy_and_x_mv(self) -> None:
        self.assertEqual(hero_effective_mana_value("{X}{X}{1}{U}"), 2)
        hydra = {
            "object_id": "h1",
            "name": "Test Hydra",
            "mana_cost": "{X}{G}",
            "type_line": "Creature — Hydra",
            "power": 0,
            "toughness": 0,
            "tapped": True,
            "counters": {"+1/+1": 5},
            "attachments": ["eq1"],
        }
        self.assertTrue(hero_validate_copy_target(hydra, x_value=1))
        spec = hero_build_copy_token_spec(hydra, controller="p1", token_id="tok-1")
        self.assertEqual(spec["mana_value"], 1)
        self.assertFalse(spec["tapped"])
        self.assertEqual(spec["counters"], {})
        self.assertEqual(spec["attachments"], [])

        result = resolve_here_comes_a_new_hero(
            target_player="p1", x_value=1, controller="p1", target_creature=hydra, token_id="tok-2"
        )
        self.assertEqual(result["cards_drawn"], 1)
        self.assertEqual(result["token_created"]["object_id"], "tok-2")

        with self.assertRaises(GameRuleError):
            resolve_here_comes_a_new_hero(
                target_player="p1",
                x_value=1,
                controller="p1",
                target_creature={"type_line": "Creature — Dragon", "mana_cost": "{3}{R}{R}"},
            )


if __name__ == "__main__":
    unittest.main()
