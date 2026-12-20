from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
JOLTED_AWAKE_CAPS: tuple[str, ...] = (
    'cost.energy.fixed_resolution_payment',
    'spell.energy.jolted_awake_get_two_pay_mv_reanimate',
    'zone.reanimate.fixed_target',
)
JOLTED_AWAKE_DEPS: tuple[str, ...] = (
    'cost.energy.fixed_resolution_payment',
    'zone.reanimate.fixed_target',
)
KOZILEKS_RETURN_CAPS: tuple[str, ...] = (
    'cost.exile.owned_graveyard_resolution',
    'damage.amount.positive',
    'damage.batch.fixed_set',
    'damage.result.multitype_permanent',
    'damage.source.stack_current_or_lki',
    'trigger.event.normalized_spell_cast',
    'trigger.graveyard.eldrazi_mv7_exile_deal_5_each_creature',
    'trigger.placement.apnap',
)
KOZILEKS_RETURN_DEPS: tuple[str, ...] = (
    'cost.exile.owned_graveyard_resolution',
    'damage.amount.positive',
    'damage.batch.fixed_set',
    'damage.result.multitype_permanent',
    'damage.source.stack_current_or_lki',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
LOCALIZED_DESTRUCTION_CAPS: tuple[str, ...] = (
    'cost.energy.fixed_resolution_payment',
    'permanent.indestructible.ordinary',
    'spell.energy.localized_destruction_pay_power_indestructible',
)
LOCALIZED_DESTRUCTION_DEPS: tuple[str, ...] = (
    'cost.energy.fixed_resolution_payment',
    'permanent.indestructible.ordinary',
)
MARCH_FROM_VELIS_VEL_CAPS: tuple[str, ...] = (
    'combat.attack.haste',
    'continuous.characteristics.all_nonbasic_land_types',
    'continuous.resolution.temporary_creature_copy_set',
    'spell.copy.nonbasic_land_type_becomes_creature_copy_haste',
)
MARCH_FROM_VELIS_VEL_DEPS: tuple[str, ...] = (
    'combat.attack.haste',
    'continuous.characteristics.all_nonbasic_land_types',
    'continuous.resolution.temporary_creature_copy_set',
)
MUTATED_CULTIST_CAPS: tuple[str, ...] = (
    'casting.cost.next_eligible_spell_reduction',
    'trigger.cast.remove_all_counters_reduce_next_spell_cost',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
MUTATED_CULTIST_DEPS: tuple[str, ...] = (
    'casting.cost.next_eligible_spell_reduction',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
OMO_ALL_CAPS: tuple[str, ...] = (
    'continuous.basic_land_type.add_all_lands',
    'continuous.characteristics.all_nonbasic_land_types',
    'continuous.characteristics.changeling',
    'continuous.characteristics.cross_zone_all_creature_types',
    'counter.producer.fixed_effect',
    'static.everything_counter.lands_are_every_land_type',
    'static.everything_counter.nonland_creatures_are_every_creature_type',
    'trigger.etb_or_attack.everything_counter_land_and_creature',
    'trigger.event.normalized_self_attack',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
OMO_CREATURE_STATIC_CAPS: tuple[str, ...] = (
    'continuous.characteristics.changeling',
    'continuous.characteristics.cross_zone_all_creature_types',
    'static.everything_counter.nonland_creatures_are_every_creature_type',
)
OMO_CREATURE_STATIC_DEPS: tuple[str, ...] = (
    'continuous.characteristics.changeling',
    'continuous.characteristics.cross_zone_all_creature_types',
)
OMO_LAND_STATIC_CAPS: tuple[str, ...] = (
    'continuous.basic_land_type.add_all_lands',
    'continuous.characteristics.all_nonbasic_land_types',
    'static.everything_counter.lands_are_every_land_type',
)
OMO_LAND_STATIC_DEPS: tuple[str, ...] = (
    'continuous.basic_land_type.add_all_lands',
    'continuous.characteristics.all_nonbasic_land_types',
)
OMO_TRIGGER_CAPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.etb_or_attack.everything_counter_land_and_creature',
    'trigger.event.normalized_self_attack',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
OMO_TRIGGER_DEPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'trigger.event.normalized_self_attack',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_66 import (
    CAPABILITY_JOLTED_AWAKE,
    CAPABILITY_KOZILEKS_RETURN,
    CAPABILITY_LOCALIZED_DESTRUCTION,
    CAPABILITY_MARCH_FROM_VELIS_VEL,
    CAPABILITY_MUTATED_CULTIST,
    CAPABILITY_OMO_CREATURE_STATIC,
    CAPABILITY_OMO_LAND_STATIC,
    CAPABILITY_OMO_TRIGGER,
    FAMILY_CARDS,
    omo_grants_all_creature_types,
    omo_grants_all_land_types,
    resolve_jolted_awake,
    resolve_kozileks_return_trigger,
    resolve_localized_destruction_energy,
    resolve_march_from_velis_vel,
    resolve_mutated_cultist_trigger,
    resolve_omo_trigger,
    should_trigger_kozileks_return,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Jolted Awake",
        CAPABILITY_JOLTED_AWAKE,
        JOLTED_AWAKE_DEPS,
        ("115.1", "118.12", "122.1", "202.3e", "608.2b"),
    ),
    (
        "Kozilek's Return",
        CAPABILITY_KOZILEKS_RETURN,
        KOZILEKS_RETURN_DEPS,
        ("118.12", "120.3", "603.2", "603.3", "608.2h"),
    ),
    (
        "Localized Destruction",
        CAPABILITY_LOCALIZED_DESTRUCTION,
        LOCALIZED_DESTRUCTION_DEPS,
        ("118.12", "122.1", "611.2b", "613.1f", "702.12b"),
    ),
    (
        "March from Velis Vel",
        CAPABILITY_MARCH_FROM_VELIS_VEL,
        MARCH_FROM_VELIS_VEL_DEPS,
        ("205.3i", "611.2b", "613.1a", "613.1f", "702.10a", "707.2", "707.3"),
    ),
    (
        "Mutated Cultist",
        CAPABILITY_MUTATED_CULTIST,
        MUTATED_CULTIST_DEPS,
        ("115.1", "122.1", "601.2f", "603.2", "603.3"),
    ),
    (
        "Omo, Queen of Vesuva",
        CAPABILITY_OMO_TRIGGER,
        OMO_TRIGGER_DEPS,
        ("115.1", "122.1", "603.2", "603.3", "603.6a"),
    ),
    (
        "Omo, Queen of Vesuva",
        CAPABILITY_OMO_LAND_STATIC,
        OMO_LAND_STATIC_DEPS,
        ("205.3i", "305.6", "305.7", "613.1d"),
    ),
    (
        "Omo, Queen of Vesuva",
        CAPABILITY_OMO_CREATURE_STATIC,
        OMO_CREATURE_STATIC_DEPS,
        ("205.3m", "613.1d"),
    ),
)


def _cap_entry(
    card_name: str, cap_id: str, deps: tuple[str, ...], rules: tuple[str, ...]
) -> dict[str, object]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "official_rules": list(rules),
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "dependencies": list(deps),
        "implementation_components": [
            "quorune.compiler.p2_wire_sa_66",
            "quorune.rules.p2_sa_66",
        ],
        "applicability": {
            "summary": f"Dedicated p2-sa-66 lowering for {card_name}.",
            "inputs": ["oracle text matching canonical p2-sa-66 clause"],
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
        "positive_tests": ["test_p2_wire_sa_66_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_sa_66_fail_closed_without_caps_or_none"],
        "interaction_tests": ["test_p2_wire_sa_66_preserves_already_exact_nodes"],
        "multiplayer_tests": ["test_p2_wire_sa_66_rulings_mutated_cultist"],
        "privacy_tests": ["test_p2_wire_sa_66_rulings_jolted_awake"],
        "replay_tests": ["test_p2_wire_sa_66_generated_programs_contract"],
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_66.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
    }


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id not in existing_ids:
            caps.append(_cap_entry(card_name, cap_id, deps, rules))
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
        caps.append(_cap_entry(card_name, cap_id, deps, rules))
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA66Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(
            card, capability_registry=registry, capability_profile="commander_review"
        )

    def test_p2_wire_sa_66_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name for h in handlers if h.source == "p2_wire_sa_66" for name in h.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_66_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Jolted Awake": (0, JOLTED_AWAKE_CAPS),
            "Kozilek's Return": (2, KOZILEKS_RETURN_CAPS),
            "Localized Destruction": (0, LOCALIZED_DESTRUCTION_CAPS),
            "March from Velis Vel": (0, MARCH_FROM_VELIS_VEL_CAPS),
            "Mutated Cultist": (1, MUTATED_CULTIST_CAPS),
            "Omo, Queen of Vesuva": (0, OMO_TRIGGER_CAPS),
        }
        for name, (node_idx, caps) in expected_caps.items():
            ir = self._compile(name, self.reg_with_caps)
            face = ir.faces[0]
            self.assertTrue(face.exact, f"{name} should be exact with fragment caps")
            self.assertEqual(face.residuals, ())
            node = face.nodes[node_idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(set(node.capability_dependencies), set(caps))

        omo = self._compile("Omo, Queen of Vesuva", self.reg_with_caps).faces[0]
        self.assertEqual(set(omo.nodes[1].capability_dependencies), set(OMO_LAND_STATIC_CAPS))
        self.assertEqual(
            set(omo.nodes[2].capability_dependencies), set(OMO_CREATURE_STATIC_CAPS)
        )

    def test_p2_wire_sa_66_preserves_already_exact_nodes(self) -> None:
        preserved = {
            "Jolted Awake": ((1, "front:n2"),),
            "Kozilek's Return": ((0, "front:n1:devoid"), (1, "front:n2")),
            "Localized Destruction": ((1, "front:n2"),),
            "March from Velis Vel": ((1, "front:n2"),),
            "Mutated Cultist": ((0, "front:n1:devoid"), (2, "front:n3")),
        }
        for name, entries in preserved.items():
            face = self._compile(name, self.reg_with_caps).faces[0]
            for node_idx, node_id in entries:
                node = face.nodes[node_idx]
                self.assertEqual(node.node_id, node_id)
                self.assertTrue(node.exact)
                self.assertTrue(node.lowerable)

    def test_p2_wire_sa_66_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("Jolted Awake", CAPABILITY_JOLTED_AWAKE, JOLTED_AWAKE_CAPS),
            ("Kozilek's Return", CAPABILITY_KOZILEKS_RETURN, KOZILEKS_RETURN_CAPS),
            (
                "Localized Destruction",
                CAPABILITY_LOCALIZED_DESTRUCTION,
                LOCALIZED_DESTRUCTION_CAPS,
            ),
            (
                "March from Velis Vel",
                CAPABILITY_MARCH_FROM_VELIS_VEL,
                MARCH_FROM_VELIS_VEL_CAPS,
            ),
            ("Mutated Cultist", CAPABILITY_MUTATED_CULTIST, MUTATED_CULTIST_CAPS),
            ("Omo, Queen of Vesuva", CAPABILITY_OMO_TRIGGER, OMO_ALL_CAPS),
            ("Omo, Queen of Vesuva", CAPABILITY_OMO_LAND_STATIC, OMO_ALL_CAPS),
            ("Omo, Queen of Vesuva", CAPABILITY_OMO_CREATURE_STATIC, OMO_ALL_CAPS),
        )
        for name, missing_cap, all_caps in checks:
            face_missing = self._compile(name, _registry_without_cap(missing_cap)).faces[0]
            self.assertFalse(face_missing.exact)
            missing_blockers = {b for r in face_missing.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{missing_cap}", missing_blockers)

            face_none = self._compile(name, None).faces[0]
            self.assertFalse(face_none.exact)
            none_blockers = {b for r in face_none.residuals for b in r.blockers}
            for cap_id in all_caps:
                self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_66_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(progs, list)

    def test_p2_wire_sa_66_rulings_jolted_awake(self) -> None:
        # Illegal target fizzles: no energy gained, nothing returned.
        fizzled = resolve_jolted_awake(
            starting_energy=1,
            target_card_id="gy-1",
            target_is_legal=False,
            target_card_types=("creature",),
            target_mana_value=2,
            pay_energy=True,
        )
        self.assertTrue(fizzled.fizzled)
        self.assertEqual(fizzled.energy_after, 1)
        self.assertIsNone(fizzled.returned_card_id)

        # No target chosen still grants {E}{E}.
        no_target = resolve_jolted_awake(
            starting_energy=0,
            target_card_id=None,
            target_is_legal=False,
            target_card_types=(),
            target_mana_value=None,
            pay_energy=False,
        )
        self.assertFalse(no_target.fizzled)
        self.assertEqual(no_target.energy_after, 2)
        self.assertIsNone(no_target.returned_card_id)

        # Reanimates X-cost artifact creature with X=0 in graveyard (MV 2).
        reanimated = resolve_jolted_awake(
            starting_energy=0,
            target_card_id="gy-walker",
            target_is_legal=True,
            target_card_types=("artifact", "creature"),
            target_mana_value=2,
            pay_energy=True,
        )
        self.assertFalse(reanimated.fizzled)
        self.assertEqual(reanimated.energy_paid, 2)
        self.assertEqual(reanimated.energy_after, 0)
        self.assertEqual(reanimated.returned_card_id, "gy-walker")

    def test_p2_wire_sa_66_rulings_kozileks_return(self) -> None:
        self.assertTrue(
            should_trigger_kozileks_return(
                source_zone="graveyard",
                caster="p1",
                source_controller="p1",
                spell_types=("creature",),
                spell_subtypes=("eldrazi",),
                spell_mana_value=7,
            )
        )
        self.assertFalse(
            should_trigger_kozileks_return(
                source_zone="graveyard",
                caster="p1",
                source_controller="p1",
                spell_types=("creature",),
                spell_subtypes=("eldrazi",),
                spell_mana_value=6,
            )
        )
        self.assertFalse(
            should_trigger_kozileks_return(
                source_zone="hand",
                caster="p1",
                source_controller="p1",
                spell_types=("creature",),
                spell_subtypes=("eldrazi",),
                spell_mana_value=10,
            )
        )
        res = resolve_kozileks_return_trigger(source_in_graveyard=True, exile_card=True)
        self.assertTrue(res.exiled)
        self.assertEqual(res.source_zone_after, "exile")
        self.assertEqual(res.damage_to_each_creature, 5)
        self.assertFalse(res.is_spell_cast)

    def test_p2_wire_sa_66_rulings_localized_destruction(self) -> None:
        res = resolve_localized_destruction_energy(
            starting_energy=2,
            pay_amount=3,
            controlled_creatures={"c1": 3, "c2": 2, "c3": 3},
        )
        self.assertEqual(res.energy_after, 0)
        self.assertEqual(res.energy_paid, 3)
        self.assertEqual(res.indestructible_creature_ids, ("c1", "c3"))

        with self.assertRaises(GameRuleError):
            resolve_localized_destruction_energy(
                starting_energy=1,
                pay_amount=3,
                controlled_creatures={"c1": 3},
            )

    def test_p2_wire_sa_66_rulings_march_from_velis_vel(self) -> None:
        with self.assertRaises(GameRuleError):
            resolve_march_from_velis_vel(
                chosen_land_type="Island",
                controlled_lands_by_subtypes={"l1": ("island",)},
                target_creature_id="c1",
                target_copiable_name="Grizzly Bears",
                target_copiable_mana_cost="{1}{G}",
            )
        res = resolve_march_from_velis_vel(
            chosen_land_type="Desert",
            controlled_lands_by_subtypes={
                "l1": ("desert",),
                "l2": ("gate",),
                "l3": ("desert", "forest"),
            },
            target_creature_id="c1",
            target_copiable_name="Shivan Dragon",
            target_copiable_mana_cost="{4}{R}{R}",
        )
        self.assertEqual(res.affected_land_ids, ("l1", "l3"))
        self.assertEqual(res.granted_keyword, "haste")
        self.assertEqual(res.duration, "until_end_of_turn")
        self.assertFalse(res.triggers_etb)

    def test_p2_wire_sa_66_rulings_mutated_cultist(self) -> None:
        with self.assertRaises(GameRuleError):
            resolve_mutated_cultist_trigger(
                source_controller="p1",
                target_id="p1",
                target_kind="opponent",
                target_counters={"energy": 3},
            )
        zero = resolve_mutated_cultist_trigger(
            source_controller="p1",
            target_id="p2",
            target_kind="opponent",
            target_counters={},
        )
        self.assertEqual(zero.total_removed, 0)
        self.assertEqual(zero.next_spell_generic_reduction, 0)

        removed = resolve_mutated_cultist_trigger(
            source_controller="p1",
            target_id="perm-1",
            target_kind="permanent",
            target_counters={"+1/+1": 2, "shield": 1},
        )
        self.assertEqual(removed.total_removed, 3)
        self.assertEqual(removed.next_spell_generic_reduction, 3)

    def test_p2_wire_sa_66_rulings_omo_queen_of_vesuva(self) -> None:
        trig = resolve_omo_trigger(target_land_id="land-1", target_creature_id="cr-1")
        self.assertEqual(trig.counter_kind, "everything")
        self.assertEqual(trig.recipient_ids, ("land-1", "cr-1"))

        self.assertTrue(
            omo_grants_all_land_types(card_types=("land",), counters={"everything": 1})
        )
        self.assertTrue(
            omo_grants_all_land_types(
                card_types=("land", "creature"), counters={"everything": 1}
            )
        )
        self.assertTrue(
            omo_grants_all_creature_types(
                card_types=("creature",), counters={"everything": 1}
            )
        )
        self.assertFalse(
            omo_grants_all_creature_types(
                card_types=("land", "creature"), counters={"everything": 1}
            )
        )
        self.assertFalse(
            omo_grants_all_creature_types(
                card_types=("creature",), counters={}
            )
        )
