from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
CACHE_GRAB_CAPS: tuple[str, ...] = (
    'spell.mill_four_optional_permanent_squirrel_food',
    'token.creation.fixed_definition',
    'zone.mill.food_paid_public_permanent_recovery',
)
CACHE_GRAB_DEPS: tuple[str, ...] = (
    'token.creation.fixed_definition',
    'zone.mill.food_paid_public_permanent_recovery',
)
COMMUNAL_BREWING_ALL_CAPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.etb.any_opponents_draw_ingredient_counters',
    'trigger.event.normalized_public_action',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'trigger.spell_cast.creature_enters_with_ingredient_counters',
    'zone.draw.library_to_hand',
)
COMMUNAL_BREWING_CAST_CAPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'trigger.spell_cast.creature_enters_with_ingredient_counters',
)
COMMUNAL_BREWING_CAST_DEPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
COMMUNAL_BREWING_ETB_CAPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.etb.any_opponents_draw_ingredient_counters',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
COMMUNAL_BREWING_ETB_DEPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
DOMRI_PLUS_ONE_CAPS: tuple[str, ...] = (
    'activation.loyalty.add_red_or_green_creature_spells_cant_be_countered',
    'activation.loyalty.positive_counter_cost',
    'mana.activated.fixed_output',
)
DOMRI_PLUS_ONE_DEPS: tuple[str, ...] = (
    'activation.loyalty.positive_counter_cost',
    'mana.activated.fixed_output',
)
ECHOING_ASSAULT_TRIGGER_CAPS: tuple[str, ...] = (
    'token.creation.fixed_copy',
    'trigger.attack_player.copy_nontoken_attacker_1_1_tapped_attacking_sac',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
ECHOING_ASSAULT_TRIGGER_DEPS: tuple[str, ...] = (
    'token.creation.fixed_copy',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
EVERCOAT_ALL_CAPS: tuple[str, ...] = (
    'static.double_hideaway_three',
    'trigger.combat_damage_player.play_linked_hideaway_free',
    'trigger.event.normalized_public_action',
    'trigger.event.normalized_zone_change',
    'trigger.keyword.hideaway_numbered',
    'trigger.placement.apnap',
    'zone.exile.linked_hideaway_play',
)
EVERCOAT_DAMAGE_CAPS: tuple[str, ...] = (
    'trigger.combat_damage_player.play_linked_hideaway_free',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.exile.linked_hideaway_play',
)
EVERCOAT_DAMAGE_DEPS: tuple[str, ...] = (
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.exile.linked_hideaway_play',
)
EVERCOAT_HIDEAWAY_CAPS: tuple[str, ...] = (
    'static.double_hideaway_three',
    'trigger.event.normalized_zone_change',
    'trigger.keyword.hideaway_numbered',
    'trigger.placement.apnap',
)
EVERCOAT_HIDEAWAY_DEPS: tuple[str, ...] = (
    'trigger.event.normalized_zone_change',
    'trigger.keyword.hideaway_numbered',
    'trigger.placement.apnap',
)
FISHERS_TALENT_ALL_CAPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'replacement.token_creation.fish_to_shark',
    'replacement.token_creation.shark_to_octopus',
    'token.creation.fixed_definition',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'trigger.upkeep.look_top_reveal_land_fish_then_draw',
    'zone.change.destination_replacement',
    'zone.draw.library_to_hand',
)
FISHERS_TALENT_FISH_TO_SHARK_CAPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'replacement.token_creation.fish_to_shark',
    'token.creation.fixed_definition',
    'zone.change.destination_replacement',
)
FISHERS_TALENT_FISH_TO_SHARK_DEPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'token.creation.fixed_definition',
    'zone.change.destination_replacement',
)
FISHERS_TALENT_SHARK_TO_OCTOPUS_CAPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'replacement.token_creation.shark_to_octopus',
    'token.creation.fixed_definition',
    'zone.change.destination_replacement',
)
FISHERS_TALENT_SHARK_TO_OCTOPUS_DEPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'token.creation.fixed_definition',
    'zone.change.destination_replacement',
)
FISHERS_TALENT_UPKEEP_CAPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'token.creation.fixed_definition',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'trigger.upkeep.look_top_reveal_land_fish_then_draw',
    'zone.draw.library_to_hand',
)
FISHERS_TALENT_UPKEEP_DEPS: tuple[str, ...] = (
    'permanent.class.fixed_lifecycle',
    'token.creation.fixed_definition',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_59 import (
    CAPABILITY_CACHE_GRAB,
    CAPABILITY_COMMUNAL_BREWING_CAST,
    CAPABILITY_COMMUNAL_BREWING_ETB,
    CAPABILITY_DOMRI_PLUS_ONE,
    CAPABILITY_ECHOING_ASSAULT_TRIGGER,
    CAPABILITY_EVERCOAT_DAMAGE,
    CAPABILITY_EVERCOAT_HIDEAWAY,
    CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK,
    CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS,
    CAPABILITY_FISHERS_TALENT_UPKEEP,
    FAMILY_CARDS,
    FOOD_ABILITY_TEXT,
    apply_fishers_talent_token_replacement,
    can_controller_view_hideaway_card,
    can_counter_spell_under_domri,
    communal_brewing_counters_for_cast,
    evercoat_hideaway_specs,
    is_permanent_card,
    resolve_cache_grab,
    resolve_communal_brewing_etb,
    resolve_domri_plus_one,
    resolve_echoing_assault_trigger,
    resolve_evercoat_play_exiled,
    resolve_fishers_talent_upkeep,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Cache Grab", CAPABILITY_CACHE_GRAB, CACHE_GRAB_DEPS, ("111.1", "608.2c", "701.13")),
    (
        "Communal Brewing",
        CAPABILITY_COMMUNAL_BREWING_ETB,
        COMMUNAL_BREWING_ETB_DEPS,
        ("115.6", "122.1", "603.2"),
    ),
    (
        "Communal Brewing",
        CAPABILITY_COMMUNAL_BREWING_CAST,
        COMMUNAL_BREWING_CAST_DEPS,
        ("122.1", "603.2", "608.2h"),
    ),
    (
        "Domri, Anarch of Bolas",
        CAPABILITY_DOMRI_PLUS_ONE,
        DOMRI_PLUS_ONE_DEPS,
        ("602.2", "605.1a", "606.3"),
    ),
    (
        "Echoing Assault",
        CAPABILITY_ECHOING_ASSAULT_TRIGGER,
        ECHOING_ASSAULT_TRIGGER_DEPS,
        ("508.4", "603.7", "707.2", "707.9b"),
    ),
    (
        "Evercoat Ursine",
        CAPABILITY_EVERCOAT_HIDEAWAY,
        EVERCOAT_HIDEAWAY_DEPS,
        ("702.75a", "702.75b"),
    ),
    (
        "Evercoat Ursine",
        CAPABILITY_EVERCOAT_DAMAGE,
        EVERCOAT_DAMAGE_DEPS,
        ("107.3b", "118.9c", "305.2", "603.4"),
    ),
    (
        "Fisher's Talent",
        CAPABILITY_FISHERS_TALENT_UPKEEP,
        FISHERS_TALENT_UPKEEP_DEPS,
        ("111.1", "603.2", "716.2a"),
    ),
    (
        "Fisher's Talent",
        CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK,
        FISHERS_TALENT_FISH_TO_SHARK_DEPS,
        ("614.1a", "614.6", "616.1", "716.2a"),
    ),
    (
        "Fisher's Talent",
        CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS,
        FISHERS_TALENT_SHARK_TO_OCTOPUS_DEPS,
        ("614.1a", "614.6", "616.1", "716.2a"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_59",
                    "quorune.rules.p2_sa_59",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-59 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-59 clause"],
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
                "positive_tests": ["test_p2_wire_sa_59_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_59_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_59_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_59_rulings_communal_brewing_and_echoing"],
                "privacy_tests": ["test_p2_wire_sa_59_rulings_evercoat_ursine"],
                "replay_tests": ["test_p2_wire_sa_59_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_59.",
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
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id == missing_cap or cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_59",
                    "quorune.rules.p2_sa_59",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-59 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-59 clause"],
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
                "positive_tests": ["test_p2_wire_sa_59_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_59_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_59_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_59_rulings_communal_brewing_and_echoing"],
                "privacy_tests": ["test_p2_wire_sa_59_rulings_evercoat_ursine"],
                "replay_tests": ["test_p2_wire_sa_59_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_59.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA59Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_59_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source == "p2_wire_sa_59" for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_59_all_cards_exact_with_caps(self) -> None:
        expected_nodes = {
            "Cache Grab": ((0, CACHE_GRAB_CAPS),),
            "Communal Brewing": ((0, COMMUNAL_BREWING_ETB_CAPS), (1, COMMUNAL_BREWING_CAST_CAPS)),
            "Domri, Anarch of Bolas": ((1, DOMRI_PLUS_ONE_CAPS),),
            "Echoing Assault": ((1, ECHOING_ASSAULT_TRIGGER_CAPS),),
            "Evercoat Ursine": ((1, EVERCOAT_HIDEAWAY_CAPS), (2, EVERCOAT_DAMAGE_CAPS)),
            "Fisher's Talent": (
                (1, FISHERS_TALENT_UPKEEP_CAPS),
                (4, FISHERS_TALENT_FISH_TO_SHARK_CAPS),
                (7, FISHERS_TALENT_SHARK_TO_OCTOPUS_CAPS),
            ),
        }
        for name, node_specs in expected_nodes.items():
            ir = self._compile(name, self.reg_with_caps)
            self.assertEqual(ir.status, "exact", f"{name} expected exact, got {ir.status}")
            face = ir.faces[0]
            self.assertTrue(face.exact)
            self.assertEqual(face.residuals, ())
            for node_idx, caps in node_specs:
                node = face.nodes[node_idx]
                self.assertTrue(node.exact)
                self.assertFalse(node.lowerable)
                self.assertEqual(node.capability_dependencies, caps)

    def test_p2_wire_sa_59_preserves_already_exact_nodes(self) -> None:
        domri = self._compile("Domri, Anarch of Bolas", self.reg_with_caps).faces[0]
        self.assertEqual(domri.nodes[0].template_id, "continuous-fixed-query-anthem-v2")
        self.assertTrue(domri.nodes[0].lowerable)
        self.assertEqual(domri.nodes[2].template_id, "fixed-target-creature-fight-v1")
        self.assertTrue(domri.nodes[2].lowerable)

        echoing = self._compile("Echoing Assault", self.reg_with_caps).faces[0]
        self.assertEqual(echoing.nodes[0].template_id, "continuous-fixed-query-keyword-grant-v2")
        self.assertTrue(echoing.nodes[0].lowerable)

        ursine = self._compile("Evercoat Ursine", self.reg_with_caps).faces[0]
        self.assertEqual(ursine.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(ursine.nodes[0].lowerable)

        talent = self._compile("Fisher's Talent", self.reg_with_caps).faces[0]
        self.assertEqual(talent.nodes[0].template_id, "class-lifecycle-reminder-v1")
        self.assertEqual(talent.nodes[2].template_id, "class-level-activation-v1")
        self.assertEqual(talent.nodes[3].template_id, "class-level-static-scope-v1")
        self.assertEqual(talent.nodes[5].template_id, "class-level-activation-v1")
        self.assertEqual(talent.nodes[6].template_id, "class-level-static-scope-v1")
        for idx in (0, 2, 3, 5, 6):
            self.assertTrue(talent.nodes[idx].lowerable)

    def test_p2_wire_sa_59_fail_closed_without_caps_or_none(self) -> None:
        cases = (
            ("Cache Grab", CAPABILITY_CACHE_GRAB, CACHE_GRAB_CAPS),
            ("Communal Brewing", CAPABILITY_COMMUNAL_BREWING_ETB, COMMUNAL_BREWING_ALL_CAPS),
            ("Communal Brewing", CAPABILITY_COMMUNAL_BREWING_CAST, COMMUNAL_BREWING_ALL_CAPS),
            ("Domri, Anarch of Bolas", CAPABILITY_DOMRI_PLUS_ONE, DOMRI_PLUS_ONE_CAPS),
            ("Echoing Assault", CAPABILITY_ECHOING_ASSAULT_TRIGGER, ECHOING_ASSAULT_TRIGGER_CAPS),
            ("Evercoat Ursine", CAPABILITY_EVERCOAT_HIDEAWAY, EVERCOAT_ALL_CAPS),
            ("Evercoat Ursine", CAPABILITY_EVERCOAT_DAMAGE, EVERCOAT_ALL_CAPS),
            ("Fisher's Talent", CAPABILITY_FISHERS_TALENT_UPKEEP, FISHERS_TALENT_ALL_CAPS),
            ("Fisher's Talent", CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK, FISHERS_TALENT_ALL_CAPS),
            ("Fisher's Talent", CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS, FISHERS_TALENT_ALL_CAPS),
        )
        for name, missing_cap, all_caps in cases:
            ir_missing = self._compile(name, _registry_without_cap(missing_cap))
            face_missing = ir_missing.faces[0]
            self.assertFalse(face_missing.exact, f"{name} must fail closed without {missing_cap}")
            blockers_missing = {b for r in face_missing.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{missing_cap}", blockers_missing)

            ir_none = self._compile(name, None)
            face_none = ir_none.faces[0]
            self.assertFalse(face_none.exact, f"{name} must fail closed with registry=None")
            blockers_none = {b for r in face_none.residuals for b in r.blockers}
            for cap in all_caps:
                self.assertIn(f"capability:{cap}", blockers_none)

    def test_p2_wire_sa_59_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            # Newly wired p2_sa_59 nodes are lowerable=False, so they must not emit generic programs.
            self.assertFalse(any("p2-sa-59" in prog.key for prog in progs))

    def test_p2_wire_sa_59_rulings_cache_grab(self) -> None:
        lib = [
            {"name": "Chatterfang", "type_line": "Legendary Creature — Squirrel Warrior"},
            {"name": "Shock", "type_line": "Instant"},
            {"name": "Forest", "type_line": "Basic Land — Forest"},
            {"name": "Sol Ring", "type_line": "Artifact"},
            {"name": "Extra", "type_line": "Sorcery"},
        ]
        self.assertTrue(is_permanent_card(lib[0]))
        self.assertFalse(is_permanent_card(lib[1]))
        res = resolve_cache_grab(lib, selected_index=0, controls_squirrel=False)
        self.assertEqual(res["returned_card"]["name"], "Chatterfang")
        self.assertEqual(len(res["graveyard_cards"]), 3)
        self.assertEqual(len(res["remaining_library"]), 1)
        self.assertIsNotNone(res["created_food"])
        self.assertEqual(res["created_food"]["abilities"], (FOOD_ABILITY_TEXT,))
        self.assertEqual(res["created_food"]["card_types"], ("artifact",))
        self.assertEqual(res["created_food"]["subtypes"], ("Food",))

        res_no_food = resolve_cache_grab(lib, selected_index=3, controls_squirrel=False)
        self.assertIsNone(res_no_food["created_food"])
        with self.assertRaises(GameRuleError):
            resolve_cache_grab(lib, selected_index=1)

    def test_p2_wire_sa_59_rulings_communal_brewing_and_echoing(self) -> None:
        zero_targets = resolve_communal_brewing_etb((), legal_target_opponents=("p2", "p3"))
        self.assertFalse(zero_targets["fizzled"])
        self.assertEqual(zero_targets["ingredient_counters_added"], 1)

        all_illegal = resolve_communal_brewing_etb(("p2", "p3"), legal_target_opponents=())
        self.assertTrue(all_illegal["fizzled"])
        self.assertEqual(all_illegal["ingredient_counters_added"], 0)

        partial = resolve_communal_brewing_etb(("p2", "p3"), legal_target_opponents=("p2",))
        self.assertEqual(partial["drawn_by"], ("p2",))
        self.assertEqual(partial["ingredient_counters_added"], 2)

        self.assertEqual(
            communal_brewing_counters_for_cast(
                on_battlefield=False,
                current_ingredient_counters=0,
                last_known_ingredient_counters=4,
            ),
            4,
        )

        clone_target = {
            "name": "Clone",
            "card_types": ("creature",),
            "is_token": False,
            "attacking_player": "p2",
            "copying": {
                "name": "Grizzly Bears",
                "card_types": ("creature",),
                "subtypes": ("Bear",),
                "colors": ("G",),
                "abilities": ("Whenever this enters, draw a card.",),
            },
        }
        tok = resolve_echoing_assault_trigger(clone_target, attacked_player="p2")
        self.assertEqual(tok.name, "Grizzly Bears")
        self.assertEqual((tok.power, tok.toughness), (1, 1))
        self.assertTrue(tok.tapped)
        self.assertEqual(tok.attacking_player, "p2")
        self.assertFalse(tok.declared_as_attacker)
        self.assertFalse(tok.triggers_attack_abilities)
        self.assertTrue(tok.triggers_etb_abilities)
        self.assertTrue(tok.sacrifice_at_next_end_step)

        with self.assertRaises(GameRuleError):
            resolve_echoing_assault_trigger({**clone_target, "is_token": True}, attacked_player="p2")

    def test_p2_wire_sa_59_rulings_domri(self) -> None:
        res = resolve_domri_plus_one("g", is_sorcery_timing=True)
        self.assertEqual(res["mana_added"], "G")
        self.assertFalse(res["is_mana_ability"])
        self.assertTrue(res["uses_stack"])
        self.assertTrue(res["creature_spells_cant_be_countered_this_turn"])

        with self.assertRaises(GameRuleError):
            resolve_domri_plus_one("R", is_sorcery_timing=False)
        with self.assertRaises(GameRuleError):
            resolve_domri_plus_one("U", is_sorcery_timing=True)

        counter_res = can_counter_spell_under_domri(
            is_creature_spell=True, domri_plus_one_active=True
        )
        self.assertTrue(counter_res["legal_target"])
        self.assertFalse(counter_res["spell_countered"])
        self.assertTrue(counter_res["additional_effects_still_happen"])

    def test_p2_wire_sa_59_rulings_evercoat_ursine(self) -> None:
        h1, h2 = evercoat_hideaway_specs()
        self.assertEqual(h1["look_count"], 3)
        self.assertEqual(h2["look_count"], 3)
        self.assertTrue(h1["face_down"])
        self.assertTrue(can_controller_view_hideaway_card("p1", historical_controllers=("p1", "p2")))
        self.assertFalse(can_controller_view_hideaway_card("p3", historical_controllers=("p1", "p2")))

        land_ok = resolve_evercoat_play_exiled(
            {"type_line": "Land"}, during_resolution=True, land_plays_remaining=1
        )
        self.assertEqual(land_ok["played_as"], "land")
        self.assertEqual(land_ok["land_plays_remaining"], 0)
        with self.assertRaises(GameRuleError):
            resolve_evercoat_play_exiled(
                {"type_line": "Land"}, during_resolution=True, land_plays_remaining=0
            )
        with self.assertRaises(GameRuleError):
            resolve_evercoat_play_exiled(
                {"type_line": "Sorcery", "mana_cost": "{X}{G}"},
                during_resolution=True,
                chosen_x=3,
            )
        with self.assertRaises(GameRuleError):
            resolve_evercoat_play_exiled(
                {"type_line": "Instant", "mana_cost": "{1}{G}"},
                during_resolution=False,
            )
        with self.assertRaises(GameRuleError):
            resolve_evercoat_play_exiled(
                {"type_line": "Creature", "mana_cost": "{3}{G}"},
                during_resolution=True,
                chosen_alternative_cost="evoke",
            )

    def test_p2_wire_sa_59_rulings_fishers_talent(self) -> None:
        lib = [{"name": "Island", "type_line": "Basic Land — Island"}]
        upkeep_skip = resolve_fishers_talent_upkeep(lib, reveal_if_land=False)
        self.assertFalse(upkeep_skip["revealed"])
        self.assertIsNone(upkeep_skip["created_token"])
        self.assertEqual(upkeep_skip["drew_card"]["name"], "Island")

        upkeep_rev = resolve_fishers_talent_upkeep(lib, reveal_if_land=True)
        self.assertTrue(upkeep_rev["revealed"])
        self.assertEqual(upkeep_rev["created_token"]["subtypes"], ("Fish",))

        chained = apply_fishers_talent_token_replacement(
            {"name": "Fish", "card_types": ("creature",), "subtypes": ("Fish",), "abilities": ("flying",)},
            class_level=3,
            modifiers={"tapped": True, "attacking": True},
        )
        self.assertEqual(chained["token"]["subtypes"], ("Octopus",))
        self.assertEqual((chained["token"]["power"], chained["token"]["toughness"]), (8, 8))
        self.assertEqual(chained["token"]["abilities"], ())
        self.assertEqual(chained["replacements_applied"], ("fish_to_shark", "shark_to_octopus"))
        self.assertEqual(chained["modifiers"], {"tapped": True, "attacking": True})


if __name__ == "__main__":
    unittest.main()
