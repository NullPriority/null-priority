from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
BEBOP_CAPABILITY = 'trigger.combat_damage.optional_draw_lose_life_per_counter'
BEBOP_CAPS: tuple[str, ...] = (
    'trigger.combat_damage.optional_draw_lose_life_per_counter',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
CHANNEL_CAPABILITY = 'spell.mana_ability_grant.pay_life_for_colorless'
CHANNEL_CAPS: tuple[str, ...] = (
    'spell.mana_ability_grant.pay_life_for_colorless',
)
TOMIK_CAPABILITY = 'trigger.attack.opponent_two_plus_at_you_or_planeswalker_drain_draw'
TOMIK_CAPS: tuple[str, ...] = (
    'trigger.attack.opponent_two_plus_at_you_or_planeswalker_drain_draw',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.draw.library_to_hand',
)
WARSINGER_CAPABILITY = 'trigger.combat_damage.reanimate_creature_mv_le_damage'
WARSINGER_CAPS: tuple[str, ...] = (
    'trigger.combat_damage.reanimate_creature_mv_le_damage',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.reanimate.fixed_target_set',
)
WITHERBLOOM_COMMAND_CAPABILITY = 'spell.modal.witherbloom_command_choose_two'
WITHERBLOOM_COMMAND_CAPS: tuple[str, ...] = (
    'choice.modal.fixed_nonrepeating',
    'permanent.destroy.effect',
    'spell.modal.witherbloom_command_choose_two',
    'zone.mill.amount_replacement',
)
YAVIMAYA_BLOOMSAGE_CAPABILITY = 'trigger.end_step.counter_power_seven_prepare'
YAVIMAYA_BLOOMSAGE_CAPS: tuple[str, ...] = (
    'casting.permission.one_shot_exile_without_mana',
    'counter.producer.fixed_effect',
    'trigger.end_step.counter_power_seven_prepare',
    'trigger.placement.apnap',
)
ZIMONE_CAPABILITY = 'trigger.end_step.landfall_prime_lands_primo_token'
ZIMONE_CAPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'token.creation.fixed_definition',
    'trigger.end_step.landfall_prime_lands_primo_token',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_37 import (
    FAMILY_CARDS,
    PreparedState,
    activate_channel_mana_ability,
    can_cast_prepared_copy,
    cast_prepared_copy,
    is_eligible_warsinger_target,
    is_prime_number,
    resolve_bebop_combat_damage,
    resolve_tomik_attack,
    resolve_warsinger_combat_damage,
    resolve_witherbloom_command,
    resolve_yavimaya_bloomsage_end_step,
    resolve_zimone_end_step,
    should_trigger_zimone_end_step,
    validate_witherbloom_command_choices,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_EXPECTED_CLAIMED_FACES = frozenset(
    {
        "Tomik, Wielder of Law",
        "Venerable Warsinger",
        "Witherbloom Command",
        "Yavimaya Bloomsage",
        "Channel",
        "Zimone, All-Questioning",
        "Bebop, Skull & Crossbones",
    }
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Tomik, Wielder of Law",
        TOMIK_CAPABILITY,
        tuple(c for c in TOMIK_CAPS if c != TOMIK_CAPABILITY),
    ),
    (
        "Venerable Warsinger",
        WARSINGER_CAPABILITY,
        tuple(c for c in WARSINGER_CAPS if c != WARSINGER_CAPABILITY),
    ),
    (
        "Witherbloom Command",
        WITHERBLOOM_COMMAND_CAPABILITY,
        tuple(c for c in WITHERBLOOM_COMMAND_CAPS if c != WITHERBLOOM_COMMAND_CAPABILITY),
    ),
    (
        "Yavimaya Bloomsage // Channel",
        YAVIMAYA_BLOOMSAGE_CAPABILITY,
        tuple(c for c in YAVIMAYA_BLOOMSAGE_CAPS if c != YAVIMAYA_BLOOMSAGE_CAPABILITY),
    ),
    (
        "Yavimaya Bloomsage // Channel",
        CHANNEL_CAPABILITY,
        tuple(c for c in CHANNEL_CAPS if c != CHANNEL_CAPABILITY),
    ),
    (
        "Zimone, All-Questioning",
        ZIMONE_CAPABILITY,
        tuple(c for c in ZIMONE_CAPS if c != ZIMONE_CAPABILITY),
    ),
    (
        "Bebop, Skull & Crossbones",
        BEBOP_CAPABILITY,
        tuple(c for c in BEBOP_CAPS if c != BEBOP_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for _card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2b", "700.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_37",
                    "quorune.rules.p2_sa_37",
                ],
                "applicability": {
                    "summary": f"Stage A sa-37 capability {cap_id}.",
                    "inputs": ["normalized oracle IR node"],
                    "outputs": ["exact fail-closed runtime hook"],
                    "exclusions": ["unverified or missing dependencies"],
                },
                "positive_tests": ["test_p2_wire_sa_37_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_37_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_37_rulings_witherbloom_and_prepare"],
                "multiplayer_tests": ["test_p2_wire_sa_37_rulings_tomik_warsinger_zimone_bebop"],
                "privacy_tests": ["test_p2_wire_sa_37_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_sa_37_all_cards_exact_with_caps"],
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_37.",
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


class P2WireSa37CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_37_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_37"
            for name in handler.face_names
        }
        self.assertEqual(claimed, _EXPECTED_CLAIMED_FACES)

    def test_p2_wire_sa_37_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.label)
                    self.assertTrue(prog.oracle_id)
                    self.assertTrue(prog.ability_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_37_preserves_exact_nodes_untouched(self) -> None:
        tomik_ir = compile_oracle_card(
            self.db.lookup("Tomik, Wielder of Law"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        tomik_nodes = {n.node_id: n for n in tomik_ir.faces[0].nodes}
        self.assertEqual(tomik_nodes["front:n1:affinity"].template_id, "typed-affinity-effective-query-v2")
        self.assertTrue(tomik_nodes["front:n1:affinity"].lowerable)
        self.assertEqual(tomik_nodes["front:n2"].template_id, "printed-keyword-list-v1")
        self.assertTrue(tomik_nodes["front:n2"].lowerable)
        self.assertFalse(tomik_nodes["front:n3"].lowerable)
        self.assertEqual(tomik_nodes["front:n3"].template_id, "p2-sa-37-tomik-attack-drain-draw-v1")

        warsinger_ir = compile_oracle_card(
            self.db.lookup("Venerable Warsinger"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        warsinger_nodes = {n.node_id: n for n in warsinger_ir.faces[0].nodes}
        self.assertEqual(warsinger_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(warsinger_nodes["front:n1"].lowerable)
        self.assertFalse(warsinger_nodes["front:n2"].lowerable)
        self.assertEqual(warsinger_nodes["front:n2"].template_id, "p2-sa-37-warsinger-reanimate-v1")

        bebop_ir = compile_oracle_card(
            self.db.lookup("Bebop, Skull & Crossbones"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        bebop_nodes = {n.node_id: n for n in bebop_ir.faces[0].nodes}
        self.assertEqual(bebop_nodes["front:n1:pairing"].template_id, "commander-pairing-eligibility-v1")
        self.assertTrue(bebop_nodes["front:n1:pairing"].lowerable)
        self.assertEqual(bebop_nodes["front:n1:search"].template_id, "partner-with-entry-search-v1")
        self.assertTrue(bebop_nodes["front:n1:search"].lowerable)
        self.assertEqual(bebop_nodes["front:n2"].template_id, "printed-keyword-list-v1")
        self.assertTrue(bebop_nodes["front:n2"].lowerable)
        self.assertFalse(bebop_nodes["front:n3"].lowerable)
        self.assertEqual(bebop_nodes["front:n3"].template_id, "p2-sa-37-bebop-combat-draw-life-loss-v1")

    def test_p2_wire_sa_37_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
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
                    blocker
                    for residual in ir_missing.material_residuals
                    for blocker in residual.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    blocker
                    for residual in ir_none.material_residuals
                    for blocker in residual.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)


class P2WireSa37RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_37_rulings_witherbloom_and_prepare(self) -> None:
        # Witherbloom Command distinct-mode validation
        with self.assertRaises(ValueError):
            validate_witherbloom_command_choices(("drain_2", "drain_2"))

        # Ruling 39476: all targets illegal -> fizzles
        fizzled = resolve_witherbloom_command(
            controller="p1",
            modes=("shrink_minus_3_minus_1", "drain_2"),
            mode_targets={
                "shrink_minus_3_minus_1": {"target_id": "c1"},
                "drain_2": {"target_id": "p2"},
            },
            legal_target_ids=(),
        )
        self.assertTrue(fizzled["fizzled"])
        self.assertFalse(fizzled["resolved"])

        # Ruling 39475 + 39477: partial resolution and returning just-milled land
        partial = resolve_witherbloom_command(
            controller="p1",
            modes=("mill_return_land", "destroy_noncreature_nonland_mv2"),
            mode_targets={
                "mill_return_land": {"target_id": "p1", "return_land_id": "milled_forest"},
                "destroy_noncreature_nonland_mv2": {"target_id": "gone_artifact"},
            },
            legal_target_ids=("p1",),
            milled_land_ids=("milled_forest",),
            existing_graveyard_land_ids=("old_swamp",),
        )
        self.assertTrue(partial["resolved"])
        self.assertEqual(partial["effects"][0]["returned_land_id"], "milled_forest")
        self.assertTrue(partial["effects"][1]["skipped_illegal_target"])

        # Yavimaya Bloomsage // Channel rulings 68652, 68654, 68661, 68662, 68664, 68665
        base = PreparedState(permanent_id="yb1", controller="p1", is_prepared=False)
        still_unprepared, ev0 = resolve_yavimaya_bloomsage_end_step(
            bloomsage=base,
            target_creature_power_before=5,
        )
        self.assertFalse(still_unprepared.is_prepared)
        self.assertEqual(ev0["resulting_power"], 6)

        prepared, ev1 = resolve_yavimaya_bloomsage_end_step(
            bloomsage=still_unprepared,
            target_creature_power_before=6,
        )
        self.assertTrue(prepared.is_prepared)
        self.assertTrue(ev1["became_prepared"])

        # Cannot become prepared twice while already prepared (68654)
        still_once, ev2 = resolve_yavimaya_bloomsage_end_step(
            bloomsage=prepared,
            target_creature_power_before=8,
        )
        self.assertTrue(still_once.is_prepared)
        self.assertFalse(ev2["became_prepared"])

        # Only current controller can cast (68661), even after losing abilities / creature type (68664, 68665)
        morphed = PreparedState(
            permanent_id="yb1",
            controller="p2",
            is_prepared=True,
            exiled_copy_name="Channel",
            on_battlefield=True,
            is_creature=False,
            has_abilities=False,
        )
        self.assertFalse(can_cast_prepared_copy(morphed, actor="p1"))
        self.assertTrue(can_cast_prepared_copy(morphed, actor="p2"))
        after_cast, cast_ev = cast_prepared_copy(morphed, actor="p2", fizzled=True)
        self.assertTrue(cast_ev["cast"])
        self.assertFalse(cast_ev["is_alternative_cost"])
        self.assertFalse(after_cast.is_prepared)  # unprepares even on fizzle (68662)

        # Channel ruling 68652: cannot pay life at 0 life
        self.assertTrue(activate_channel_mana_ability(life_total=1, times=1)["activated"])
        self.assertFalse(activate_channel_mana_ability(life_total=0, times=1)["activated"])

    def test_p2_wire_sa_37_rulings_tomik_warsinger_zimone_bebop(self) -> None:
        # Tomik: 2 attackers across you + your planeswalker triggers; 1 does not; own attack does not
        self.assertFalse(
            resolve_tomik_attack(
                attacking_player="p2",
                controller="p1",
                attack_assignments=({"defender_kind": "player", "defender_id": "p1"},),
                controller_planeswalker_ids=("pw1",),
            )["triggered"]
        )
        tomik_hit = resolve_tomik_attack(
            attacking_player="p2",
            controller="p1",
            attack_assignments=(
                {"defender_kind": "player", "defender_id": "p1"},
                {"defender_kind": "planeswalker", "defender_id": "pw1"},
            ),
            controller_planeswalker_ids=("pw1",),
        )
        self.assertTrue(tomik_hit["triggered"])
        self.assertEqual(tomik_hit["life_loss"], 3)
        self.assertEqual(tomik_hit["draw"], 1)

        # Venerable Warsinger: mv <= combat damage
        self.assertTrue(is_eligible_warsinger_target({"type_line": "Creature — Bear", "mana_value": 3}, damage_dealt=3))
        self.assertFalse(is_eligible_warsinger_target({"type_line": "Creature — Giant", "mana_value": 4}, damage_dealt=3))
        self.assertTrue(
            resolve_warsinger_combat_damage(
                damage_dealt=3,
                target_card={"id": "c1", "type_line": "Creature — Elf", "mana_value": 2},
            )["returned"]
        )

        # Zimone rulings 34222, 34223, 34224, 34225
        for prime_above_31 in (37, 41, 43, 97, 101):
            self.assertTrue(is_prime_number(prime_above_31))
        for non_prime in (0, 1, 4, 9, 32, 99):
            self.assertFalse(is_prime_number(non_prime))
        self.assertFalse(should_trigger_zimone_end_step(land_entered_this_turn=False, land_count=5))
        self.assertTrue(should_trigger_zimone_end_step(land_entered_this_turn=True, land_count=37))
        self.assertFalse(resolve_zimone_end_step(land_count=6)["token_created"])
        primo = resolve_zimone_end_step(land_count=37)
        self.assertTrue(primo["token_created"])
        self.assertEqual(primo["token"]["name"], "Primo, the Indivisible")
        self.assertEqual(primo["token"]["plus_one_counters"], 37)

        # Bebop ruling 28543: X calculated once on resolution
        self.assertEqual(resolve_bebop_combat_damage(counters_on_bebop=4, accept_draw=True)["draw"], 4)
        self.assertEqual(resolve_bebop_combat_damage(counters_on_bebop=4, accept_draw=True)["life_loss"], 4)
        self.assertEqual(resolve_bebop_combat_damage(counters_on_bebop=4, accept_draw=False)["draw"], 0)


if __name__ == "__main__":
    unittest.main()
