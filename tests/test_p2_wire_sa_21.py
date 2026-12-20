from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
FIGHT_FOR_THE_THRONE_CAPABILITY = 'spell.fight.counter_target_delayed_dies_monarch'
FIGHT_FOR_THE_THRONE_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'monarch.become_controller', 'spell.fight.counter_target_delayed_dies_monarch', 'trigger.placement.apnap')
FIRST_FAMILY_CAPABILITY = 'spell.draw_gain_life.colors_among_permanents_and_cast_spells'
FIRST_FAMILY_CAPS: tuple[str, ...] = ('life.gain.fixed_public_scope', 'spell.draw_gain_life.colors_among_permanents_and_cast_spells', 'zone.draw.library_to_hand')
FLAME_ON_CAPABILITY = 'spell.counters_and_flying.noncreature_nonland_graveyard_count'
FLAME_ON_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'spell.counters_and_flying.noncreature_nonland_graveyard_count')
GALACTUS_CAPABILITY = 'static.combat.attack_most_life_opponent_unless_named_creature'
GALACTUS_CAPS: tuple[str, ...] = ('combat.attack.defender', 'static.combat.attack_most_life_opponent_unless_named_creature')
GENESIS_ULTIMATUM_CAPABILITY = 'spell.library_top_five.permanent_cards_battlefield_rest_hand_exile_self'
GENESIS_ULTIMATUM_CAPS: tuple[str, ...] = ('attachment.aura.simple_object', 'spell.library_top_five.permanent_cards_battlefield_rest_hand_exile_self', 'trigger.placement.apnap', 'zone.move.fixed_private_hand_choice')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_21 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    SILVER_SURFER_HERALD_NAME,
    compute_galactus_attack_requirement,
    controls_silver_surfer_herald,
    evaluate_fight_for_the_throne_delayed_trigger,
    is_galactus_attack_declaration_legal,
    is_noncreature_nonland_card,
    resolve_fight_for_the_throne,
    resolve_first_family,
    resolve_flame_on,
    resolve_genesis_ultimatum,
    state_replay_hash,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Fight for the Throne",
        FIGHT_FOR_THE_THRONE_CAPABILITY,
        tuple(c for c in FIGHT_FOR_THE_THRONE_CAPS if c != FIGHT_FOR_THE_THRONE_CAPABILITY),
        (
            "119.3",
            "603.4",
            "603.7",
            "608.2",
            "608.2b",
            "701.12a",
            "701.12b",
            "701.12c",
            "701.12d",
            "724.1",
            "724.2",
            "903.3",
            "903.8",
        ),
    ),
    (
        "First Family",
        FIRST_FAMILY_CAPABILITY,
        tuple(c for c in FIRST_FAMILY_CAPS if c != FIRST_FAMILY_CAPABILITY),
        ("105.1", "105.2", "105.3", "105.4", "119.1", "119.3", "121.1", "202.2", "601.2", "608.2"),
    ),
    (
        "Flame On!",
        FLAME_ON_CAPABILITY,
        tuple(c for c in FLAME_ON_CAPS if c != FLAME_ON_CAPABILITY),
        ("122.1a", "205.2a", "608.2", "611.2b", "702.9a"),
    ),
    (
        "Galactus, Devourer of Worlds",
        GALACTUS_CAPABILITY,
        tuple(c for c in GALACTUS_CAPS if c != GALACTUS_CAPABILITY),
        ("508.1d", "508.1e", "702.12b", "702.19a"),
    ),
    (
        "Genesis Ultimatum",
        GENESIS_ULTIMATUM_CAPABILITY,
        tuple(c for c in GENESIS_ULTIMATUM_CAPS if c != GENESIS_ULTIMATUM_CAPABILITY),
        ("303.4f", "401.2", "401.3", "406.2", "603.6a", "608.2", "608.2f", "608.2g", "608.2n"),
    ),
)


def _strip_cap_and_dependents(caps: list[dict], cap_id: str) -> list[dict]:
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in caps:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    return [entry for entry in caps if entry["id"] not in removed]


def _registry_with_fragment_caps(*, exclude: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for _card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
        if cap_id == exclude or cap_id in existing_ids:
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
                    "quorune.compiler.p2_wire_sa_21",
                    "quorune.rules.p2_sa_21",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-21 lowering for {_card_name}.",
                    "inputs": ["oracle text matching canonical sa-21 clause"],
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
                "positive_tests": ["test_p2_wire_sa_21_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_21_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_21_preserves_already_exact_cards_and_nodes"],
                "multiplayer_tests": [
                    "test_p2_wire_sa_21_galactus_most_life_ties_and_silver_surfer_suppression"
                ],
                "privacy_tests": [
                    "test_p2_wire_sa_21_genesis_ultimatum_rulings_aura_privacy_and_deferred_etb"
                ],
                "replay_tests": ["test_p2_wire_sa_21_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_21.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    if exclude is not None:
        caps = _strip_cap_and_dependents(caps, exclude)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_with_untrusted_cap(target_cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [dict(entry) for entry in raw["capabilities"]]
    by_id = {entry["id"]: entry for entry in caps}
    if target_cap_id in by_id:
        by_id[target_cap_id]["status"] = "implemented"
    existing_ids = set(by_id)
    for _card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        status = "implemented" if cap_id == target_cap_id else "trusted"
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": status,
                "official_rules": list(official_rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_21",
                    "quorune.rules.p2_sa_21",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-21 lowering for {_card_name}.",
                    "inputs": ["oracle text matching canonical sa-21 clause"],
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
                "positive_tests": ["test_p2_wire_sa_21_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_21_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_21_preserves_already_exact_cards_and_nodes"],
                "multiplayer_tests": [
                    "test_p2_wire_sa_21_galactus_most_life_ties_and_silver_surfer_suppression"
                ],
                "privacy_tests": [
                    "test_p2_wire_sa_21_genesis_ultimatum_rulings_aura_privacy_and_deferred_etb"
                ],
                "replay_tests": ["test_p2_wire_sa_21_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_21.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSa21Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.default_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_21_registry_discovers_all_five_residual_handlers(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_sa_21"]
        covered = set().union(*(h.face_names for h in handlers))
        self.assertEqual(covered, set(RESIDUAL_CARDS))
        for card_name in ALREADY_EXACT_CARDS:
            self.assertNotIn(card_name, covered)
        self.assertEqual(len(FAMILY_CARDS), 6)

    def test_p2_wire_sa_21_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(card, capability_registry=self.reg_with_caps)
            self.assertEqual(ir.status, "exact", f"{card_name} should be exact with caps")
            self.assertTrue(all(face.exact for face in ir.faces), card_name)
            self.assertTrue(all(not face.residuals for face in ir.faces), card_name)

        # Verify dedicated wired nodes stay lowerable=False
        for card_name, _cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(card, capability_registry=self.reg_with_caps)
            wired = [
                n for n in ir.faces[0].nodes if n.template_id and n.template_id.startswith("p2-sa-21-")
            ]
            self.assertEqual(len(wired), 1, card_name)
            self.assertFalse(wired[0].lowerable, card_name)
            self.assertTrue(wired[0].exact, card_name)

    def test_p2_wire_sa_21_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)

            reg_missing = _registry_with_fragment_caps(exclude=cap_id)
            ir_missing = compile_oracle_card(card, capability_registry=reg_missing)
            self.assertNotEqual(ir_missing.status, "exact", card_name)
            blockers_missing = {
                b for f in ir_missing.faces for r in f.residuals for b in r.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing, card_name)

            reg_untrusted = _registry_with_untrusted_cap(cap_id)
            ir_untrusted = compile_oracle_card(card, capability_registry=reg_untrusted)
            self.assertNotEqual(ir_untrusted.status, "exact", card_name)
            blockers_untrusted = {
                b for f in ir_untrusted.faces for r in f.residuals for b in r.blockers
            }
            self.assertTrue(
                any(cap_id in b for b in blockers_untrusted),
                f"Expected blocker mentioning {cap_id}, got {blockers_untrusted}",
            )

            ir_none = compile_oracle_card(card, capability_registry=None)
            self.assertNotEqual(ir_none.status, "exact", card_name)
            blockers_none = {b for f in ir_none.faces for r in f.residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none, card_name)

    def test_p2_wire_sa_21_preserves_already_exact_cards_and_nodes(self) -> None:
        falcon = self.db.lookup("Falcon and Redwing")
        ir_falcon = compile_oracle_card(falcon, capability_registry=self.default_reg)
        self.assertEqual(ir_falcon.status, "exact")
        self.assertEqual(len(ir_falcon.faces[0].nodes), 2)
        self.assertEqual(ir_falcon.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(
            ir_falcon.faces[0].nodes[1].template_id,
            "fixed-counter-source-combat-damage-player-trigger-v1",
        )

        flame_on = self.db.lookup("Flame On!")
        ir_flame = compile_oracle_card(flame_on, capability_registry=self.reg_with_caps)
        self.assertEqual(
            ir_flame.faces[0].nodes[1].template_id, "fixed-public-cast-lifecycle-v1"
        )
        self.assertTrue(ir_flame.faces[0].nodes[1].lowerable)
        self.assertTrue(ir_flame.faces[0].nodes[1].exact)

        galactus = self.db.lookup("Galactus, Devourer of Worlds")
        ir_galactus = compile_oracle_card(galactus, capability_registry=self.reg_with_caps)
        self.assertEqual(ir_galactus.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(ir_galactus.faces[0].nodes[1].template_id, "exile-target-permanent-v2")
        self.assertTrue(ir_galactus.faces[0].nodes[0].lowerable)
        self.assertTrue(ir_galactus.faces[0].nodes[1].lowerable)

    def test_p2_wire_sa_21_generated_programs_counts(self) -> None:
        expected = {
            "Falcon and Redwing": 2,
            "Fight for the Throne": 0,
            "First Family": 0,
            "Flame On!": 1,
            "Galactus, Devourer of Worlds": 2,
            "Genesis Ultimatum": 0,
        }
        for card_name, count in expected.items():
            card = self.db.lookup(card_name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            self.assertEqual(len(progs), count, card_name)

    def test_p2_wire_sa_21_fight_for_the_throne_resolution_and_monarch_trigger(self) -> None:
        res = resolve_fight_for_the_throne(
            controller="p1",
            own_creature={"object_id": "c1", "power": 3, "type_line": "Creature — Bear"},
            own_creature_legal=True,
            opponent_creature={
                "object_id": "o1",
                "power": 2,
                "zone_timestamp": 7,
                "type_line": "Creature — Goblin",
            },
            opponent_creature_legal=True,
        )
        self.assertEqual(res.counter_added_to, "c1")
        self.assertTrue(res.fought)
        self.assertEqual(res.damage_to_opponent_creature, 4)
        self.assertEqual(res.damage_to_own_creature, 2)
        self.assertIsNotNone(res.delayed_trigger)

        trig = res.delayed_trigger
        assert trig is not None
        # Commander controlled both on trigger and resolution -> becomes monarch
        self.assertEqual(
            evaluate_fight_for_the_throne_delayed_trigger(
                trig,
                died_object_id="o1",
                died_zone_timestamp=7,
                same_turn=True,
                controls_commander_on_trigger=True,
                controls_commander_on_resolution=True,
                current_monarch="p2",
            ),
            (True, "p1"),
        )
        # Intervening-if fails if commander leaves before resolution
        self.assertEqual(
            evaluate_fight_for_the_throne_delayed_trigger(
                trig,
                died_object_id="o1",
                died_zone_timestamp=7,
                same_turn=True,
                controls_commander_on_trigger=True,
                controls_commander_on_resolution=False,
                current_monarch="p2",
            ),
            (False, "p2"),
        )
        # Different incarnation (zone_timestamp mismatch) does not trigger
        self.assertEqual(
            evaluate_fight_for_the_throne_delayed_trigger(
                trig,
                died_object_id="o1",
                died_zone_timestamp=8,
                same_turn=True,
                controls_commander_on_trigger=True,
                controls_commander_on_resolution=True,
                current_monarch="p2",
            ),
            (False, "p2"),
        )
        # Partial resolution: opponent creature illegal -> still adds counter, no fight
        partial = resolve_fight_for_the_throne(
            controller="p1",
            own_creature={"object_id": "c1", "power": 3, "type_line": "Creature — Bear"},
            own_creature_legal=True,
            opponent_creature={"object_id": "o1", "power": 2, "type_line": "Creature — Goblin"},
            opponent_creature_legal=False,
        )
        self.assertEqual(partial.counter_added_to, "c1")
        self.assertFalse(partial.fought)
        self.assertIsNone(partial.delayed_trigger)

    def test_p2_wire_sa_21_first_family_color_union_and_draw_gain(self) -> None:
        res = resolve_first_family(
            controller="p1",
            permanents_you_control=[
                {"controller": "p1", "colors": ["W", "G"]},
                {"controller": "p1", "colors": []},
                {"controller": "p2", "colors": ["B"]},
            ],
            spells_cast_this_turn=[
                {"controller": "p1", "colors": ["G", "U"]},  # First Family itself
                {"controller": "p1", "colors": ["R"]},
                {"controller": "p2", "colors": ["B"]},
            ],
        )
        self.assertEqual(res.colors_present, ("W", "U", "R", "G"))
        self.assertEqual(res.color_count, 4)
        self.assertEqual(res.cards_drawn, 4)
        self.assertEqual(res.life_gained, 4)

    def test_p2_wire_sa_21_flame_on_noncreature_nonland_graveyard_count(self) -> None:
        gy = [
            {"owner": "p1", "type_line": "Instant"},
            {"owner": "p1", "type_line": "Sorcery"},
            {"owner": "p1", "type_line": "Artifact"},
            {"owner": "p1", "type_line": "Planeswalker — Chandra"},
            {"owner": "p1", "type_line": "Artifact Creature — Golem"},  # excluded
            {"owner": "p1", "type_line": "Artifact Land"},  # excluded
            {"owner": "p1", "type_line": "Basic Land — Mountain"},  # excluded
            {"owner": "p1", "type_line": "Creature — Human"},  # excluded
            {"owner": "p2", "type_line": "Instant"},  # opponent's graveyard
        ]
        self.assertFalse(is_noncreature_nonland_card({"type_line": "Artifact Creature — Golem"}))
        self.assertFalse(is_noncreature_nonland_card({"type_line": "Enchantment Creature — Nymph"}))
        self.assertTrue(is_noncreature_nonland_card({"type_line": "Kindred Instant — Elemental"}))
        res = resolve_flame_on(controller="p1", target_object_id="c1", graveyard_cards=gy)
        self.assertEqual(res.counters_added, 4)
        self.assertEqual(res.granted_keyword, "flying")
        self.assertEqual(res.duration, "until_end_of_turn")

    def test_p2_wire_sa_21_galactus_most_life_ties_and_silver_surfer_suppression(self) -> None:
        req = compute_galactus_attack_requirement(
            controller="p1",
            opponents_life={"p2": 32, "p3": 40, "p4": 40},
            permanents_you_control=[],
        )
        self.assertTrue(req.active)
        self.assertEqual(req.required_opponents, ("p3", "p4"))
        self.assertTrue(
            is_galactus_attack_declaration_legal(
                req, declared_defender="p3", legal_attack_targets=("p2", "p3", "p4")
            )
        )
        self.assertFalse(
            is_galactus_attack_declaration_legal(
                req, declared_defender="p2", legal_attack_targets=("p2", "p3", "p4")
            )
        )

        # Non-creature permanent with Silver Surfer's name does NOT suppress the requirement
        non_creature = [
            {
                "controller": "p1",
                "name": SILVER_SURFER_HERALD_NAME,
                "type_line": "Artifact",
            }
        ]
        self.assertFalse(controls_silver_surfer_herald(non_creature, controller="p1"))

        # Creature named Silver Surfer, Galactus's Herald DOES suppress it
        with_herald = [
            {
                "controller": "p1",
                "name": SILVER_SURFER_HERALD_NAME,
                "type_line": "Legendary Creature — Cosmic Herald",
            }
        ]
        req_suppressed = compute_galactus_attack_requirement(
            controller="p1",
            opponents_life={"p2": 32, "p3": 40, "p4": 40},
            permanents_you_control=with_herald,
        )
        self.assertFalse(req_suppressed.active)
        self.assertTrue(req_suppressed.suppressed_by_silver_surfer)

    def test_p2_wire_sa_21_genesis_ultimatum_rulings_aura_privacy_and_deferred_etb(self) -> None:
        top_five = [
            {"object_id": "g1", "type_line": "Creature — Beast", "has_etb_trigger": True},
            {"object_id": "g2", "type_line": "Land — Forest"},
            {
                "object_id": "g3",
                "type_line": "Enchantment — Aura",
                "enchant_types": ["creature"],
            },
            {"object_id": "g4", "type_line": "Sorcery"},
            {"object_id": "g5", "type_line": "Artifact — Signet"},
        ]
        existing = [
            {
                "object_id": "opp_hexproof",
                "controller": "p2",
                "type_line": "Creature — Elf",
                "hexproof": True,
            }
        ]
        # Aura ignores hexproof on existing battlefield permanent; g2 chosen to stay in hand privately
        res = resolve_genesis_ultimatum(
            controller="p1",
            library_top_five=top_five,
            chosen_battlefield_ids=["g1", "g3"],
            existing_battlefield=existing,
            aura_attach_choices={"g3": "opp_hexproof"},
        )
        self.assertEqual(res.entered_battlefield_ids, ("g1", "g3"))
        self.assertEqual(res.aura_attachments, {"g3": "opp_hexproof"})
        self.assertEqual(res.put_into_hand_ids, ("g2", "g4", "g5"))
        self.assertFalse(res.revealed_hand_cards)
        self.assertTrue(res.exiled_self)
        self.assertEqual(res.deferred_etb_trigger_sources, ("g1",))
        self.assertEqual(len(state_replay_hash(res.to_dict())), 64)

        # Ruling: Aura cannot enchant another permanent entering simultaneously via Genesis Ultimatum
        with self.assertRaises(ValueError):
            resolve_genesis_ultimatum(
                controller="p1",
                library_top_five=top_five,
                chosen_battlefield_ids=["g1", "g3"],
                existing_battlefield=existing,
                aura_attach_choices={"g3": "g1"},
            )

        # Ruling: Choosing 0 permanents is legal; all go to hand without revealing
        empty = resolve_genesis_ultimatum(
            controller="p1",
            library_top_five=top_five,
            chosen_battlefield_ids=[],
            existing_battlefield=existing,
        )
        self.assertEqual(empty.entered_battlefield_ids, ())
        self.assertEqual(empty.put_into_hand_ids, ("g1", "g2", "g3", "g4", "g5"))
        self.assertFalse(empty.revealed_hand_cards)
        self.assertTrue(empty.exiled_self)


if __name__ == "__main__":
    unittest.main()
