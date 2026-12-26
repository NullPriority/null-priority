from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import (
    build_wired_capability_registry,
    registry_without_cap,
    registry_without_cap_transitive,
)
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
CONSPICUOUS_SNOOP_CAPABILITY = 'static.library_top_goblin_grants_activated_abilities'
CONSPICUOUS_SNOOP_CAPS: tuple[str, ...] = (
    'static.library_top.cast_power4_creature_haste_eot',
    'static.library_top_goblin_grants_activated_abilities',
)
DEN_OF_THE_BUGBEAR_CAPABILITY = 'activated.animate_land_goblin_attack_token_tapped_attacking'
DEN_OF_THE_BUGBEAR_CAPS: tuple[str, ...] = (
    'activated.animate_land_goblin_attack_token_tapped_attacking',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
WAR_MACHINE_CAPABILITY = 'trigger.attack.modified_creatures_gain_double_strike'
WAR_MACHINE_CAPS: tuple[str, ...] = (
    'trigger.attack.modified_creatures_gain_double_strike',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
WEST_COAST_EXPANSION_CAPABILITY = 'spell.draw_x.if_x_ge_5_free_cast_hero_from_hand'
WEST_COAST_EXPANSION_CAPS: tuple[str, ...] = (
    'casting.alternative_cost.conditional_zero_mana',
    'spell.draw_x.if_x_ge_5_free_cast_hero_from_hand',
)
WILLIE_LUMPKIN_CAPABILITY = 'trigger.combat_damage_opponent.draw_and_may_draw_for_attack_lock'
WILLIE_LUMPKIN_CAPS: tuple[str, ...] = (
    'actions.restriction.static_player',
    'trigger.combat_damage_opponent.draw_and_may_draw_for_attack_lock',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
WKABI_CAPABILITY = 'trigger.attack_with_commander.artifact_mv4_rhino_token'
WKABI_CAPS: tuple[str, ...] = (
    'combat.damage.assignment.trample',
    'format.commander.designated_construction',
    'trigger.attack_with_commander.artifact_mv4_rhino_token',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_sa_30 import (
    FAMILY_CARDS,
    den_of_the_bugbear_enters_tapped,
    resolve_conspicuous_snoop_abilities,
    resolve_den_of_the_bugbear_activation,
    resolve_den_of_the_bugbear_attack_triggers,
    resolve_war_machine_attack_trigger,
    resolve_west_coast_expansion,
    resolve_willie_lumpkin_trigger,
    resolve_wkabi_attack_trigger,
)
from p2_wire_compiler_assertions import (
    assert_wire_card_exact,
    assert_wire_card_missing_capability,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_p2_wire_fragment_manifest_well_formed

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_30_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "W'Kabi, Shield of the Nation",
        WKABI_CAPABILITY,
        tuple(c for c in WKABI_CAPS if c != WKABI_CAPABILITY),
    ),
    (
        "War Machine, Avenging Arsenal",
        WAR_MACHINE_CAPABILITY,
        tuple(c for c in WAR_MACHINE_CAPS if c != WAR_MACHINE_CAPABILITY),
    ),
    (
        "West Coast Expansion",
        WEST_COAST_EXPANSION_CAPABILITY,
        tuple(c for c in WEST_COAST_EXPANSION_CAPS if c != WEST_COAST_EXPANSION_CAPABILITY),
    ),
    (
        "Willie Lumpkin, Postman",
        WILLIE_LUMPKIN_CAPABILITY,
        tuple(c for c in WILLIE_LUMPKIN_CAPS if c != WILLIE_LUMPKIN_CAPABILITY),
    ),
    (
        "Conspicuous Snoop",
        CONSPICUOUS_SNOOP_CAPABILITY,
        tuple(c for c in CONSPICUOUS_SNOOP_CAPS if c != CONSPICUOUS_SNOOP_CAPABILITY),
    ),
    (
        "Den of the Bugbear",
        DEN_OF_THE_BUGBEAR_CAPABILITY,
        tuple(c for c in DEN_OF_THE_BUGBEAR_CAPS if c != DEN_OF_THE_BUGBEAR_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        official_rules=['602.2', '603.2', '608.2c', '613.1f'],
        implementation_components=['quorune.compiler.p2_wire_sa_30', 'quorune.rules.p2_sa_30'],
        summary_template='Dedicated sa-30 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-30 clause'],
        positive_tests=['test_p2_wire_sa_30_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_30_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_30_preserves_exact_nodes'],
        multiplayer_tests=['test_p2_wire_sa_30_ruling_willie_lumpkin_attack_lock'],
        privacy_tests=['test_p2_wire_sa_30_ruling_conspicuous_snoop_rulings'],
        replay_tests=['test_p2_wire_sa_30_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_30.',
    )


class P2WireSA30CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_30_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_30"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS) - {"War Machine, Avenging Arsenal"})

    def test_p2_wire_sa_30_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_sa_30_preserves_exact_nodes(self) -> None:
        wkabi_ir = compile_oracle_card(
            self.db.lookup("W'Kabi, Shield of the Nation"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        wkabi_nodes = {n.node_id: n for n in wkabi_ir.faces[0].nodes}
        self.assertEqual(wkabi_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(wkabi_nodes["front:n1"].lowerable)
        self.assertEqual(wkabi_nodes["front:n2"].template_id, "p2-sa-30-wkabi-commander-rhino-v1")
        self.assertFalse(wkabi_nodes["front:n2"].lowerable)

        wm_ir = compile_oracle_card(
            self.db.lookup("War Machine, Avenging Arsenal"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        wm_nodes = {n.node_id: n for n in wm_ir.faces[0].nodes}
        self.assertEqual(wm_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(wm_nodes["front:n1"].lowerable)
        self.assertTrue(wm_nodes["front:n2"].lowerable)
        self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn",
                      wm_nodes["front:n2"].capability_dependencies)

        wl_ir = compile_oracle_card(
            self.db.lookup("Willie Lumpkin, Postman"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        wl_nodes = {n.node_id: n for n in wl_ir.faces[0].nodes}
        self.assertEqual(wl_nodes["front:n1"].template_id, "intrinsic-unblockable-v1")
        self.assertTrue(wl_nodes["front:n1"].lowerable)
        self.assertFalse(wl_nodes["front:n2"].lowerable)

        snoop_ir = compile_oracle_card(
            self.db.lookup("Conspicuous Snoop"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        snoop_nodes = {n.node_id: n for n in snoop_ir.faces[0].nodes}
        self.assertEqual(snoop_nodes["front:n1"].template_id, "reveal-own-library-top-v1")
        self.assertTrue(snoop_nodes["front:n1"].lowerable)
        self.assertEqual(snoop_nodes["front:n2"].template_id, "cast-library-top-public-query-v1")
        self.assertTrue(snoop_nodes["front:n2"].lowerable)
        self.assertFalse(snoop_nodes["front:n3"].lowerable)

        den_ir = compile_oracle_card(
            self.db.lookup("Den of the Bugbear"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        den_nodes = {n.node_id: n for n in den_ir.faces[0].nodes}
        self.assertEqual(
            den_nodes["front:n1"].template_id,
            "zone-entry-state-self-other-land-count-tapped-when-met-v1",
        )
        self.assertTrue(den_nodes["front:n1"].lowerable)
        self.assertEqual(den_nodes["front:n2"].template_id, "activated-mana-fixed-output-v1")
        self.assertTrue(den_nodes["front:n2"].lowerable)
        self.assertFalse(den_nodes["front:n3"].lowerable)

    def test_p2_wire_sa_30_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            if cap_id == WAR_MACHINE_CAPABILITY:
                cap_id = "continuous.resolution.fixed_characteristics_until_end_of_turn"
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                if card_name == "War Machine, Avenging Arsenal":
                    for registry, blocker in (
                        (registry_without_cap_transitive(_DEFAULT_REGISTRY_PATH, cap_id), f"capability:missing:{cap_id}"),
                        (None, "mechanic:cr-611-continuous-effects"),
                    ):
                        ir = compile_oracle_card(
                            record, capability_registry=registry, capability_profile="commander_review",
                        )
                        self.assertNotEqual("exact", ir.status)
                        attack, = [n for n in ir.faces[0].nodes if n.event == "creature.attacks"]
                        self.assertFalse(attack.exact)
                        blockers = {b for r in ir.material_residuals if r.residual_id in attack.residual_ids
                                    for b in r.blockers}
                        self.assertIn(blocker, blockers)
                        if registry is None:
                            self.assertIn("mechanic:double strike", blockers)
                    continue
                assert_wire_card_missing_capability(
                    self, record, cap_id,
                    lambda: compile_oracle_card, lambda: (lambda missing_cap: registry_without_cap(_DEFAULT_REGISTRY_PATH, missing_cap)),
                )

    def test_p2_wire_sa_30_fragment_manifest_well_formed(self) -> None:
        assert_p2_wire_fragment_manifest_well_formed(self, _FRAGMENT_PATH, "sa-30", _WIRED_CAP_SPECS)


class P2WireSA30RulesTests(unittest.TestCase):
    def test_p2_wire_sa_30_ruling_wkabi_commander_rhino(self) -> None:
        ok = resolve_wkabi_attack_trigger(
            attacking_with_commander=True,
            controlled_permanents=({"type_line": "Artifact", "mana_value": 4},),
        )
        self.assertTrue(ok.triggered)
        self.assertIsNotNone(ok.token)
        assert ok.token is not None
        self.assertEqual((ok.token.power, ok.token.toughness), (4, 4))
        self.assertEqual(ok.token.colors, ("G",))
        self.assertEqual(ok.token.subtypes, ("Rhino",))
        self.assertEqual(ok.token.keywords, ("trample",))

        no_cmdr = resolve_wkabi_attack_trigger(
            attacking_with_commander=False,
            controlled_permanents=({"type_line": "Artifact", "mana_value": 5},),
        )
        self.assertFalse(no_cmdr.triggered)

        low_mv = resolve_wkabi_attack_trigger(
            attacking_with_commander=True,
            controlled_permanents=({"type_line": "Artifact", "mana_value": 3},),
        )
        self.assertFalse(low_mv.triggered)

    def test_p2_wire_sa_30_ruling_war_machine_modified(self) -> None:
        creatures = (
            {
                "object_id": "c1",
                "controller": "p1",
                "type_line": "Creature — Human",
                "attacking": True,
                "counters_count": 1,
            },
            {
                "object_id": "c2",
                "controller": "p1",
                "type_line": "Creature — Human",
                "attacking": True,
                "attached_equipment_count": 0,
                "attached_controlled_aura_count": 0,
                "counters_count": 0,
            },
            {
                "object_id": "c3",
                "controller": "p1",
                "type_line": "Creature — Human",
                "attacking": False,
                "attached_equipment_count": 1,
            },
            {
                "object_id": "c4",
                "controller": "p2",
                "type_line": "Creature — Human",
                "attacking": True,
                "attached_controlled_aura_count": 1,
            },
        )
        res = resolve_war_machine_attack_trigger(
            controller="p1",
            attacking_source_id="wm1",
            creatures=creatures,
        )
        self.assertEqual(res.affected_creature_ids, ("c1",))
        self.assertEqual(res.granted_keyword, "double strike")
        self.assertEqual(res.duration, "until_end_of_turn")

    def test_p2_wire_sa_30_ruling_west_coast_expansion(self) -> None:
        hero = {"object_id": "h1", "type_line": "Legendary Creature — Human Hero"}
        non_hero = {"object_id": "n1", "type_line": "Creature — Goblin"}

        under = resolve_west_coast_expansion(x_value=4, hand_cards=(hero,), chosen_hero_id="h1")
        self.assertEqual(under.cards_drawn, 4)
        self.assertFalse(under.free_cast_hero_eligible)
        self.assertIsNone(under.cast_card_id)

        ok = resolve_west_coast_expansion(x_value=5, hand_cards=(hero, non_hero), chosen_hero_id="h1")
        self.assertEqual(ok.cards_drawn, 5)
        self.assertTrue(ok.free_cast_hero_eligible)
        self.assertEqual(ok.cast_card_id, "h1")
        self.assertFalse(ok.paid_mana_cost)

        with self.assertRaises(ValueError):
            resolve_west_coast_expansion(x_value=5, hand_cards=(non_hero,), chosen_hero_id="n1")

    def test_p2_wire_sa_30_ruling_willie_lumpkin_attack_lock(self) -> None:
        accepted = resolve_willie_lumpkin_trigger(
            controller="p1",
            damaged_opponent="p2",
            opponent_chooses_draw=True,
        )
        self.assertEqual((accepted.controller_drew, accepted.opponent_drew), (1, 1))
        self.assertEqual(accepted.attack_lock_player, "p2")
        self.assertEqual(accepted.protected_player, "p1")
        self.assertTrue(accepted.protects_permanents)

        declined = resolve_willie_lumpkin_trigger(
            controller="p1",
            damaged_opponent="p2",
            opponent_chooses_draw=False,
        )
        self.assertEqual((declined.controller_drew, declined.opponent_drew), (1, 0))
        self.assertIsNone(declined.attack_lock_player)

    def test_p2_wire_sa_30_ruling_conspicuous_snoop_rulings(self) -> None:
        taunter = {
            "object_id": "g1",
            "name": "Brash Taunter",
            "type_line": "Creature — Goblin",
            "activated_abilities": (
                "{2}{R}, {T}: Brash Taunter fights another target creature.",
                "Indestructible",
            ),
        }
        granted = resolve_conspicuous_snoop_abilities(
            top_card=taunter,
            top_card_revealed=True,
            mid_action=False,
            prior_top_card_id=None,
            prior_link_generation=0,
        )
        self.assertTrue(granted.grants_abilities)
        self.assertEqual(len(granted.granted_abilities), 1)
        self.assertIn("Conspicuous Snoop fights", granted.granted_abilities[0].text)
        self.assertEqual(granted.granted_abilities[0].link_generation, 1)

        mid_cast = resolve_conspicuous_snoop_abilities(
            top_card=taunter,
            top_card_revealed=True,
            mid_action=True,
        )
        self.assertFalse(mid_cast.grants_abilities)
        self.assertEqual(mid_cast.reason, "top_card_not_revealed")

        same_top = resolve_conspicuous_snoop_abilities(
            top_card=taunter,
            top_card_revealed=True,
            prior_top_card_id="g1",
            prior_link_generation=1,
        )
        self.assertTrue(same_top.link_active)
        self.assertEqual(same_top.granted_abilities[0].link_generation, 1)

        new_top = resolve_conspicuous_snoop_abilities(
            top_card={**taunter, "object_id": "g2"},
            top_card_revealed=True,
            prior_top_card_id="g1",
            prior_link_generation=1,
        )
        self.assertFalse(new_top.link_active)
        self.assertEqual(new_top.granted_abilities[0].link_generation, 2)

    def test_p2_wire_sa_30_ruling_den_of_the_bugbear_rulings(self) -> None:
        self.assertFalse(den_of_the_bugbear_enters_tapped(existing_other_lands_count=1))
        self.assertTrue(den_of_the_bugbear_enters_tapped(existing_other_lands_count=2))

        sick = resolve_den_of_the_bugbear_activation(
            prior_activation_count=0,
            controlled_continuously_since_turn_start=False,
        )
        self.assertTrue(sick.is_creature)
        self.assertTrue(sick.is_land)
        self.assertEqual((sick.power, sick.toughness), (3, 2))
        self.assertFalse(sick.can_attack)
        self.assertFalse(sick.can_tap_for_mana)

        twice = resolve_den_of_the_bugbear_activation(
            prior_activation_count=1,
            controlled_continuously_since_turn_start=True,
        )
        self.assertTrue(twice.can_attack)
        self.assertEqual(twice.attack_trigger_count, 2)

        tokens = resolve_den_of_the_bugbear_attack_triggers(
            attack_trigger_count=twice.attack_trigger_count
        )
        self.assertEqual(tokens.tokens_created, 2)
        self.assertEqual((tokens.token_power, tokens.token_toughness), (1, 1))
        self.assertTrue(tokens.tapped_and_attacking)
