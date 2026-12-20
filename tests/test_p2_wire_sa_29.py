from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.p2_wire_sa_29 import (
    TYPHOID_MARY_CAPS,
    TYPHOID_MARY_DEPS,
    VISION_CAPS,
    VISION_DEPS,
)
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
SPEAR_CAPS: tuple[str, ...] = (
    'monarch.become_controller',
    'permanent.destroy.effect',
    'trigger.equipment.monarch_etb_and_attack_destroy',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
SPEAR_DEPS: tuple[str, ...] = (
    'monarch.become_controller',
    'permanent.destroy.effect',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
TRI_SENTINEL_CAPS: tuple[str, ...] = (
    'damage.amount.positive',
    'trigger.etb.each_opponent_up_to_one_creature_damage',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
TRI_SENTINEL_DEPS: tuple[str, ...] = (
    'damage.amount.positive',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
ULTIMATE_NULLIFICATION_CAPS: tuple[str, ...] = (
    'card.exile.public_graveyard',
    'casting.additional_cost.announced_creature_sacrifice',
    'permanent.exile.effect',
    'spell.additional_cost.legendary_sacrifice_exile_creatures_graveyards_bottom',
    'zone.change.destination_replacement',
)
ULTIMATE_NULLIFICATION_DEPS: tuple[str, ...] = (
    'card.exile.public_graveyard',
    'casting.additional_cost.announced_creature_sacrifice',
    'permanent.exile.effect',
    'zone.change.destination_replacement',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_29 import (
    ALREADY_EXACT_CARDS,
    CAPABILITY_SPEAR_OF_BASHENGA,
    CAPABILITY_TRI_SENTINEL,
    CAPABILITY_TYPHOID_MARY,
    CAPABILITY_ULTIMATE_NULLIFICATION,
    CAPABILITY_VISION_SYNTHEZOID_AVENGER,
    FAMILY_CARDS,
    resolve_spear_of_bashenga_attack,
    resolve_tri_sentinel_etb,
    resolve_typhoid_mary_attack,
    resolve_ultimate_nullification,
    resolve_vision_spell_cast_trigger,
    spear_of_bashenga_etb,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "The Spear of Bashenga",
        CAPABILITY_SPEAR_OF_BASHENGA,
        SPEAR_DEPS,
        SPEAR_CAPS,
        ("301.5", "508.1", "603.2", "603.4", "701.7", "724.1", "724.2", "724.3", "724.4"),
    ),
    (
        "Tri-Sentinel, Act of Vengeance",
        CAPABILITY_TRI_SENTINEL,
        TRI_SENTINEL_DEPS,
        TRI_SENTINEL_CAPS,
        ("115.1a", "120.3", "603.2", "603.3", "608.2b", "702.84"),
    ),
    (
        "Typhoid Mary, Fractured",
        CAPABILITY_TYPHOID_MARY,
        TYPHOID_MARY_DEPS,
        TYPHOID_MARY_CAPS,
        ("119.3", "121.1", "508.1", "603.2", "603.3", "700.2", "700.2a"),
    ),
    (
        "Ultimate Nullification",
        CAPABILITY_ULTIMATE_NULLIFICATION,
        ULTIMATE_NULLIFICATION_DEPS,
        ULTIMATE_NULLIFICATION_CAPS,
        ("118.8", "601.2b", "601.2h", "608.2", "608.2c", "608.2n", "701.10", "701.17"),
    ),
    (
        "Vision, Synthezoid Avenger",
        CAPABILITY_VISION_SYNTHEZOID_AVENGER,
        VISION_DEPS,
        VISION_CAPS,
        ("122.1a", "603.2", "603.4", "700.2", "700.2a", "702.26", "702.26a", "702.26b"),
    ),
)


def _registry_with_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, _, official_rules in _WIRED_CAP_SPECS:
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
                    "quorune.compiler.p2_wire_sa_29",
                    "quorune.rules.p2_sa_29",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-29 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-29 clause"],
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
                "positive_tests": ["test_p2_wire_sa_29_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_29_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_29_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_29_ruling_tri_sentinel_each_opponent"],
                "privacy_tests": ["test_p2_wire_sa_29_ruling_typhoid_mary_random_or_choose"],
                "replay_tests": ["test_p2_wire_sa_29_ruling_ultimate_nullification_owner_bottom"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_29.",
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


class P2WireSa29CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_29_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_29"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for card_name in ALREADY_EXACT_CARDS:
            self.assertNotIn(card_name, claimed)

    def test_p2_wire_sa_29_all_cards_exact_with_caps(self) -> None:
        for card_name in (*FAMILY_CARDS, *ALREADY_EXACT_CARDS):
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

    def test_p2_wire_sa_29_preserves_already_exact_nodes(self) -> None:
        spear_ir = compile_oracle_card(
            self.db.lookup("The Spear of Bashenga"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertFalse(spear_ir.faces[0].nodes[0].lowerable)
        self.assertEqual(spear_ir.faces[0].nodes[1].template_id, "continuous-attached-fixed-characteristics-v1")
        self.assertTrue(spear_ir.faces[0].nodes[1].lowerable)
        self.assertFalse(spear_ir.faces[0].nodes[2].lowerable)
        self.assertEqual(spear_ir.faces[0].nodes[3].template_id, "printed-keyword-list-v1")
        self.assertTrue(spear_ir.faces[0].nodes[3].lowerable)

        tri_ir = compile_oracle_card(
            self.db.lookup("Tri-Sentinel, Act of Vengeance"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(tri_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(tri_ir.faces[0].nodes[0].lowerable)
        self.assertFalse(tri_ir.faces[0].nodes[1].lowerable)
        self.assertEqual(tri_ir.faces[0].nodes[2].template_id, "ordinary-fixed-mana-unearth-v1")
        self.assertTrue(tri_ir.faces[0].nodes[2].lowerable)

        vision_ir = compile_oracle_card(
            self.db.lookup("Vision, Synthezoid Avenger"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(vision_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(vision_ir.faces[0].nodes[0].lowerable)
        self.assertFalse(vision_ir.faces[0].nodes[1].lowerable)

    def test_p2_wire_sa_29_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _, _, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireSa29RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_29_ruling_spear_monarch_and_destroy(self) -> None:
        etb_new = spear_of_bashenga_etb(controller_seat="p1", current_monarch=None)
        self.assertTrue(etb_new.triggered)
        self.assertEqual(etb_new.new_monarch, "p1")

        etb_existing = spear_of_bashenga_etb(controller_seat="p1", current_monarch="p2")
        self.assertFalse(etb_existing.triggered)
        self.assertEqual(etb_existing.new_monarch, "p2")

        res = resolve_spear_of_bashenga_attack(
            is_equipped=True,
            defending_player="p2",
            current_monarch="p2",
            target={"id": "art1", "controller": "p2", "tapped": True, "type_line": "Artifact"},
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.destroyed_id, "art1")

        ind = resolve_spear_of_bashenga_attack(
            is_equipped=True,
            defending_player="p2",
            current_monarch="p2",
            target={"id": "art2", "controller": "p2", "tapped": True, "type_line": "Artifact", "keywords": ("Indestructible",)},
        )
        self.assertTrue(ind.indestructible_survived)
        self.assertIsNone(ind.destroyed_id)

        with self.assertRaises(GameRuleError):
            resolve_spear_of_bashenga_attack(
                is_equipped=True,
                defending_player="p2",
                current_monarch="p2",
                target={"id": "land1", "controller": "p2", "tapped": True, "type_line": "Land"},
            )

    def test_p2_wire_sa_29_ruling_tri_sentinel_each_opponent(self) -> None:
        res = resolve_tri_sentinel_etb(
            source_id="tri1",
            opponents=("p2", "p3", "p4"),
            targets_by_opponent={
                "p2": [{"id": "c2", "controller": "p2", "type_line": "Creature — Bear"}],
                "p3": [],
                "p4": [{"id": "c4", "controller": "p4", "type_line": "Creature — Elf"}],
            },
            legal_ids_on_resolution={"c2"},
        )
        self.assertEqual(res.damage_events, (("tri1", "c2", 3),))
        self.assertEqual(res.skipped_illegal_targets, ("c4",))

        with self.assertRaises(GameRuleError):
            resolve_tri_sentinel_etb(
                source_id="tri1",
                opponents=("p2",),
                targets_by_opponent={
                    "p2": [
                        {"id": "a", "controller": "p2", "type_line": "Creature"},
                        {"id": "b", "controller": "p2", "type_line": "Creature"},
                    ]
                },
            )

    def test_p2_wire_sa_29_ruling_typhoid_mary_random_or_choose(self) -> None:
        rand_res = resolve_typhoid_mary_attack(
            discarded_card_this_turn=False,
            opponent_seats=("p2", "p3"),
            rng_seed=42,
        )
        self.assertTrue(rand_res.chosen_at_random)
        self.assertIn(rand_res.mode, ("mary", "typhoid_mary", "bloody_mary"))

        with self.assertRaises(GameRuleError):
            resolve_typhoid_mary_attack(
                discarded_card_this_turn=False,
                opponent_seats=("p2",),
                chosen_mode="mary",
            )

        chosen = resolve_typhoid_mary_attack(
            discarded_card_this_turn=True,
            opponent_seats=("p2", "p3"),
            chosen_mode="bloody_mary",
        )
        self.assertFalse(chosen.chosen_at_random)
        self.assertEqual(chosen.opponent_life_loss, {"p2": 2, "p3": 2})
        self.assertEqual(chosen.controller_life_gain, 2)

    def test_p2_wire_sa_29_ruling_ultimate_nullification_owner_bottom(self) -> None:
        res = resolve_ultimate_nullification(
            spell_id="null1",
            spell_owner="p1",
            caster_seat="p2",
            sacrificed={"id": "leg1", "controller": "p2", "type_line": "Legendary Creature — Hero"},
            battlefield_permanents=[
                {"id": "leg1", "controller": "p2", "type_line": "Legendary Creature — Hero"},
                {"id": "c1", "controller": "p1", "type_line": "Creature — Goblin"},
                {"id": "art1", "controller": "p2", "type_line": "Artifact"},
            ],
            graveyards_by_seat={"p1": [{"id": "g1"}], "p2": [{"id": "g2"}]},
            seat_order=("p1", "p2"),
        )
        self.assertEqual(res.sacrificed_id, "leg1")
        self.assertEqual(res.exiled_creature_ids, ("c1",))
        self.assertEqual(res.exiled_graveyard_card_ids, ("g1", "g2"))
        self.assertEqual(res.owner_library_bottom_id, "null1")
        self.assertEqual(res.destination_owner, "p1")

        with self.assertRaises(GameRuleError):
            resolve_ultimate_nullification(
                spell_id="null1",
                spell_owner="p1",
                caster_seat="p2",
                sacrificed={"id": "c1", "controller": "p2", "type_line": "Creature — Bear"},
                battlefield_permanents=[],
                graveyards_by_seat={},
            )

    def test_p2_wire_sa_29_ruling_vision_intervening_if_and_phase_out(self) -> None:
        same_turn = resolve_vision_spell_cast_trigger(
            vision_id="vis1",
            vision_controller="p1",
            caster_seat="p2",
            active_turn_seat="p2",
            chosen_mode="plus_one_counter",
        )
        self.assertFalse(same_turn.triggered)

        off_turn_phase = resolve_vision_spell_cast_trigger(
            vision_id="vis1",
            vision_controller="p1",
            caster_seat="p2",
            active_turn_seat="p3",
            chosen_mode="phase_out",
            attached_ids=("eq1",),
        )
        self.assertTrue(off_turn_phase.triggered)
        self.assertEqual(off_turn_phase.phased_out_ids, ("vis1", "eq1"))
        self.assertEqual(off_turn_phase.phases_in_on_turn_of, "p1")

        off_turn_counter = resolve_vision_spell_cast_trigger(
            vision_id="vis1",
            vision_controller="p1",
            caster_seat="p2",
            active_turn_seat="p3",
            chosen_mode="plus_one_counter",
        )
        self.assertTrue(off_turn_counter.triggered)
        self.assertEqual(off_turn_counter.plus_one_counters_added, 1)


if __name__ == "__main__":
    unittest.main()
