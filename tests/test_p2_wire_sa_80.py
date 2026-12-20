from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
HANCOCK_CAPABILITY = "static.pump.zombie_or_mutant_by_source_counters"
HAROLD_AND_BOB_CAPABILITY = "trigger.dies.self_return_as_aura_enchant_forest_mana_rad"
HELIOS_ONE_CAPABILITY = "activation.energy.pay_x_sacrifice_destroy_nonland_mv_x"
IAN_THE_RECKLESS_CAPABILITY = "trigger.attack.modified_optional_damage_self_and_target"
INFESTING_RADROACH_COMBAT_CAPABILITY = "trigger.combat_damage.player_rad_counters"
INFESTING_RADROACH_MILL_CAPABILITY = "trigger.graveyard.opponent_mill_nonland_return_hand"
JASON_BRIGHT_CAPABILITY = "trigger.dies.zombie_or_mutant_power_differs_base_draw"

HANCOCK_CAPS: tuple[str, ...] = (HANCOCK_CAPABILITY,)
HAROLD_AND_BOB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HAROLD_AND_BOB_CAPABILITY,
            "attachment.aura.simple_object",
            "mana.activated.fixed_output",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "variant.rad.inherent_resolution",
            "zone.return.triggered_graveyard_aura_entry",
        }
    )
)
HELIOS_ONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HELIOS_ONE_CAPABILITY,
            "activation.energy.fixed_payment",
            "activation.source_zone_change.fixed",
            "counter.producer.fixed_player_effect",
            "target.revalidate_resolution",
        }
    )
)
IAN_THE_RECKLESS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IAN_THE_RECKLESS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
INFESTING_RADROACH_COMBAT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INFESTING_RADROACH_COMBAT_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "variant.rad.inherent_resolution",
        }
    )
)
INFESTING_RADROACH_MILL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INFESTING_RADROACH_MILL_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.mill.event_recipient",
        }
    )
)
JASON_BRIGHT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JASON_BRIGHT_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_80 import (
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    apply_hancock_static_bonus,
    effective_base_power,
    is_creature_modified,
    permanent_mana_value,
    resolve_harold_and_bob_dies,
    resolve_harold_and_bob_enchanted_forest_mana,
    resolve_helios_one_destroy,
    resolve_ian_the_reckless_attack,
    resolve_jason_bright_dies,
    resolve_radroach_combat_damage,
    resolve_radroach_graveyard_return,
    should_radroach_graveyard_trigger,
    state_replay_hash,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Hancock, Ghoulish Mayor",
        HANCOCK_CAPABILITY,
        tuple(c for c in HANCOCK_CAPS if c != HANCOCK_CAPABILITY),
        ("122.1a", "604.1", "604.2", "613.4c"),
    ),
    (
        "Harold and Bob, First Numens",
        HAROLD_AND_BOB_CAPABILITY,
        tuple(c for c in HAROLD_AND_BOB_CAPS if c != HAROLD_AND_BOB_CAPABILITY),
        ("111.10", "205.1a", "205.1b", "205.3h", "303.4f", "603.6c", "613.1d", "725.1"),
    ),
    (
        "HELIOS One",
        HELIOS_ONE_CAPABILITY,
        tuple(c for c in HELIOS_ONE_CAPS if c != HELIOS_ONE_CAPABILITY),
        ("122.1a", "202.3", "202.3e", "602.2", "602.5d", "701.7a", "701.17"),
    ),
    (
        "Ian the Reckless",
        IAN_THE_RECKLESS_CAPABILITY,
        tuple(c for c in IAN_THE_RECKLESS_CAPS if c != IAN_THE_RECKLESS_CAPABILITY),
        ("120.1", "603.2", "603.4", "608.2h", "700.9"),
    ),
    (
        "Infesting Radroach",
        INFESTING_RADROACH_COMBAT_CAPABILITY,
        tuple(c for c in INFESTING_RADROACH_COMBAT_CAPS if c != INFESTING_RADROACH_COMBAT_CAPABILITY),
        ("120.3", "510.2", "603.2", "725.1"),
    ),
    (
        "Infesting Radroach",
        INFESTING_RADROACH_MILL_CAPABILITY,
        tuple(c for c in INFESTING_RADROACH_MILL_CAPS if c != INFESTING_RADROACH_MILL_CAPABILITY),
        ("404.1", "603.2", "603.4", "701.13a"),
    ),
    (
        "Jason Bright, Glowing Prophet",
        JASON_BRIGHT_CAPABILITY,
        tuple(c for c in JASON_BRIGHT_CAPS if c != JASON_BRIGHT_CAPABILITY),
        ("121.1", "208.4", "603.10a", "613.4b", "613.4c"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for _card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(official_rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_specs.sa_71_80",
                    "quorune.rules.p2_sa_80",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-80 lowering for {_card_name}.",
                    "inputs": ["oracle text matching canonical sa-80 clause"],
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
                "positive_tests": ["test_p2_wire_sa_80_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_80_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_80_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_80_infesting_radroach_combat_rad_and_mill_batch_ruling"],
                "privacy_tests": ["test_p2_wire_sa_80_harold_and_bob_aura_return_and_token_ruling"],
                "replay_tests": ["test_p2_wire_sa_80_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_specs/sa_71_80.json.",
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


class P2WireSa80CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_80_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_71_80:sa-80-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))

    def test_p2_wire_sa_80_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_80_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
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
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_80_preserves_already_exact_nodes(self) -> None:
        checks = (
            ("Hancock, Ghoulish Mayor", 1, "undying-death-return-counter-v1", (0,)),
            ("Harold and Bob, First Numens", 0, "printed-keyword-list-v1", (1,)),
            ("HELIOS One", 0, "activated-mana-fixed-output-v1", (2,)),
            ("HELIOS One", 1, "place-fixed-player-counter-controller-v1", (2,)),
            ("Infesting Radroach", 0, "printed-keyword-list-v1", (2, 3)),
            ("Infesting Radroach", 1, "intrinsic-block-prohibition-v1", (2, 3)),
            ("Jason Bright, Glowing Prophet", 1, "fixed-target-counter-characteristics-sequence-v1", (0,)),
        )
        for card_name, idx, expected_tpl, wired_indices in checks:
            record = self.db.lookup(card_name)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.faces[0].nodes[idx].template_id, expected_tpl)
            self.assertTrue(ir.faces[0].nodes[idx].exact)
            for wi in wired_indices:
                self.assertFalse(ir.faces[0].nodes[wi].lowerable)


class P2WireSa80RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_80_hancock_zombie_mutant_single_bonus_ruling(self) -> None:
        # Scryfall ruling (2024-03-08): Zombie + Mutant gets +X/+X only once.
        creatures = [
            {"id": "hancock", "controller": "p1", "subtypes": ("Zombie", "Mutant", "Advisor")},
            {"id": "both", "controller": "p1", "subtypes": ("Zombie", "Mutant")},
            {"id": "zombie", "controller": "p1", "subtypes": ("Zombie",)},
            {"id": "human", "controller": "p1", "subtypes": ("Human",)},
            {"id": "opp_zombie", "controller": "p2", "subtypes": ("Zombie",)},
        ]
        res = apply_hancock_static_bonus(
            creatures,
            hancock_id="hancock",
            hancock_controller="p1",
            hancock_counters={"+1/+1": 1, "shield": 2},
        )
        self.assertEqual(res.bonus_per_creature, 3)
        self.assertEqual(res.bonuses_by_id, {"both": (3, 3), "zombie": (3, 3)})
        self.assertEqual(len(state_replay_hash(res.to_dict())), 64)

    def test_p2_wire_sa_80_harold_and_bob_aura_return_and_token_ruling(self) -> None:
        forests = [{"id": "f1", "controller": "p1", "subtypes": ("Forest",)}]
        # Token copy won't return
        tok = resolve_harold_and_bob_dies(
            was_creature=True, is_token=True, controller="p1", forest_candidates=forests
        )
        self.assertFalse(tok.returned)
        self.assertEqual(tok.reason, "token_cannot_return")

        # No legal Forest remains in graveyard
        none_res = resolve_harold_and_bob_dies(
            was_creature=True,
            is_token=False,
            controller="p1",
            forest_candidates=[{"id": "f2", "controller": "p2", "subtypes": ("Forest",)}],
        )
        self.assertFalse(none_res.returned)
        self.assertEqual(none_res.reason, "no_legal_forest")

        # Valid return as Aura enchanting controlled Forest
        ok = resolve_harold_and_bob_dies(
            was_creature=True,
            is_token=False,
            controller="p1",
            forest_candidates=forests,
            chosen_forest_id="f1",
        )
        self.assertTrue(ok.returned)
        self.assertEqual(ok.types, ("Enchantment",))
        self.assertEqual(ok.subtypes, ("Aura",))
        self.assertTrue(ok.abilities_lost)
        mana = resolve_harold_and_bob_enchanted_forest_mana(
            color="G", controller_rad_counters=1
        )
        self.assertEqual(mana.mana_added, 3)
        self.assertEqual(mana.rad_counters_after, 3)

    def test_p2_wire_sa_80_helios_one_energy_mv_and_x_ruling(self) -> None:
        # Scryfall ruling (2024-03-08): X in mana cost is 0; token without cost is 0.
        self.assertEqual(permanent_mana_value({"mana_cost": "{X}{R}{R}"}), 2)
        self.assertEqual(permanent_mana_value({"mana_cost": None, "is_token": True}), 0)

        res = resolve_helios_one_destroy(
            controller_energy=3,
            announced_x=2,
            target_permanent={"id": "t1", "types": ("Artifact",), "mana_cost": "{X}{U}{U}"},
            is_sorcery_timing=True,
        )
        self.assertTrue(res.target_destroyed)
        self.assertEqual(res.energy_after, 1)

        with self.assertRaises(ValueError):
            resolve_helios_one_destroy(
                controller_energy=1,
                announced_x=2,
                target_permanent={"id": "t1", "types": ("Artifact",), "mana_value": 2},
                is_sorcery_timing=True,
            )
        with self.assertRaises(ValueError):
            resolve_helios_one_destroy(
                controller_energy=3,
                announced_x=0,
                target_permanent={"id": "l1", "types": ("Land",), "mana_value": 0},
                is_sorcery_timing=True,
            )
        with self.assertRaises(ValueError):
            resolve_helios_one_destroy(
                controller_energy=3,
                announced_x=0,
                target_permanent={"id": "tok", "types": ("Creature",), "is_token": True},
                is_sorcery_timing=False,
            )

    def test_p2_wire_sa_80_ian_the_reckless_modified_intervening_if_and_lki_ruling(self) -> None:
        self.assertFalse(
            is_creature_modified(equipment_count=0, controlled_aura_count=0, total_counter_count=0)
        )
        self.assertTrue(
            is_creature_modified(equipment_count=0, controlled_aura_count=1, total_counter_count=0)
        )
        # Not modified on attack -> won't trigger
        r1 = resolve_ian_the_reckless_attack(
            is_modified_on_attack=False,
            is_modified_on_resolve_or_lki=True,
            left_battlefield=False,
            power_or_lki_power=4,
            choose_to_deal=True,
            controller_id="p1",
            target_id="p2",
        )
        self.assertFalse(r1.triggered)
        self.assertFalse(r1.resolved)
        # Left battlefield while modified -> uses LKI power
        r2 = resolve_ian_the_reckless_attack(
            is_modified_on_attack=True,
            is_modified_on_resolve_or_lki=True,
            left_battlefield=True,
            power_or_lki_power=5,
            choose_to_deal=True,
            controller_id="p1",
            target_id="p2",
        )
        self.assertTrue(r2.resolved)
        self.assertTrue(r2.used_lki)
        self.assertEqual(r2.damage_to_controller, 5)
        self.assertEqual(r2.damage_to_target, 5)

    def test_p2_wire_sa_80_infesting_radroach_combat_rad_and_mill_batch_ruling(self) -> None:
        dmg = resolve_radroach_combat_damage(damaged_player="p2", damage_dealt=2)
        self.assertTrue(dmg.triggered)
        self.assertEqual(dmg.rad_counters_added, 2)

        # Same-batch self-mill + opponent nonland mill still triggers
        trig = should_radroach_graveyard_trigger(
            opponent_milled_cards=[{"types": ("Land",)}, {"types": ("Creature",)}],
            radroach_in_graveyard=False,
            radroach_milled_in_same_batch=True,
        )
        self.assertTrue(trig)
        ret = resolve_radroach_graveyard_return(triggered=trig, choose_to_return=True)
        self.assertTrue(ret.returned_to_hand)
        self.assertEqual(ret.destination_zone, "hand")

        # Lands only -> does not trigger
        self.assertFalse(
            should_radroach_graveyard_trigger(
                opponent_milled_cards=[{"types": ("Land",)}],
                radroach_in_graveyard=True,
            )
        )

    def test_p2_wire_sa_80_jason_bright_base_power_and_cda_ruling(self) -> None:
        # Scryfall ruling (2024-03-08): CDA sets base power; modifying effects do not.
        base = effective_base_power(printed_power=None, cda_power=4)
        self.assertEqual(base, 4)
        self.assertFalse(
            resolve_jason_bright_dies(
                controller="p1",
                creature_controller="p1",
                subtypes=("Zombie",),
                current_power=4,
                base_power=base,
            ).triggered
        )
        # Base 0 with non-CDA bonus -> triggers when current_power != 0
        res = resolve_jason_bright_dies(
            controller="p1",
            creature_controller="p1",
            subtypes=("Mutant",),
            current_power=2,
            base_power=effective_base_power(printed_power=0),
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.cards_drawn, 1)


if __name__ == "__main__":
    unittest.main()
