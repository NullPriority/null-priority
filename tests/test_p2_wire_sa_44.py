"""Compiler-wiring and Scryfall-ruling tests for Stage A ``sa-44``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_44 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
WIRED_CAPABILITIES = ('p2.sa_44.lux_artillery_sunburst_and_end_step_damage', 'p2.sa_44.moxite_refinery_remove_x_modal_counters', 'p2.sa_44.planetary_annihilation_keep_six_lands_and_damage', 'p2.sa_44.solar_array_mana_next_artifact_sunburst', 'p2.sa_44.soul_of_windgrace_etb_or_attack_land_return', 'p2.sa_44.tekuthal_proliferate_twice_and_indestructible')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_44 import (
    LUX_ARTILLERY_CAPABILITY,
    LUX_ARTILLERY_DEPS,
    LUX_ARTILLERY_NAME,
    MOXITE_REFINERY_CAPABILITY,
    MOXITE_REFINERY_DEPS,
    MOXITE_REFINERY_NAME,
    P2_SA_44_CARDS,
    PLANETARY_ANNIHILATION_CAPABILITY,
    PLANETARY_ANNIHILATION_DEPS,
    PLANETARY_ANNIHILATION_NAME,
    SOLAR_ARRAY_CAPABILITY,
    SOLAR_ARRAY_DEPS,
    SOLAR_ARRAY_NAME,
    SOUL_OF_WINDGRACE_CAPABILITY,
    SOUL_OF_WINDGRACE_DEPS,
    SOUL_OF_WINDGRACE_NAME,
    TEKUTHAL_CAPABILITY,
    TEKUTHAL_DEPS,
    TEKUTHAL_NAME,
    apply_sunburst_entry_counters,
    lux_artillery_cast_trigger,
    lux_artillery_end_step_resolve,
    lux_artillery_end_step_should_trigger,
    lux_artillery_total_counters,
    moxite_refinery_activate,
    planetary_annihilation_resolve,
    solar_array_activate_mana,
    solar_array_consume_on_spell_cast,
    soul_of_windgrace_resolve_land_return,
    soul_of_windgrace_trigger_count,
    sunburst_color_count,
    tekuthal_activate_indestructible,
    tekuthal_proliferate_count,
    tekuthal_proliferate_step,
)
from common import resolve_pinned_card_db

PINNED_CATALOG = Path(os.environ.get("QUORUNE_CATALOG_PATH") or resolve_pinned_card_db())
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"

ALL_SIX_CARDS = (
    LUX_ARTILLERY_NAME,
    MOXITE_REFINERY_NAME,
    PLANETARY_ANNIHILATION_NAME,
    SOLAR_ARRAY_NAME,
    SOUL_OF_WINDGRACE_NAME,
    TEKUTHAL_NAME,
)

_CAP_SPECS = (
    (
        LUX_ARTILLERY_CAPABILITY,
        tuple(d for d in LUX_ARTILLERY_DEPS if d != LUX_ARTILLERY_CAPABILITY),
        ("120.3a", "603.2", "603.3", "603.4", "702.44a", "702.44c"),
        "Artifact-creature cast trigger granting sunburst and end-step intervening-if 30-counter 10-damage trigger.",
        "quorune.compiler.p2_wire_sa_44.compile_lux_artillery_faces",
    ),
    (
        MOXITE_REFINERY_CAPABILITY,
        tuple(d for d in MOXITE_REFINERY_DEPS if d != MOXITE_REFINERY_CAPABILITY),
        ("107.3a", "122.1a", "307.5", "602.2b", "700.2a"),
        "Sorcery-speed remove-X-counters modal activated ability placing charge or +1/+1 counters.",
        "quorune.compiler.p2_wire_sa_44.compile_moxite_refinery_faces",
    ),
    (
        PLANETARY_ANNIHILATION_CAPABILITY,
        tuple(d for d in PLANETARY_ANNIHILATION_DEPS if d != PLANETARY_ANNIHILATION_CAPABILITY),
        ("101.4", "120.3e", "608.2c", "701.21a"),
        "Each player chooses six lands they control, sacrifices the rest, then 6 damage to each creature.",
        "quorune.compiler.p2_wire_sa_44.compile_planetary_annihilation_faces",
    ),
    (
        SOLAR_ARRAY_CAPABILITY,
        tuple(d for d in SOLAR_ARRAY_DEPS if d != SOLAR_ARRAY_CAPABILITY),
        ("105.1", "106.1a", "603.7", "605.1a", "702.44a", "702.44b", "702.44c"),
        "Any-color mana ability granting sunburst to the next artifact spell cast this turn.",
        "quorune.compiler.p2_wire_sa_44.compile_solar_array_faces",
    ),
    (
        SOUL_OF_WINDGRACE_CAPABILITY,
        tuple(d for d in SOUL_OF_WINDGRACE_DEPS if d != SOUL_OF_WINDGRACE_CAPABILITY),
        ("110.5b", "404.1", "508.4", "603.6a", "608.2d"),
        "ETB-or-attack trigger optionally putting a land card from any graveyard onto the battlefield tapped.",
        "quorune.compiler.p2_wire_sa_44.compile_soul_of_windgrace_faces",
    ),
    (
        TEKUTHAL_CAPABILITY,
        tuple(d for d in TEKUTHAL_DEPS if d != TEKUTHAL_CAPABILITY),
        ("107.4f", "122.1b", "614.1a", "614.5", "701.34a", "701.34b", "704.5q"),
        "Proliferate-twice replacement effect and {1}{U/P}{U/P} remove-3-counters indestructible counter ability.",
        "quorune.compiler.p2_wire_sa_44.compile_tekuthal_faces",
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
            "tests.test_p2_wire_sa_44.P2WireSa44CatalogTests.test_p2_wire_sa_44_all_six_cards_exact"
        ],
        "multiplayer_tests": [
            "tests.test_p2_wire_sa_44.P2WireSa44RulingsTests.test_p2_wire_sa_44_planetary_annihilation_rules"
        ],
        "negative_tests": [
            "tests.test_p2_wire_sa_44.P2WireSa44CatalogTests.test_p2_wire_sa_44_fail_closed_missing_cap_and_none_registry"
        ],
        "official_rules": list(official_rules),
        "positive_tests": [
            "tests.test_p2_wire_sa_44.P2WireSa44CatalogTests.test_p2_wire_sa_44_all_six_cards_exact"
        ],
        "privacy_tests": [
            "tests.test_p2_wire_sa_44.P2WireSa44CatalogTests.test_p2_wire_sa_44_generated_programs"
        ],
        "replay_tests": [
            "tests.test_p2_wire_sa_44.P2WireSa44CatalogTests.test_p2_wire_sa_44_generated_programs"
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


class P2WireSa44CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_CATALOG)
        cls.reg_with_caps = _registry_with_caps()
        cls.reg_without_caps = _registry_without_caps()

    def test_p2_wire_sa_44_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source.startswith("p2_wire_specs.sa_43_56:sa-44-")]
        claimed = {name for h in handlers for name in h.face_names}
        self.assertEqual(claimed, set(ALL_SIX_CARDS))

    def test_p2_wire_sa_44_oracle_ids_match_catalog(self) -> None:
        for name in ALL_SIX_CARDS:
            record = self.db.lookup(name)
            self.assertEqual(record.oracle_id, P2_SA_44_CARDS[name].oracle_id, name)

    def test_p2_wire_sa_44_all_six_cards_exact(self) -> None:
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

    def test_p2_wire_sa_44_already_exact_nodes_untouched(self) -> None:
        soul = compile_oracle_card(
            self.db.lookup(SOUL_OF_WINDGRACE_NAME),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(soul.nodes[1].template_id, "gain-life-controller-v1")
        self.assertEqual(soul.nodes[2].template_id, "draw-controller-v1")
        self.assertEqual(soul.nodes[3].template_id, "fixed-source-characteristic-tap-sequence-v1")
        self.assertTrue(all(n.lowerable for n in soul.nodes[1:]))

        tek = compile_oracle_card(
            self.db.lookup(TEKUTHAL_NAME),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        ).faces[0]
        self.assertEqual(tek.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(tek.nodes[0].lowerable)

    def test_p2_wire_sa_44_fail_closed_missing_cap_and_none_registry(self) -> None:
        for name in ALL_SIX_CARDS:
            cap_id = P2_SA_44_CARDS[name].capability
            record = self.db.lookup(name)

            ir_missing = compile_oracle_card(
                record,
                capability_registry=self.reg_without_caps,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", name)
            blockers_missing = {b for r in ir_missing.material_residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing, name)

            ir_none = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", name)
            blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none, name)

    def test_p2_wire_sa_44_generated_programs(self) -> None:
        soul_record = self.db.lookup(SOUL_OF_WINDGRACE_NAME)
        soul_programs = generated_programs(
            self.db,
            soul_record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(len(soul_programs), 3)
        self.assertTrue(all(p.oracle_id == P2_SA_44_CARDS[SOUL_OF_WINDGRACE_NAME].oracle_id for p in soul_programs))

        tek_record = self.db.lookup(TEKUTHAL_NAME)
        tek_programs = generated_programs(
            self.db,
            tek_record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(len(tek_programs), 2)
        self.assertTrue(all(p.oracle_id == P2_SA_44_CARDS[TEKUTHAL_NAME].oracle_id for p in tek_programs))


class P2WireSa44RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_44_sunburst_and_lux_artillery_rulings(self) -> None:
        # Colorless is not a color; distinct colors only.
        self.assertEqual(sunburst_color_count(["W", "U", "C", "U", "R"]), 3)
        # Multiple sunburst instances work separately.
        self.assertEqual(
            lux_artillery_cast_trigger(
                spell_types=["artifact", "creature"],
                existing_sunburst_instances=1,
                lux_copies=2,
            ),
            3,
        )
        self.assertEqual(
            lux_artillery_cast_trigger(
                spell_types=["artifact"],
                existing_sunburst_instances=0,
                lux_copies=1,
            ),
            0,
        )
        # Artifact creature counted once.
        perms = [
            {"controller": "p1", "types": ["artifact", "creature"], "counters": {"+1/+1": 29}},
        ]
        self.assertEqual(lux_artillery_total_counters(perms, "p1"), 29)
        self.assertFalse(lux_artillery_end_step_should_trigger(perms, "p1"))
        perms_30 = [
            {"controller": "p1", "types": ["artifact", "creature"], "counters": {"+1/+1": 30}},
        ]
        self.assertTrue(lux_artillery_end_step_should_trigger(perms_30, "p1"))
        self.assertEqual(lux_artillery_end_step_resolve(perms_30, "p1", ["p1", "p2", "p3"]), {"p2": 10, "p3": 10})
        # Fallen below 30 on resolution -> does nothing.
        self.assertEqual(lux_artillery_end_step_resolve(perms, "p1", ["p1", "p2", "p3"]), {})

    def test_p2_wire_sa_44_solar_array_rulings(self) -> None:
        act = solar_array_activate_mana("G")
        self.assertEqual(act["mana_added"], "G")
        self.assertTrue(act["pending_sunburst_grant"])
        with self.assertRaises(GameRuleError):
            solar_array_activate_mana("C")

        # Non-artifact spell does not consume pending grants.
        non_art = solar_array_consume_on_spell_cast(
            pending_grants=2,
            spell_types=["creature"],
            actual_mana_spent=["W", "U", "B"],
        )
        self.assertEqual(non_art["remaining_grants"], 2)
        self.assertIsNone(non_art["entry_counters"])

        # Two Solar Array grants + artifact creature with 3 colors -> 6 +1/+1 counters.
        art_cre = solar_array_consume_on_spell_cast(
            pending_grants=2,
            spell_types=["artifact", "creature"],
            actual_mana_spent=["W", "U", "B", "C"],
        )
        self.assertEqual(art_cre["remaining_grants"], 0)
        self.assertEqual(art_cre["entry_counters"]["counter_kind"], "+1/+1")
        self.assertEqual(art_cre["entry_counters"]["count"], 6)

        # Noncreature artifact gets charge counters.
        art_non = apply_sunburst_entry_counters(
            is_creature=False,
            sunburst_instances=1,
            actual_mana_spent=["R", "G", "C"],
        )
        self.assertEqual(art_non["counter_kind"], "charge")
        self.assertEqual(art_non["count"], 2)

    def test_p2_wire_sa_44_moxite_refinery_rules(self) -> None:
        res = moxite_refinery_activate(
            controller="p1",
            is_active_player=True,
            is_main_phase_empty_stack=True,
            source_tapped=False,
            generic_mana_paid=2,
            counter_source_controller="p1",
            counter_source_types=["artifact"],
            counter_source_available=4,
            remove_x=3,
            mode="charge",
            target_types=["artifact"],
        )
        self.assertEqual(res, {"counter_kind": "charge", "count": 3, "tapped_source": True})
        with self.assertRaises(GameRuleError):
            moxite_refinery_activate(
                controller="p1",
                is_active_player=False,
                is_main_phase_empty_stack=True,
                source_tapped=False,
                generic_mana_paid=2,
                counter_source_controller="p1",
                counter_source_types=["artifact"],
                counter_source_available=4,
                remove_x=1,
                mode="plus_one",
                target_types=["creature"],
            )

    def test_p2_wire_sa_44_planetary_annihilation_rules(self) -> None:
        res = planetary_annihilation_resolve(
            players_order=["p1", "p2"],
            lands_by_player={
                "p1": ["l1", "l2", "l3", "l4", "l5", "l6", "l7", "l8"],
                "p2": ["m1", "m2", "m3"],
            },
            chosen_keep_by_player={
                "p1": ["l1", "l2", "l3", "l4", "l5", "l6"],
                "p2": ["m1", "m2", "m3"],
            },
            creatures=["c1", "c2"],
        )
        self.assertEqual(res["sacrificed_lands"]["p1"], ("l7", "l8"))
        self.assertEqual(res["sacrificed_lands"]["p2"], ())
        self.assertEqual(res["creature_damage"], {"c1": 6, "c2": 6})

    def test_p2_wire_sa_44_soul_of_windgrace_rulings(self) -> None:
        # Enters attacking triggers ONLY ONCE.
        self.assertEqual(soul_of_windgrace_trigger_count(enters=True, attacks=True, entered_attacking=True), 1)
        self.assertEqual(soul_of_windgrace_trigger_count(enters=True, attacks=False), 1)
        self.assertEqual(soul_of_windgrace_trigger_count(enters=False, attacks=True), 1)

        # Optional land return from any graveyard, tapped, under controller.
        self.assertIsNone(soul_of_windgrace_resolve_land_return(controller="p1", graveyard_cards=[], chosen_card_id=None))
        ret = soul_of_windgrace_resolve_land_return(
            controller="p1",
            graveyard_cards=[{"card_id": "opp_fetch", "owner": "p2", "types": ["land"]}],
            chosen_card_id="opp_fetch",
        )
        self.assertEqual(
            ret,
            {
                "card_id": "opp_fetch",
                "from_owner": "p2",
                "to_zone": "battlefield",
                "controller": "p1",
                "tapped": True,
            },
        )

    def test_p2_wire_sa_44_tekuthal_rulings(self) -> None:
        self.assertEqual(tekuthal_proliferate_count(1, tekuthal_copies=1), 2)
        self.assertEqual(tekuthal_proliferate_count(1, tekuthal_copies=2), 4)

        # Choosing zero permanents and zero players is legal and triggers proliferate.
        zero_step = tekuthal_proliferate_step(
            battlefield_permanents={"p": {"+1/+1": 1}},
            players={"p1": {"poison": 2}},
        )
        self.assertTrue(zero_step["triggered_proliferate"])

        # All counter kinds on chosen permanent increase; +1/+1 and -1/-1 cancel in pairs (CR 704.5q).
        step = tekuthal_proliferate_step(
            battlefield_permanents={"a": {"+1/+1": 1, "-1/-1": 1, "charge": 2}},
            players={"p2": {"poison": 3}},
            chosen_permanents=["a"],
            chosen_players=["p2"],
        )
        self.assertEqual(step["permanents"]["a"], {"charge": 3})
        self.assertEqual(step["players"]["p2"], {"poison": 4})

        # Indestructible activation: cannot remove from Tekuthal itself.
        ok = tekuthal_activate_indestructible(
            controller="p1",
            source_id="tek",
            generic_mana_paid=1,
            phyrexian_payments=["U", "2_life"],
            removals=[{"permanent_id": "art1", "controller": "p1", "types": ["artifact"], "amount": 3, "available": 3}],
        )
        self.assertEqual(ok["blue_paid"], 1)
        self.assertEqual(ok["life_paid"], 2)
        self.assertTrue(ok["indestructible_counter_added"])
        with self.assertRaises(GameRuleError):
            tekuthal_activate_indestructible(
                controller="p1",
                source_id="tek",
                generic_mana_paid=1,
                phyrexian_payments=["2_life", "2_life"],
                removals=[{"permanent_id": "tek", "controller": "p1", "types": ["creature"], "amount": 3, "available": 3}],
            )


if __name__ == "__main__":
    unittest.main()
