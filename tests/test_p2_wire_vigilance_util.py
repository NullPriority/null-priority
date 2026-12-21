from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers

ADARKAR_DELAYED_RETURN_CAPABILITY = "activation.vigilance.adarkar_delayed_dies_return"
AMBASSADOR_PARLEY_CAPABILITY = "trigger.vigilance.parley_beginning_combat_counters"
KIMAHRI_RONSO_RAGE_CAPABILITY = "trigger.vigilance.ronso_rage_counter_tap_copy"
RIDERS_PROTECTION_CAPABILITY = "static.vigilance.riders_human_protection_chosen_type"
TARIEL_REANIMATE_CAPABILITY = "activation.vigilance.tariel_random_opponent_graveyard_reanimate"
YENNETT_ATTACK_TRIGGER_CAPABILITY = "trigger.vigilance.yennett_attack_reveal_odd_free_cast_or_draw"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_vigilance_util import (
    P2VigilanceError,
    RidersOfGavonyProtection,
    VIGILANCE_FAMILY_CARDS,
    can_block_with_riders_protection,
    can_target_with_riders_protection,
    create_adarkar_delayed_return,
    is_valid_creature_type,
    prevents_damage_with_riders_protection,
    resolve_adarkar_death_event,
    resolve_parley_combat_trigger,
    resolve_ronso_rage_trigger,
    resolve_tariel_ability,
    resolve_yennett_attack_trigger,
    vigilance_can_attack_and_activate_tap,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Adarkar Valkyrie",
        ADARKAR_DELAYED_RETURN_CAPABILITY,
        (
            "combat.attack.vigilance",
            "combat.block.flying",
            "trigger.delayed.fixed_object_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ),
    ),
    (
        "Ambassador K'Ehleyr",
        AMBASSADOR_PARLEY_CAPABILITY,
        (
            "combat.attack.vigilance",
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        ),
    ),
    (
        "Kimahri, Valiant Guardian",
        KIMAHRI_RONSO_RAGE_CAPABILITY,
        (
            "combat.attack.vigilance",
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
        ),
    ),
    (
        "Riders of Gavony",
        RIDERS_PROTECTION_CAPABILITY,
        (
            "combat.attack.vigilance",
            "zone.change.destination_replacement",
        ),
    ),
    (
        "Tariel, Reckoner of Souls",
        TARIEL_REANIMATE_CAPABILITY,
        (
            "combat.attack.vigilance",
            "combat.block.flying",
            "zone.change.destination_replacement",
        ),
    ),
    (
        "Yennett, Cryptic Sovereign",
        YENNETT_ATTACK_TRIGGER_CAPABILITY,
        (
            "combat.attack.vigilance",
            "combat.block.flying",
            "combat.block.menace",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        ),
    ),
)

_EXPECTED_ORACLE_IDS: dict[str, str] = {
    "Adarkar Valkyrie": "2932baae-bdf1-455a-9ac4-23ba1f83e7e1",
    "Ambassador K'Ehleyr": "ce60a1a4-1e53-4985-a54f-3627dd35c5f2",
    "Kimahri, Valiant Guardian": "6d42e81a-84d3-4c90-9c69-c0d562c66cac",
    "Riders of Gavony": "60dabe9e-4872-4aec-9e8e-35358b3b7dd5",
    "Tariel, Reckoner of Souls": "9c00b503-ae5e-4ce3-ad6a-92b541b2e3cd",
    "Yennett, Cryptic Sovereign": "4eec6838-3565-407f-8941-ce9421402f0b",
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
                "official_rules": ["602.2", "603.2", "702.20b"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_vigilance_util",
                    "quorune.rules.p2_vigilance_util",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-vigilance lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-vigilance clause"],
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
                "positive_tests": ["test_p2_wire_vigilance_util_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_vigilance_util_fail_closed_without_caps_or_none"],
                "interaction_tests": [
                    "test_p2_wire_vigilance_util_preserves_already_exact_nodes_and_marks_wired_non_lowerable"
                ],
                "multiplayer_tests": ["test_p2_wire_vigilance_util_all_cards_exact_with_caps"],
                "privacy_tests": ["test_p2_wire_vigilance_util_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_vigilance_util_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_vigilance_util.",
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


class P2WireVigilanceUtilCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_vigilance_util_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_vigilance_util"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(VIGILANCE_FAMILY_CARDS))

    def test_p2_wire_vigilance_util_all_cards_exact_with_caps(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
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
                for program in programs:
                    self.assertTrue(program.key)
                    self.assertEqual(program.oracle_id, _EXPECTED_ORACLE_IDS[card_name])
                    self.assertTrue(program.active_zone)
                    self.assertTrue(program.event)
                wired_nodes = [
                    node for face in ir.faces for node in face.nodes if cap_id in node.capability_dependencies
                ]
                self.assertEqual(len(wired_nodes), 1)
                wired = wired_nodes[0]
                self.assertTrue(wired.exact)
                if cap_id == AMBASSADOR_PARLEY_CAPABILITY:
                    self.assertTrue(any(cap_id in program.capability_dependencies for program in programs))
                else:
                    self.assertFalse(wired.lowerable)
                self.assertEqual(
                    wired.capability_dependencies,
                    tuple(sorted(wired.capability_dependencies)),
                )

    def test_p2_wire_vigilance_util_preserves_already_exact_nodes_and_marks_wired_non_lowerable(self) -> None:
        for card_name in VIGILANCE_FAMILY_CARDS:
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                nodes = ir.faces[0].nodes
                self.assertEqual(nodes[0].template_id, "printed-keyword-list-v1")
                self.assertTrue(nodes[0].exact)
                self.assertTrue(nodes[0].lowerable)
                if card_name == "Riders of Gavony":
                    self.assertEqual(len(nodes), 3)
                    self.assertEqual(nodes[1].template_id, "intrinsic-entry-designation-v1")
                    self.assertTrue(nodes[1].exact)
                    self.assertTrue(nodes[1].lowerable)
                    self.assertFalse(nodes[2].lowerable)
                else:
                    self.assertEqual(len(nodes), 2)
                    self.assertEqual(nodes[1].lowerable, card_name == "Ambassador K'Ehleyr")

    def test_p2_wire_vigilance_util_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, mode="reg_without_cap"):
                reg_missing = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                all_blockers = {
                    b for r in ir.material_residuals for b in r.blockers
                }
                self.assertTrue(
                    any(cap_id in b for b in all_blockers),
                    f"expected blocker mentioning {cap_id!r}, got {all_blockers!r}",
                )
            with self.subTest(card=card_name, mode="registry_none"):
                ir_none = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)


class P2WireVigilanceUtilRuntimeTests(unittest.TestCase):
    def test_p2_wire_vigilance_util_vigilance_attack_and_tap(self) -> None:
        self.assertTrue(
            vigilance_can_attack_and_activate_tap(["Flying", "Vigilance"], tapped=False)
        )
        self.assertFalse(
            vigilance_can_attack_and_activate_tap(["Flying", "Vigilance"], tapped=True)
        )
        self.assertFalse(
            vigilance_can_attack_and_activate_tap(
                ["Flying", "Vigilance"], tapped=False, summoning_sick=True
            )
        )

    def test_p2_wire_vigilance_util_adarkar_delayed_return_rulings(self) -> None:
        # 2006-07-15: Token creature can be targeted but is not returned to battlefield.
        token_rec = create_adarkar_delayed_return(
            controller="p1",
            source_id="valk",
            target_object_id="tok1",
            target_logical_object_id="log-tok1",
            target_zone="battlefield",
            target_types="Creature — Spirit",
            target_is_token=True,
            turn_number=3,
        )
        updated, action = resolve_adarkar_death_event(
            token_rec,
            event_turn=3,
            died_logical_object_id="log-tok1",
            to_zone="graveyard",
        )
        self.assertTrue(updated.consumed)
        self.assertIsNone(action)

        # Nontoken creature dies this turn -> returns under controller.
        card_rec = create_adarkar_delayed_return(
            controller="p1",
            source_id="valk",
            target_object_id="bear",
            target_logical_object_id="log-bear",
            target_zone="battlefield",
            target_types="Creature — Bear",
            target_is_token=False,
            turn_number=3,
        )
        updated_card, action_card = resolve_adarkar_death_event(
            card_rec,
            event_turn=3,
            died_logical_object_id="log-bear",
            to_zone="graveyard",
        )
        self.assertTrue(updated_card.consumed)
        assert action_card is not None
        self.assertEqual(action_card["op"], "return_to_battlefield")
        self.assertEqual(action_card["controller"], "p1")

    def test_p2_wire_vigilance_util_ambassador_parley_ruling(self) -> None:
        res = resolve_parley_combat_trigger(
            controller="p1",
            source_id="amb",
            active_seats=("p1", "p2", "p3"),
            top_cards_by_player={
                "p1": {"card_id": "c1", "type_line": "Instant"},
                "p2": {"card_id": "c2", "type_line": "Basic Land — Plains"},
                "p3": {"card_id": "c3", "type_line": "Creature — Elf"},
            },
        )
        self.assertEqual(res.nonland_count, 2)
        self.assertEqual(res.counters_to_add, 2)
        self.assertTrue(all(entry.drawn for entry in res.reveals))

    def test_p2_wire_vigilance_util_kimahri_ronso_rage_rulings(self) -> None:
        # 2025-06-06: Illegal target on resolution -> fizzles entirely.
        fizzled = resolve_ronso_rage_trigger(
            controller="p1",
            source_on_battlefield=True,
            target_id="opp-c",
            target_controller="p2",
            target_on_battlefield=False,
            target_types="Creature — Hydra",
            target_copiable_values={"mana_cost": "{X}{G}{G}", "mana_value": 2},
            choose_to_copy=True,
        )
        self.assertFalse(fizzled.resolved)
        self.assertEqual(fizzled.counters_added, 0)
        self.assertFalse(fizzled.became_copy)

        # 2025-06-06: {X} in copied creature's mana cost is 0.
        copied = resolve_ronso_rage_trigger(
            controller="p1",
            source_on_battlefield=True,
            target_id="opp-c",
            target_controller="p2",
            target_on_battlefield=True,
            target_types="Creature — Hydra",
            target_copiable_values={
                "mana_cost": "{X}{G}{G}",
                "mana_value": 2,
                "type_line": "Creature — Hydra",
                "colors": ["G"],
                "power": 0,
                "toughness": 0,
                "keywords": ["Trample"],
                "abilities": [],
            },
            choose_to_copy=True,
        )
        self.assertTrue(copied.resolved)
        self.assertEqual(copied.counters_added, 1)
        assert copied.copy_characteristics is not None
        self.assertEqual(copied.copy_characteristics["name"], "Kimahri, Valiant Guardian")
        self.assertEqual(copied.copy_characteristics["x_value"], 0)
        self.assertIn("Vigilance", copied.copy_characteristics["keywords"])

    def test_p2_wire_vigilance_util_riders_of_gavony_ruling(self) -> None:
        # 2012-05-01: Must choose a creature type, not card types like artifact.
        self.assertFalse(is_valid_creature_type("Artifact"))
        self.assertTrue(is_valid_creature_type("Zombie"))
        riders = RidersOfGavonyProtection(
            controller="p1", source_id="riders", chosen_creature_type="Zombie"
        )
        self.assertFalse(
            can_block_with_riders_protection(
                attacker_controller="p1",
                attacker_types="Creature — Human Knight",
                blocker_types="Creature — Zombie",
                riders=riders,
            )
        )
        self.assertTrue(
            prevents_damage_with_riders_protection(
                recipient_controller="p1",
                recipient_types="Creature — Human",
                damage_source_types="Creature — Zombie",
                riders=riders,
            )
        )
        self.assertFalse(
            can_target_with_riders_protection(
                target_controller="p1",
                target_types="Creature — Human",
                source_types="Creature — Zombie",
                riders=riders,
            )
        )
        with self.assertRaises(P2VigilanceError):
            RidersOfGavonyProtection(
                controller="p1", source_id="riders", chosen_creature_type="Artifact"
            )

    def test_p2_wire_vigilance_util_tariel_random_reanimate_rulings(self) -> None:
        # 2011-09-22: Only opponent is targeted; creature chosen randomly on resolution.
        res = resolve_tariel_ability(
            controller="p1",
            target_opponent="p2",
            active_seats=("p1", "p2"),
            graveyard_cards=(
                {"card_id": "land1", "type_line": "Land"},
                {"card_id": "cr1", "type_line": "Creature — Angel"},
                {"card_id": "cr2", "type_line": "Creature — Dragon"},
            ),
            seed=42,
        )
        self.assertTrue(res.put_onto_battlefield)
        self.assertEqual(res.candidate_count, 2)
        self.assertIn(res.chosen_card_id, {"cr1", "cr2"})
        with self.assertRaises(P2VigilanceError):
            resolve_tariel_ability(
                controller="p1",
                target_opponent="p1",
                active_seats=("p1", "p2"),
                graveyard_cards=(),
            )

    def test_p2_wire_vigilance_util_yennett_attack_trigger_rulings(self) -> None:
        # 2018-07-13: Odd nonland may be cast without paying mana cost (X=0, no alt cost).
        cast_res = resolve_yennett_attack_trigger(
            top_card={
                "card_id": "x-spell",
                "mana_value": 1,
                "mana_cost": "{X}{U}",
                "type_line": "Sorcery",
            },
            choose_to_cast=True,
        )
        self.assertTrue(cast_res.eligible_for_free_cast)
        self.assertTrue(cast_res.cast_without_paying)
        self.assertFalse(cast_res.drew_card)
        self.assertEqual(cast_res.x_value, 0)
        self.assertFalse(cast_res.allow_alternative_cost)

        # 2018-07-13: Even mana value draws the revealed card.
        draw_res = resolve_yennett_attack_trigger(
            top_card={
                "card_id": "even-spell",
                "mana_value": 2,
                "mana_cost": "{1}{B}",
                "type_line": "Instant",
            },
            choose_to_cast=True,
        )
        self.assertFalse(draw_res.eligible_for_free_cast)
        self.assertFalse(draw_res.cast_without_paying)
        self.assertTrue(draw_res.drew_card)


if __name__ == "__main__":
    unittest.main()
