"""Compiler-wiring and Scryfall-ruling tests for the P2 ``p2-b29-counter-eng`` family."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b29_counter_eng to p2_wire_specs/sb_1.json.
_SB1_B29_HANDLERS = {h["handler_id"]: h for h in json.loads((Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sb_1.json").read_text(encoding="utf-8"))["handlers"]}
ARIXMETHES_NAME = "Arixmethes, Slumbering Isle"
ARIXMETHES_CAPABILITY = "p2.b29_counter_eng.arixmethes_slumber_land_cast_trigger"
ARIXMETHES_DEPENDENCIES = tuple(_SB1_B29_HANDLERS["b29-arixmethes-slumbering-isle"]["nodes"][0]["capability_deps"])
EMPOWERED_NAME = "Empowered Autogenerator"
EMPOWERED_CAPABILITY = "p2.b29_counter_eng.empowered_autogenerator_charge_mana"
EMPOWERED_DEPENDENCIES = tuple(_SB1_B29_HANDLERS["b29-empowered-autogenerator"]["nodes"][0]["capability_deps"])
FRACTAL_NAME = "Fractal Harness"
FRACTAL_CAPABILITY = "p2.b29_counter_eng.fractal_harness_etb_x_token_attach"
FRACTAL_DEPENDENCIES = tuple(_SB1_B29_HANDLERS["b29-fractal-harness"]["nodes"][0]["capability_deps"])
GAVEL_NAME = "Gavel of the Righteous"
GAVEL_CAPABILITY = "p2.b29_counter_eng.gavel_equip_mana_or_remove_counter"
GAVEL_DEPENDENCIES = tuple(_SB1_B29_HANDLERS["b29-gavel-of-the-righteous"]["nodes"][0]["capability_deps"])
WIRED_CAPABILITIES: tuple[str, ...] = (
    ARIXMETHES_CAPABILITY,
    EMPOWERED_CAPABILITY,
    FRACTAL_CAPABILITY,
    GAVEL_CAPABILITY,
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b29_counter_eng import (
    GAVEL_DOUBLE_STRIKE_CONDITION_KIND,
    GAVEL_DOUBLE_STRIKE_THRESHOLD,
    P2_B29_COUNTER_ENG_CARDS,
    arixmethes_can_attack,
    arixmethes_cast_trigger,
    arixmethes_effective_characteristics,
    arixmethes_enter_state,
    arixmethes_tap_for_mana,
    bespoke_battlewagon_animate_energy,
    bespoke_battlewagon_crew,
    bespoke_battlewagon_draw,
    bespoke_battlewagon_gain_energy,
    bespoke_battlewagon_tap_creature,
    empowered_autogenerator_activate,
    empowered_autogenerator_enter_state,
    fractal_harness_double_counters,
    fractal_harness_equip,
    fractal_harness_etb,
    gavel_beginning_of_combat_trigger,
    gavel_equip,
    gavel_static_buff,
    hamletback_goliath_etb_trigger,
)
from common import resolve_pinned_card_db

PINNED_CATALOG = Path(os.environ.get("QUORUNE_CATALOG_PATH") or resolve_pinned_card_db())
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"

ALL_SIX_CARDS = (
    "Arixmethes, Slumbering Isle",
    "Bespoke Battlewagon",
    "Empowered Autogenerator",
    "Fractal Harness",
    "Gavel of the Righteous",
    "Hamletback Goliath",
)

_CAP_SPECS = (
    (
        ARIXMETHES_CAPABILITY,
        tuple(d for d in ARIXMETHES_DEPENDENCIES if d != ARIXMETHES_CAPABILITY),
        ("205.1a", "603.2", "603.3", "613.1d", "614.1"),
        "Layer-4 land-not-creature static ability and optional spell-cast slumber-counter removal.",
        "quorune.compiler.p2_wire_b29_counter_eng.compile_arixmethes_faces",
    ),
    (
        EMPOWERED_CAPABILITY,
        tuple(d for d in EMPOWERED_DEPENDENCIES if d != EMPOWERED_CAPABILITY),
        ("106.1a", "122.1", "605.1a", "605.3b"),
        "Increment-then-add charge-counter mana ability producing X mana of any one color.",
        "quorune.compiler.p2_wire_b29_counter_eng.compile_empowered_autogenerator_faces",
    ),
    (
        FRACTAL_CAPABILITY,
        tuple(d for d in FRACTAL_DEPENDENCIES if d != FRACTAL_CAPABILITY),
        ("107.3m", "111.1", "301.5", "603.6a", "704.5f"),
        "ETB trigger creating a 0/0 Fractal token with X +1/+1 counters and attaching itself.",
        "quorune.compiler.p2_wire_b29_counter_eng.compile_fractal_harness_faces",
    ),
    (
        GAVEL_CAPABILITY,
        tuple(d for d in GAVEL_DEPENDENCIES if d != GAVEL_CAPABILITY),
        ("118.1", "301.5", "702.6a"),
        "Equip cost offering a choice between paying {3} or removing a counter from this Equipment.",
        "quorune.compiler.p2_wire_b29_counter_eng.compile_gavel_of_the_righteous_faces",
    ),
)


def _load_registry_doc() -> dict:
    return read_capability_registry_document(REGISTRY_PATH)


def _synthetic_cap_entry(
    cap_id: str,
    dependencies: tuple[str, ...],
    official_rules: tuple[str, ...],
    summary: str,
    impl: str,
) -> dict:
    return {
        "applicability": {
            "exclusions": ["unsupported variants"],
            "inputs": ["printed card oracle text"],
            "outputs": ["exact IR node with fail-closed capability gate"],
            "summary": summary,
        },
        "blockers": [],
        "dependencies": list(dependencies),
        "dependency_fail_closed_rationale": "Fail-closed verified with missing capability and None registry.",
        "dependency_fail_closed_status": "passed",
        "id": cap_id,
        "implementation_components": [impl],
        "implementation_mutation_rationale": "Verified via direct helper and compiler IR assertions.",
        "implementation_mutation_status": "killed",
        "interaction_tests": [
            "tests.test_p2_wire_b29_counter_eng.P2WireB29CounterEngCatalogTests.test_p2_wire_b29_counter_eng_all_six_cards_exact"
        ],
        "multiplayer_tests": [
            "tests.test_p2_wire_b29_counter_eng.P2WireB29CounterEngRulingsTests.test_p2_wire_b29_counter_eng_arixmethes_rulings"
        ],
        "negative_tests": [
            "tests.test_p2_wire_b29_counter_eng.P2WireB29CounterEngCatalogTests.test_p2_wire_b29_counter_eng_fail_closed_missing_cap_and_none"
        ],
        "official_rules": list(official_rules),
        "positive_tests": [
            "tests.test_p2_wire_b29_counter_eng.P2WireB29CounterEngCatalogTests.test_p2_wire_b29_counter_eng_all_six_cards_exact"
        ],
        "privacy_tests": [
            "tests.test_p2_wire_b29_counter_eng.P2WireB29CounterEngCatalogTests.test_p2_wire_b29_counter_eng_generated_programs"
        ],
        "replay_tests": [
            "tests.test_p2_wire_b29_counter_eng.P2WireB29CounterEngCatalogTests.test_p2_wire_b29_counter_eng_generated_programs"
        ],
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "status": "trusted",
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "version": 1,
    }


def _build_verified_registry(doc: dict) -> CapabilityRegistry:
    reg = CapabilityRegistry(doc)
    default_reg = load_default_capability_registry()
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _registry_with_caps() -> CapabilityRegistry:
    doc = _load_registry_doc()
    existing = {entry["id"] for entry in doc["capabilities"]}
    for cap_id, deps, rules, summary, impl in _CAP_SPECS:
        if cap_id not in existing:
            doc["capabilities"].append(_synthetic_cap_entry(cap_id, deps, rules, summary, impl))
    return _build_verified_registry(doc)


def _registry_without_caps() -> CapabilityRegistry:
    doc = _load_registry_doc()
    doc["capabilities"] = [entry for entry in doc["capabilities"] if entry["id"] not in WIRED_CAPABILITIES]
    return _build_verified_registry(doc)


class P2WireB29CounterEngCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_CATALOG)
        cls.reg_with_caps = _registry_with_caps()
        cls.reg_without_caps = _registry_without_caps()

    def test_p2_wire_b29_counter_eng_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_b29_counter_eng"]
        claimed = {name for h in handlers for name in h.face_names}
        self.assertEqual(
            claimed,
            {ARIXMETHES_NAME, EMPOWERED_NAME, FRACTAL_NAME, GAVEL_NAME},
        )

    def test_p2_wire_b29_counter_eng_oracle_ids_match_catalog(self) -> None:
        for name in ALL_SIX_CARDS:
            record = self.db.lookup(name)
            self.assertEqual(record.oracle_id, P2_B29_COUNTER_ENG_CARDS[name].oracle_id, name)

    def test_p2_wire_b29_counter_eng_all_six_cards_exact(self) -> None:
        for name in ALL_SIX_CARDS:
            record = self.db.lookup(name)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", name)
            self.assertEqual(ir.material_residuals, (), name)
            self.assertTrue(all(face.exact for face in ir.faces), name)

    def test_p2_wire_b29_counter_eng_already_exact_nodes_untouched(self) -> None:
        arix = compile_oracle_card(
            self.db.lookup(ARIXMETHES_NAME),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(arix.nodes[0].template_id, "fixed-self-tapped-counter-entry-v2")
        self.assertEqual(arix.nodes[3].template_id, "activated-mana-fixed-output-v1")

        emp = compile_oracle_card(
            self.db.lookup(EMPOWERED_NAME),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(emp.nodes[0].template_id, "zone-entry-state-self-tapped-v1")

        frac = compile_oracle_card(
            self.db.lookup(FRACTAL_NAME),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(frac.nodes[1].template_id, "fixed-counter-public-attack-trigger-v1")
        self.assertEqual(frac.nodes[2].template_id, "printed-keyword-list-v1")

        gavel = compile_oracle_card(
            self.db.lookup(GAVEL_NAME),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(gavel.nodes[0].template_id, "fixed-counter-step-trigger-v1")
        self.assertEqual(gavel.nodes[1].template_id, "continuous-attached-fixed-characteristics-v1")
        self.assertEqual(gavel.nodes[2].template_id, "continuous-fixed-public-state-characteristics-v1")

        wagon = compile_oracle_card(
            self.db.lookup("Bespoke Battlewagon"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(wagon.nodes[3].template_id, "self-vehicle-animation-v1")

        hamlet = compile_oracle_card(
            self.db.lookup("Hamletback Goliath"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(hamlet.nodes[0].template_id, "fixed-counter-creature-entry-trigger-optional-v1")

    def test_p2_wire_b29_counter_eng_fail_closed_missing_cap_and_none(self) -> None:
        wired = (
            (ARIXMETHES_NAME, ARIXMETHES_CAPABILITY),
            (EMPOWERED_NAME, EMPOWERED_CAPABILITY),
            (FRACTAL_NAME, FRACTAL_CAPABILITY),
            (GAVEL_NAME, GAVEL_CAPABILITY),
        )
        for name, cap_id in wired:
            record = self.db.lookup(name)
            for registry in (self.reg_without_caps, None):
                ir = compile_oracle_card(
                    record,
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact", (name, registry is None))
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertTrue(
                    any(cap_id in b for b in blockers),
                    f"Missing blocker for {cap_id} ({name}, registry is None={registry is None}): {blockers}",
                )

    def test_p2_wire_b29_counter_eng_generated_programs(self) -> None:
        for name in ALL_SIX_CARDS:
            record = self.db.lookup(name)
            programs = generated_programs(
                self.db,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            for prog in programs:
                self.assertEqual(prog.oracle_id, record.oracle_id, name)
                self.assertTrue(prog.key, name)
                self.assertTrue(prog.label, name)
                self.assertTrue(prog.ability_id, name)
                self.assertTrue(prog.active_zone, name)
                self.assertTrue(prog.event, name)


class P2WireB29CounterEngRulingsTests(unittest.TestCase):
    def test_p2_wire_b29_counter_eng_arixmethes_rulings(self) -> None:
        enter = arixmethes_enter_state()
        self.assertTrue(enter["tapped"])
        self.assertEqual(enter["counters"], {"slumber": 5})
        self.assertEqual(enter["replacement_sees_types"], ("Creature",))
        self.assertEqual(enter["etb_triggers_see_types"], ("Land",))
        self.assertFalse(enter["can_be_played_as_land"])

        land_chars = arixmethes_effective_characteristics(5, extra_types=("Artifact",))
        self.assertTrue(land_chars["is_land"])
        self.assertFalse(land_chars["is_creature"])
        self.assertEqual(land_chars["supertypes"], ("Legendary",))
        self.assertEqual(land_chars["colors"], ("G", "U"))
        self.assertEqual(land_chars["mana_value"], 4)
        self.assertEqual(land_chars["overwrites_earlier_extra_types"], ("Artifact",))

        mana = arixmethes_tap_for_mana(tapped=False, slumber_counters=5, has_summoning_sickness=True)
        self.assertEqual(mana["mana_pool"]["G"], 1)
        self.assertEqual(mana["mana_pool"]["U"], 1)
        self.assertTrue(mana["is_mana_ability"])
        self.assertFalse(mana["uses_stack"])

        trig = arixmethes_cast_trigger(1, controller_is_caster=True, choose_remove=True, spell_countered=True)
        self.assertTrue(trig["resolves_before_spell"])
        self.assertTrue(trig["unaffected_by_counter"])
        self.assertTrue(trig["is_creature_now"])

        self.assertTrue(arixmethes_can_attack(slumber_counters=0, controlled_since_turn_began=True))
        self.assertFalse(arixmethes_can_attack(slumber_counters=0, controlled_since_turn_began=False))

    def test_p2_wire_b29_counter_eng_battlewagon_rulings(self) -> None:
        self.assertEqual(
            bespoke_battlewagon_gain_energy(0, is_creature=False, has_summoning_sickness=True)["energy"],
            2,
        )
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_gain_energy(0, is_creature=True, has_summoning_sickness=True)
        self.assertTrue(bespoke_battlewagon_tap_creature(2, target_is_creature=True)["target_tapped"])
        self.assertEqual(bespoke_battlewagon_draw(3)["cards_drawn"], 1)
        self.assertEqual(bespoke_battlewagon_animate_energy(4)["types_eot"], ("Artifact", "Creature"))
        self.assertTrue(bespoke_battlewagon_crew([{"id": "c1", "power": 4}])["crewed"])

    def test_p2_wire_b29_counter_eng_empowered_autogenerator_rulings(self) -> None:
        self.assertEqual(empowered_autogenerator_enter_state(), {"tapped": True, "counters": {"charge": 0}})
        res = empowered_autogenerator_activate(0, "u")
        self.assertEqual(res["charge_counters"], 1)
        self.assertEqual(res["mana_added"], 1)
        self.assertEqual(res["mana_pool"]["U"], 1)
        self.assertTrue(res["is_mana_ability"])
        self.assertFalse(res["uses_stack"])

    def test_p2_wire_b29_counter_eng_fractal_harness_rulings(self) -> None:
        not_cast = fractal_harness_etb(5, cast=False)
        self.assertEqual(not_cast["plus_one_counters"], 0)
        self.assertTrue(not_cast["dies_to_sba"])

        saved = fractal_harness_etb(0, cast=True, external_toughness_bonus=1)
        self.assertFalse(saved["dies_to_sba"])

        doubled = fractal_harness_double_counters(3, extra_counter_bonus=1, counter_multiplier=2)
        self.assertEqual(doubled["base_added"], 3)
        self.assertEqual(doubled["added"], 8)
        self.assertEqual(doubled["new_total"], 11)

        self.assertTrue(
            fractal_harness_equip(mana_available=2, target_is_creature=True, target_controlled_by_you=True)["attached"]
        )

    def test_p2_wire_b29_counter_eng_gavel_and_hamletback_rulings(self) -> None:
        counters = gavel_beginning_of_combat_trigger({"charge": 3}, is_your_turn=True)
        self.assertEqual(counters["charge"], 4)
        buff = gavel_static_buff(counters)
        self.assertEqual(buff["power_bonus"], 4)
        self.assertTrue(buff["double_strike"])
        self.assertEqual(buff["condition_kind"], GAVEL_DOUBLE_STRIKE_CONDITION_KIND)
        self.assertEqual(buff["condition_threshold"], GAVEL_DOUBLE_STRIKE_THRESHOLD)

        eq_rm = gavel_equip(counters, mode="remove_counter", counter_kind="charge")
        self.assertEqual(eq_rm["counters"]["charge"], 3)
        eq_mana = gavel_equip(counters, mode="mana", mana_available=3)
        self.assertEqual(eq_mana["mana_spent"], 3)

        lki = hamletback_goliath_etb_trigger(
            2,
            entering_is_self=False,
            entering_is_creature=True,
            entering_power=1,
            left_battlefield_lki_power=5,
        )
        self.assertTrue(lki["used_lki"])
        self.assertEqual(lki["added"], 5)
        self.assertEqual(lki["new_total"], 7)


if __name__ == "__main__":
    unittest.main()
