"""Compiler wiring, fail-closed, generated_programs, and Scryfall ruling tests for p2_equip_token."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_equip_token to p2_wire_specs/sb_3.json.
ASSAULT_SUIT_DEPENDENCIES = ('attachment.action.fixed_source', 'attachment.equip.fixed_mana', 'p2.equip_token.assault_suit')
BLUE_MAGES_CANE_DEPENDENCIES = ('attachment.action.fixed_source', 'attachment.equip.fixed_mana', 'p2.equip_token.blue_mages_cane', 'token.creation.fixed_definition', 'trigger.keyword.job_select')
CONFORMER_SHURIKEN_DEPENDENCIES = ('attachment.action.fixed_source', 'attachment.equip.fixed_mana', 'p2.equip_token.conformer_shuriken')
DANCERS_CHAKRAMS_DEPENDENCIES = ('attachment.action.fixed_source', 'attachment.equip.fixed_mana', 'p2.equip_token.dancers_chakrams', 'token.creation.fixed_definition', 'trigger.keyword.job_select')
PLANISPHERE_DEPENDENCIES = ('attachment.action.fixed_source', 'attachment.equip.fixed_mana', 'p2.equip_token.astrologians_planisphere', 'token.creation.fixed_definition', 'trigger.keyword.job_select')
PSYCHIC_PAPER_DEPENDENCIES = ('attachment.action.fixed_source', 'attachment.equip.fixed_mana', 'p2.equip_token.psychic_paper')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_equip_token import (
    ASSAULT_SUIT_CAPABILITY,
    BLUE_MAGES_CANE_CAPABILITY,
    CONFORMER_SHURIKEN_CAPABILITY,
    DANCERS_CHAKRAMS_CAPABILITY,
    EQUIP_BASE_DEPENDENCIES,
    FAMILY_SPECS,
    JOB_SELECT_BASE_DEPENDENCIES,
    JOB_SELECT_TOKEN_PROFILE,
    PLANISPHERE_CAPABILITY,
    PSYCHIC_PAPER_CAPABILITY,
    canonical_state_hash,
    choose_psychic_paper_identity,
    evaluate_assault_suit_static,
    evaluate_assault_suit_upkeep_trigger,
    evaluate_blue_mages_cane_attack,
    evaluate_blue_mages_cane_static,
    evaluate_conformer_shuriken_attack,
    evaluate_dancers_chakrams_static,
    evaluate_planisphere_static,
    evaluate_planisphere_trigger,
    evaluate_psychic_paper_static,
    project_equip_token_public_state,
    validate_family_equip_owners,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
REGISTRY_PATH = Path("quorune/rules/capability-registry.json")
PROFILE = "commander_review"
SUPPORTED_PROFILES = ["traditional", "commander_duel", "commander_review"]

_FRAGMENT_CAPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (ASSAULT_SUIT_CAPABILITY, EQUIP_BASE_DEPENDENCIES),
    (CONFORMER_SHURIKEN_CAPABILITY, EQUIP_BASE_DEPENDENCIES),
    (PSYCHIC_PAPER_CAPABILITY, EQUIP_BASE_DEPENDENCIES),
    (PLANISPHERE_CAPABILITY, JOB_SELECT_BASE_DEPENDENCIES),
    (BLUE_MAGES_CANE_CAPABILITY, JOB_SELECT_BASE_DEPENDENCIES),
    (DANCERS_CHAKRAMS_CAPABILITY, JOB_SELECT_BASE_DEPENDENCIES),
)

_CARD_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "Assault Suit": ASSAULT_SUIT_DEPENDENCIES,
    "Conformer Shuriken": CONFORMER_SHURIKEN_DEPENDENCIES,
    "Psychic Paper": PSYCHIC_PAPER_DEPENDENCIES,
    "Astrologian's Planisphere": PLANISPHERE_DEPENDENCIES,
    "Blue Mage's Cane": BLUE_MAGES_CANE_DEPENDENCIES,
    "Dancer's Chakrams": DANCERS_CHAKRAMS_DEPENDENCIES,
}


def _load_raw_registry() -> dict:
    return read_capability_registry_document(REGISTRY_PATH)


def _build_reg_with_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    by_id = {entry["id"]: entry for entry in caps}
    for cap_id, deps in _FRAGMENT_CAPS:
        if cap_id in by_id:
            entry = by_id[cap_id]
            entry["status"] = "trusted"
            entry["supported_profiles"] = list(SUPPORTED_PROFILES)
            entry["blockers"] = []
        else:
            caps.append(
                {
                    "id": cap_id,
                    "version": 1,
                    "status": "trusted",
                    "supported_profiles": list(SUPPORTED_PROFILES),
                    "dependencies": list(deps),
                    "blockers": [],
                    "applicability": {
                        "summary": f"P2 wire capability {cap_id} for temp test registry.",
                        "inputs": ["card oracle IR", "capability profile"],
                        "outputs": ["exact wired OracleNode"],
                        "exclusions": ["untrusted or missing capability profile"],
                    },
                    "dependency_fail_closed_status": "passed",
                    "dependency_fail_closed_rationale": "Withdrawing the capability leaves the node residual.",
                    "implementation_mutation_status": "killed",
                    "implementation_mutation_rationale": "Test suite verifies fail-closed stripping and ruling edge cases.",
                    "official_rules": ["301.5", "702.6a"],
                    "implementation_components": ["quorune.rules.p2_equip_token"],
                    "required_evidence": ["positive", "negative", "replay"],
                    "positive_tests": ["test_p2_wire_equip_token_all_six_compile_exact_and_emit_valid_programs"],
                    "negative_tests": ["test_p2_wire_equip_token_all_six_fail_closed_without_cap_or_registry"],
                    "interaction_tests": [],
                    "multiplayer_tests": [],
                    "privacy_tests": ["test_p2_wire_equip_token_privacy_and_replay_hash"],
                    "replay_tests": ["test_p2_wire_equip_token_privacy_and_replay_hash"],
                }
            )
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _build_reg_without_cap(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry.get("id") not in removed]
    for entry in raw["capabilities"]:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {blocker for residual in ir.material_residuals for blocker in residual.blockers}


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(PINNED_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class P2WireEquipTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.reg_with_caps = _build_reg_with_caps(cls.base_reg)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_equip_token_handlers_discovered_for_all_six_cards(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_equip_token"]
        self.assertEqual(6, len(handlers))
        registered_faces = {name for h in handlers for name in h.face_names}
        self.assertEqual(set(FAMILY_SPECS), registered_faces)
        for handler in handlers:
            self.assertEqual(1, len(handler.face_names))
            card_name = next(iter(handler.face_names))
            self.assertEqual(_CARD_DEPENDENCIES[card_name], handler.required_capabilities)
        # Canonical Equip owner parse matches all 6 oracle lines.
        parsed_owners = validate_family_equip_owners()
        self.assertEqual(set(FAMILY_SPECS), set(parsed_owners))

    def test_p2_wire_equip_token_all_six_compile_exact_and_emit_valid_programs(self) -> None:
        for card_name, spec in FAMILY_SPECS.items():
            with self.subTest(card=card_name):
                rec = self.db.lookup(card_name, fuzzy=False)
                self.assertIsNotNone(rec)
                ir = compile_oracle_card(
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual("exact", ir.status, f"{card_name}: residuals={ir.material_residuals!r}")
                self.assertEqual((), ir.material_residuals)
                self.assertEqual(1, len(ir.faces))
                self.assertTrue(ir.faces[0].exact)

                wired_nodes = [
                    n for n in ir.faces[0].nodes if n.template_id and n.template_id.startswith("p2-")
                ]
                self.assertTrue(wired_nodes, f"{card_name}: expected at least one wired node")
                expected_deps = _CARD_DEPENDENCIES[card_name]
                for node in wired_nodes:
                    self.assertTrue(node.exact)
                    self.assertFalse(node.lowerable)
                    self.assertEqual(expected_deps, node.capability_dependencies)
                    self.assertEqual(PROFILE, node.capability_profile)
                    self.assertTrue(node.capability_closure)
                    self.assertEqual((), node.residual_ids)

                # Already-exact Equip node must remain untouched.
                equip_node = ir.faces[0].nodes[-1]
                self.assertTrue(equip_node.exact)
                self.assertTrue(equip_node.lowerable)
                self.assertEqual("printed-keyword-list-v1", equip_node.template_id)

                # Already-exact Job select node must remain untouched.
                if spec.has_job_select:
                    js_node = ir.faces[0].nodes[0]
                    self.assertTrue(js_node.exact)
                    self.assertTrue(js_node.lowerable)
                    self.assertEqual("create-attached-equipment-token-v2", js_node.template_id)

                # Verify generated_programs succeeds without emitting invalid SemanticProgram ops.
                expected_programs = 3 if spec.has_job_select else 2
                programs = generated_programs(
                    self.db,
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual(expected_programs, len(programs))

    def test_p2_wire_equip_token_all_six_fail_closed_without_cap_or_registry(self) -> None:
        for card_name, spec in FAMILY_SPECS.items():
            with self.subTest(card=card_name):
                rec = self.db.lookup(card_name, fuzzy=False)
                self.assertIsNotNone(rec)

                # Missing single required capability fails closed.
                stripped = _build_reg_without_cap(self.base_reg, spec.capability_id)
                ir_stripped = compile_oracle_card(
                    rec,
                    capability_registry=stripped,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", ir_stripped.status)
                self.assertTrue(ir_stripped.material_residuals)
                self.assertIn(f"capability:missing:{spec.capability_id}", _all_blockers(ir_stripped))

                # Missing registry (None) fails closed.
                ir_none = compile_oracle_card(
                    rec,
                    capability_registry=None,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", ir_none.status)
                self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_equip_token_assault_suit_rulings(self) -> None:
        rec = self.db.lookup("Assault Suit", fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(2, len(rulings))

        # Both official rulings enforce that the equipped creature can't be sacrificed
        # for any reason (effects or costs), while attack restriction protects equipment controller.
        st_protected = evaluate_assault_suit_static(
            base_power=2,
            base_toughness=2,
            existing_keywords=("vigilance",),
            equipment_controller="A",
            creature_controller="B",
            attack_target_controller="A",
            attack_target_is_planeswalker=True,
        )
        self.assertEqual(4, st_protected["power"])
        self.assertEqual(4, st_protected["toughness"])
        self.assertIn("haste", st_protected["keywords"])
        self.assertIn("vigilance", st_protected["keywords"])
        self.assertFalse(st_protected["can_be_sacrificed"])
        self.assertFalse(st_protected["can_attack_target"])

        st_legal_target = evaluate_assault_suit_static(
            base_power=2,
            base_toughness=2,
            equipment_controller="A",
            creature_controller="B",
            attack_target_controller="C",
        )
        self.assertTrue(st_legal_target["can_attack_target"])
        self.assertFalse(st_legal_target["can_be_sacrificed"])

        # Opponent upkeep donation and untap vs own upkeep no-trigger vs declined donation.
        self.assertFalse(
            evaluate_assault_suit_upkeep_trigger(
                equipment_controller="A",
                active_player="A",
                equipped_creature_id="c1",
                equipped_creature_tapped=True,
                accept_donation=True,
            )["triggered"]
        )
        declined = evaluate_assault_suit_upkeep_trigger(
            equipment_controller="A",
            active_player="B",
            equipped_creature_id="c1",
            equipped_creature_tapped=True,
            accept_donation=False,
        )
        self.assertTrue(declined["triggered"])
        self.assertFalse(declined["donated"])
        self.assertTrue(declined["tapped_after"])

        accepted = evaluate_assault_suit_upkeep_trigger(
            equipment_controller="A",
            active_player="B",
            equipped_creature_id="c1",
            equipped_creature_tapped=True,
            accept_donation=True,
        )
        self.assertTrue(accepted["donated"])
        self.assertEqual("B", accepted["new_controller"])
        self.assertEqual("until_end_of_turn", accepted["duration"])
        self.assertTrue(accepted["untap"])
        self.assertFalse(accepted["tapped_after"])

    def test_p2_wire_equip_token_conformer_shuriken_behavior(self) -> None:
        rec = self.db.lookup("Conformer Shuriken", fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(0, len(rulings))

        bigger = evaluate_conformer_shuriken_attack(
            attacker_id="a1",
            attacker_power=2,
            defending_player="B",
            target_creature_id="d1",
            target_controller="B",
            target_power=5,
        )
        self.assertTrue(bigger["legal"])
        self.assertTrue(bigger["tap_target"])
        self.assertEqual(3, bigger["counters_added"])
        self.assertEqual(5, bigger["new_power"])

        smaller = evaluate_conformer_shuriken_attack(
            attacker_id="a1",
            attacker_power=4,
            defending_player="B",
            target_creature_id="d2",
            target_controller="B",
            target_power=1,
        )
        self.assertTrue(smaller["legal"])
        self.assertTrue(smaller["tap_target"])
        self.assertEqual(0, smaller["counters_added"])

        wrong_ctrl = evaluate_conformer_shuriken_attack(
            attacker_id="a1",
            attacker_power=2,
            defending_player="B",
            target_creature_id="d3",
            target_controller="C",
            target_power=5,
        )
        self.assertFalse(wrong_ctrl["legal"])

    def test_p2_wire_equip_token_psychic_paper_rulings(self) -> None:
        rec = self.db.lookup("Psychic Paper", fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(1, len(rulings))

        # Ruling: existing creature types including multi-word "Time Lord" are accepted;
        # card types ("artifact") and supertypes ("legendary") are rejected.
        for valid_type in ("Time Lord", "Vampire", "Warrior"):
            chosen = choose_psychic_paper_identity(
                chosen_card_name="The Tenth Doctor",
                chosen_creature_type=valid_type,
            )
            self.assertEqual("The Tenth Doctor", chosen["chosen_name"])
            self.assertEqual(valid_type.casefold(), chosen["chosen_creature_type"])

        for invalid_type in ("artifact", "Artifact", "legendary", "Legendary"):
            with self.assertRaises(ValueError):
                choose_psychic_paper_identity(
                    chosen_card_name="Sol Ring",
                    chosen_creature_type=invalid_type,
                )

        st = evaluate_psychic_paper_static(
            chosen_name="The Tenth Doctor",
            chosen_creature_type="Time Lord",
            existing_keywords=("flying",),
        )
        self.assertTrue(st["cant_be_blocked"])
        self.assertIn("ward {1}", st["keywords"])
        self.assertIn("flying", st["keywords"])
        self.assertEqual(("time lord",), st["creature_types"])

    def test_p2_wire_equip_token_planisphere_rulings(self) -> None:
        rec = self.db.lookup("Astrologian's Planisphere", fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(5, len(rulings))

        st = evaluate_planisphere_static(existing_subtypes=("Hero",))
        self.assertEqual(("Hero", "Wizard"), st["subtypes"])
        self.assertTrue(st["has_job_select"])
        self.assertEqual(JOB_SELECT_TOKEN_PROFILE, st["token_profile"])

        # Third draw triggers even if Equipment wasn't attached for draws 1 and 2.
        third = evaluate_planisphere_trigger(
            event_kind="card.draw",
            controller_seat="A",
            actor_seat="A",
            cards_drawn_this_turn=3,
        )
        self.assertTrue(third["triggered"])
        self.assertEqual(1, third["counters_added"])

        second = evaluate_planisphere_trigger(
            event_kind="card.draw",
            controller_seat="A",
            actor_seat="A",
            cards_drawn_this_turn=2,
        )
        self.assertFalse(second["triggered"])

        noncreature = evaluate_planisphere_trigger(
            event_kind="spell.cast",
            controller_seat="A",
            actor_seat="A",
            is_creature_spell=False,
        )
        self.assertTrue(noncreature["triggered"])
        self.assertEqual(1, noncreature["counters_added"])

        creature = evaluate_planisphere_trigger(
            event_kind="spell.cast",
            controller_seat="A",
            actor_seat="A",
            is_creature_spell=True,
        )
        self.assertFalse(creature["triggered"])

    def test_p2_wire_equip_token_blue_mages_cane_rulings(self) -> None:
        rec = self.db.lookup("Blue Mage's Cane", fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(8, len(rulings))

        st = evaluate_blue_mages_cane_static(base_power=1, base_toughness=1)
        self.assertEqual(1, st["power"])
        self.assertEqual(3, st["toughness"])
        self.assertEqual(("Hero", "Wizard"), st["subtypes"])
        self.assertTrue(st["has_job_select"])

        # Up to one target: zero targets is legal.
        zero = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id=None,
            target_owner=None,
            target_zone=None,
        )
        self.assertTrue(zero["legal"])
        self.assertFalse(zero["exiled"])

        # Declining to cast the copy leaves it exiled & copied without casting.
        declined = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id="g1",
            target_owner="B",
            target_zone="graveyard",
            target_types=("Instant",),
            accept_cast_copy=False,
        )
        self.assertTrue(declined["legal"])
        self.assertTrue(declined["exiled"])
        self.assertTrue(declined["copied"])
        self.assertFalse(declined["cast_copy"])
        self.assertEqual("{3}", declined["alternative_cost"])

        # Insufficient mana fails to cast the copy while still exiling/copying.
        no_mana = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id="g1",
            target_owner="B",
            target_zone="graveyard",
            target_types=("Sorcery",),
            accept_cast_copy=True,
            available_generic_mana=2,
        )
        self.assertTrue(no_mana["exiled"])
        self.assertFalse(no_mana["cast_copy"])

        # Paying {3} casts the copy.
        paid = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id="g1",
            target_owner="B",
            target_zone="graveyard",
            target_types=("Sorcery",),
            accept_cast_copy=True,
            available_generic_mana=3,
        )
        self.assertTrue(paid["cast_copy"])
        self.assertEqual("{3}", paid["mana_spent"])

        # Non-instant/sorcery target is illegal.
        bad_type = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id="g2",
            target_owner="B",
            target_zone="graveyard",
            target_types=("Creature",),
        )
        self.assertFalse(bad_type["legal"])

    def test_p2_wire_equip_token_dancers_chakrams_rulings(self) -> None:
        rec = self.db.lookup("Dancer's Chakrams", fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(5, len(rulings))

        # Anthem applies to other commanders you control even when attached to a non-commander Hero.
        st = evaluate_dancers_chakrams_static(
            equipped_id="hero-1",
            equipped_controller="A",
            base_power=1,
            base_toughness=1,
            battlefield_creatures=(
                {"id": "hero-1", "controller": "A", "is_commander": False},
                {"id": "cmd-a1", "controller": "A", "is_commander": True},
                {"id": "cmd-a2", "controller": "A", "is_commander": True},
                {"id": "cmd-b1", "controller": "B", "is_commander": True},
                {"id": "other-a", "controller": "A", "is_commander": False},
            ),
        )
        self.assertEqual(3, st["power"])
        self.assertEqual(3, st["toughness"])
        self.assertEqual(("Hero", "Performer"), st["subtypes"])
        self.assertIn("lifelink", st["keywords"])
        self.assertEqual(("cmd-a1", "cmd-a2"), st["buffed_other_commander_ids"])
        self.assertEqual(2, st["anthem_power_bonus"])
        self.assertEqual(2, st["anthem_toughness_bonus"])
        self.assertEqual(("lifelink",), st["anthem_keywords"])

    def test_p2_wire_equip_token_privacy_and_replay_hash(self) -> None:
        state = {
            "hands": {"A": ["Assault Suit"], "B": ["Secret Spell", "Hidden Card"]},
            "attachments": {"eq1": {"host": "hero-1"}},
        }
        proj = project_equip_token_public_state(state, "A")
        self.assertEqual(["Assault Suit"], proj["own_hand"])
        self.assertEqual({"B": 2}, proj["opponent_hand_counts"])
        self.assertEqual(canonical_state_hash(state), canonical_state_hash(dict(state)))


if __name__ == "__main__":
    unittest.main()
