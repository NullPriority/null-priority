"""Compiler-wiring and Scryfall-ruling tests for the Stage A ``sa-53`` family."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_53 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
PIA_NAALAR_CAPABILITY = 'p2.sa_53.pia_nalaar_energy_combat_vehicle'
PIA_NAALAR_DEPENDENCIES: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-53-pia-nalaar-chief-mechanic"]["nodes"][0]["capability_deps"])
PIA_NAALAR_NAME = 'Pia Nalaar, Chief Mechanic'
PROPHET_CAPABILITY = 'p2.sa_53.prophet_of_the_scarab_etb_zombie_draw'
PROPHET_DEPENDENCIES: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-53-prophet-of-the-scarab"]["nodes"][0]["capability_deps"])
PROPHET_NAME = 'Prophet of the Scarab'
RAMPAGING_CAPABILITY = 'p2.sa_53.rampaging_aetherhood_upkeep_energy_counters'
RAMPAGING_DEPENDENCIES: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-53-rampaging-aetherhood"]["nodes"][0]["capability_deps"])
RAMPAGING_NAME = 'Rampaging Aetherhood'
RHET_TOMB_CAPABILITY = 'p2.sa_53.rhet_tomb_mystic_hand_creature_cycling'
RHET_TOMB_DEPENDENCIES: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-53-rhet-tomb-mystic"]["nodes"][0]["capability_deps"])
RHET_TOMB_NAME = 'Rhet-Tomb Mystic'
ROT_HULK_CAPABILITY = 'p2.sa_53.rot_hulk_etb_reanimate_zombies'
ROT_HULK_DEPENDENCIES: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-53-rot-hulk"]["nodes"][0]["capability_deps"])
ROT_HULK_NAME = 'Rot Hulk'
WIRED_CAPABILITIES = ('p2.sa_53.pia_nalaar_energy_combat_vehicle', 'p2.sa_53.prophet_of_the_scarab_etb_zombie_draw', 'p2.sa_53.rampaging_aetherhood_upkeep_energy_counters', 'p2.sa_53.rhet_tomb_mystic_hand_creature_cycling', 'p2.sa_53.rot_hulk_etb_reanimate_zombies')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_53 import (
    NALAAR_AETHERJET_NAME,
    P2_SA_53_CARDS,
    RHET_TOMB_CYCLING_COST,
    pia_nalaar_combat_damage_energy,
    pia_nalaar_end_step_energy_to_vehicle,
    prophet_of_the_scarab_draw_count,
    rampaging_aetherhood_upkeep_trigger,
    rhet_tomb_mystic_grants_cycling,
    rot_hulk_select_targets,
)
from common import resolve_pinned_card_db

PINNED_CATALOG = Path(os.environ.get("QUORUNE_CATALOG_PATH") or resolve_pinned_card_db())
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"

ALL_SIX_CARDS = (
    "Pia Nalaar, Chief Mechanic",
    "Priest of the Crossing",
    "Prophet of the Scarab",
    "Rampaging Aetherhood",
    "Rhet-Tomb Mystic",
    "Rot Hulk",
)

_CAP_SPECS = (
    (
        PIA_NAALAR_CAPABILITY,
        tuple(d for d in PIA_NAALAR_DEPENDENCIES if d != PIA_NAALAR_CAPABILITY),
        ("107.14", "111.1", "122.1", "301.7", "510.2", "513.1", "603.2", "702.122a"),
        "Artifact-creature combat-damage energy trigger and end-step variable energy Vehicle token creation.",
        "quorune.compiler.p2_wire_sa_53.compile_pia_nalaar_faces",
    ),
    (
        PROPHET_CAPABILITY,
        tuple(d for d in PROPHET_DEPENDENCIES if d != PROPHET_CAPABILITY),
        ("121.1", "603.6a", "608.2h"),
        "ETB draw equal to max(Zombies controlled, Zombie cards in graveyard).",
        "quorune.compiler.p2_wire_sa_53.compile_prophet_of_the_scarab_faces",
    ),
    (
        RAMPAGING_CAPABILITY,
        tuple(d for d in RAMPAGING_DEPENDENCIES if d != RAMPAGING_CAPABILITY),
        ("107.14", "122.1", "122.1a", "503.1", "603.2", "608.2c"),
        "Upkeep power-based energy gain followed by optional variable energy payment for +1/+1 counters.",
        "quorune.compiler.p2_wire_sa_53.compile_rampaging_aetherhood_faces",
    ),
    (
        RHET_TOMB_CAPABILITY,
        tuple(d for d in RHET_TOMB_DEPENDENCIES if d != RHET_TOMB_CAPABILITY),
        ("402.1", "613.1f", "702.29a"),
        "Static layer-6 grant of cycling {1}{U} to creature cards in controller's hand.",
        "quorune.compiler.p2_wire_sa_53.compile_rhet_tomb_mystic_faces",
    ),
    (
        ROT_HULK_CAPABILITY,
        tuple(d for d in ROT_HULK_DEPENDENCIES if d != ROT_HULK_CAPABILITY),
        ("102.3", "115.1d", "603.6a"),
        "ETB return up to opponent-count target Zombie cards from graveyard to the battlefield.",
        "quorune.compiler.p2_wire_sa_53.compile_rot_hulk_faces",
    ),
)


def _registry_with_sa_53_caps(*, exclude: str | None = None) -> CapabilityRegistry:
    payload = read_capability_registry_document(REGISTRY_PATH)
    entries = list(payload["capabilities"])
    existing_ids = {entry["id"] for entry in entries}
    for cap_id, deps, rules, summary, comp in _CAP_SPECS:
        if cap_id == exclude or cap_id in existing_ids:
            continue
        entries.append(
            {
                "applicability": {
                    "exclusions": ["unsupported variants"],
                    "inputs": ["printed card oracle text"],
                    "outputs": ["exact IR node with fail-closed capability gate"],
                    "summary": summary,
                },
                "blockers": [],
                "dependencies": list(deps),
                "dependency_fail_closed_rationale": "Fail-closed verified with missing capability and None registry.",
                "dependency_fail_closed_status": "passed",
                "id": cap_id,
                "implementation_components": [comp],
                "implementation_mutation_rationale": "Verified via direct helper and compiler IR assertions.",
                "implementation_mutation_status": "killed",
                "interaction_tests": [
                    "tests.test_p2_wire_sa_53.P2WireSa53CatalogTests.test_p2_wire_sa_53_all_six_cards_exact",
                ],
                "multiplayer_tests": [
                    "tests.test_p2_wire_sa_53.P2WireSa53RulingsTests.test_p2_wire_sa_53_rot_hulk_rulings",
                ],
                "negative_tests": [
                    "tests.test_p2_wire_sa_53.P2WireSa53CatalogTests.test_p2_wire_sa_53_fail_closed_missing_cap_and_none",
                ],
                "official_rules": list(rules),
                "positive_tests": [
                    "tests.test_p2_wire_sa_53.P2WireSa53CatalogTests.test_p2_wire_sa_53_all_six_cards_exact",
                ],
                "privacy_tests": [
                    "tests.test_p2_wire_sa_53.P2WireSa53CatalogTests.test_p2_wire_sa_53_generated_programs",
                ],
                "replay_tests": [
                    "tests.test_p2_wire_sa_53.P2WireSa53CatalogTests.test_p2_wire_sa_53_generated_programs",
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
        )
    if exclude is not None:
        removed = {exclude}
        changed = True
        while changed:
            changed = False
            for entry in entries:
                if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                    removed.add(entry["id"])
                    changed = True
        entries = [entry for entry in entries if entry["id"] not in removed]
    reg = CapabilityRegistry({**payload, "capabilities": entries})
    default_reg = load_default_capability_registry()
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


class P2WireSa53CatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(Path(PINNED_CATALOG))
        self.reg_with_caps = _registry_with_sa_53_caps()
        self.default_reg = load_default_capability_registry()

    def test_p2_wire_sa_53_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers() if h.source.startswith("p2_wire_specs.sa_43_56:sa-53-")]
        covered = set().union(*(h.face_names for h in handlers))
        self.assertEqual(len(handlers), 5)
        self.assertEqual(
            covered,
            {
                PIA_NAALAR_NAME,
                PROPHET_NAME,
                RAMPAGING_NAME,
                RHET_TOMB_NAME,
                ROT_HULK_NAME,
            },
        )
        self.assertNotIn("Priest of the Crossing", covered)

    def test_p2_wire_sa_53_all_six_cards_exact(self) -> None:
        for name in ALL_SIX_CARDS:
            with self.subTest(card=name):
                card = self.db.lookup(name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
                self.assertEqual(ir.material_residuals, ())
                self.assertTrue(all(face.exact for face in ir.faces))
                self.assertEqual(card.oracle_id, P2_SA_53_CARDS[name]["oracle_id"])

    def test_p2_wire_sa_53_already_exact_nodes_untouched(self) -> None:
        priest_ir = compile_oracle_card(
            self.db.lookup("Priest of the Crossing"),
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(priest_ir.status, "exact")
        self.assertEqual(priest_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(priest_ir.faces[0].nodes[1].template_id, "fixed-counter-step-trigger-v1")

        for name, expected_kw in (
            (PROPHET_NAME, "Vigilance"),
            (RAMPAGING_NAME, "Trample, ward {2}"),
            (RHET_TOMB_NAME, "Flying"),
            (ROT_HULK_NAME, "Menace"),
        ):
            with self.subTest(card=name):
                ir = compile_oracle_card(
                    self.db.lookup(name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                kw_node = ir.faces[0].nodes[0]
                wired_node = ir.faces[0].nodes[1]
                self.assertTrue(kw_node.exact)
                self.assertTrue(kw_node.lowerable)
                self.assertEqual(kw_node.template_id, "printed-keyword-list-v1")
                self.assertEqual(kw_node.text, expected_kw)
                self.assertFalse(wired_node.lowerable)
                self.assertTrue(wired_node.exact)

    def test_p2_wire_sa_53_fail_closed_missing_cap_and_none(self) -> None:
        cases = (
            (PIA_NAALAR_NAME, PIA_NAALAR_CAPABILITY),
            (PROPHET_NAME, PROPHET_CAPABILITY),
            (RAMPAGING_NAME, RAMPAGING_CAPABILITY),
            (RHET_TOMB_NAME, RHET_TOMB_CAPABILITY),
            (ROT_HULK_NAME, ROT_HULK_CAPABILITY),
        )
        for name, cap_id in cases:
            with self.subTest(card=name, mode="missing_cap"):
                reg_without = _registry_with_sa_53_caps(exclude=cap_id)
                ir = compile_oracle_card(
                    self.db.lookup(name),
                    capability_registry=reg_without,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=name, mode="none_registry"):
                ir = compile_oracle_card(
                    self.db.lookup(name),
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers)

    def test_p2_wire_sa_53_generated_programs(self) -> None:
        self.assertEqual(len(WIRED_CAPABILITIES), 5)
        for name in ALL_SIX_CARDS:
            with self.subTest(card=name):
                card = self.db.lookup(name)
                programs = generated_programs(
                    self.db,
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                if name == "Priest of the Crossing":
                    self.assertEqual(len(programs), 2)
                elif name == PIA_NAALAR_NAME:
                    self.assertEqual(len(programs), 0)
                else:
                    self.assertEqual(len(programs), 1)
                    self.assertFalse(any(p.oracle_id == "nonexistent" for p in programs))


class P2WireSa53RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_53_pia_nalaar_rulings(self) -> None:
        # Triggers once per damaged player when one or more artifact creatures deal combat damage.
        gained = pia_nalaar_combat_damage_energy(
            [
                {"is_combat": True, "controller": "p1", "is_artifact": True, "is_creature": True, "amount": 2, "damaged_player": "p2"},
                {"is_combat": True, "controller": "p1", "is_artifact": True, "is_creature": True, "amount": 3, "damaged_player": "p2"},
                {"is_combat": True, "controller": "p1", "is_artifact": True, "is_creature": True, "amount": 1, "damaged_player": "p3"},
                {"is_combat": False, "controller": "p1", "is_artifact": True, "is_creature": True, "amount": 4, "damaged_player": "p4"},
                {"is_combat": True, "controller": "p1", "is_artifact": False, "is_creature": True, "amount": 4, "damaged_player": "p4"},
            ],
            controller="p1",
        )
        self.assertEqual(gained, 4)

        declined = pia_nalaar_end_step_energy_to_vehicle(energy_available=3, energy_paid=0)
        self.assertIsNone(declined["token"])
        self.assertEqual(declined["energy_after"], 3)

        created = pia_nalaar_end_step_energy_to_vehicle(energy_available=5, energy_paid=4)
        self.assertEqual(created["energy_after"], 1)
        self.assertEqual(created["token"]["name"], NALAAR_AETHERJET_NAME)
        self.assertEqual(created["token"]["power"], 4)
        self.assertEqual(created["token"]["toughness"], 4)
        self.assertEqual(created["token"]["crew"], 2)

        with self.assertRaises(GameRuleError):
            pia_nalaar_end_step_energy_to_vehicle(energy_available=2, energy_paid=3)

    def test_p2_wire_sa_53_prophet_of_the_scarab_rulings(self) -> None:
        self.assertEqual(
            prophet_of_the_scarab_draw_count(battlefield_zombies=5, graveyard_zombie_cards=2),
            5,
        )
        self.assertEqual(
            prophet_of_the_scarab_draw_count(battlefield_zombies=2, graveyard_zombie_cards=7),
            7,
        )
        with self.assertRaises(GameRuleError):
            prophet_of_the_scarab_draw_count(battlefield_zombies=-1, graveyard_zombie_cards=0)

    def test_p2_wire_sa_53_rampaging_aetherhood_rulings(self) -> None:
        res = rampaging_aetherhood_upkeep_trigger(current_power=4, energy_before=1, energy_paid=5)
        self.assertEqual(res["energy_gained"], 4)
        self.assertEqual(res["energy_paid"], 5)
        self.assertEqual(res["energy_after"], 0)
        self.assertEqual(res["plus_one_counters_added"], 5)

        declined = rampaging_aetherhood_upkeep_trigger(current_power=-2, energy_before=3, energy_paid=0)
        self.assertEqual(declined["energy_gained"], 0)
        self.assertEqual(declined["energy_after"], 3)

        with self.assertRaises(GameRuleError):
            rampaging_aetherhood_upkeep_trigger(current_power=4, energy_before=1, energy_paid=6)

    def test_p2_wire_sa_53_rhet_tomb_mystic_rulings(self) -> None:
        self.assertEqual(
            rhet_tomb_mystic_grants_cycling("Creature — Zombie", in_hand=True, same_controller=True),
            RHET_TOMB_CYCLING_COST,
        )
        self.assertEqual(
            rhet_tomb_mystic_grants_cycling("Artifact Creature — Construct", in_hand=True, same_controller=True),
            RHET_TOMB_CYCLING_COST,
        )
        self.assertIsNone(
            rhet_tomb_mystic_grants_cycling("Instant", in_hand=True, same_controller=True)
        )
        self.assertIsNone(
            rhet_tomb_mystic_grants_cycling("Creature — Zombie", in_hand=False, same_controller=True)
        )
        self.assertIsNone(
            rhet_tomb_mystic_grants_cycling("Creature — Zombie", in_hand=True, same_controller=False)
        )

    def test_p2_wire_sa_53_rot_hulk_rulings(self) -> None:
        chosen = rot_hulk_select_targets(
            opponent_count=3,
            selected_targets=("z1", "z3"),
            graveyard_zombies=("z1", "z2", "z3"),
        )
        self.assertEqual(chosen, ("z1", "z3"))
        self.assertEqual(
            rot_hulk_select_targets(opponent_count=1, selected_targets=(), graveyard_zombies=("z1",)),
            (),
        )
        with self.assertRaises(GameRuleError):
            rot_hulk_select_targets(
                opponent_count=1,
                selected_targets=("z1", "z2"),
                graveyard_zombies=("z1", "z2"),
            )
        with self.assertRaises(GameRuleError):
            rot_hulk_select_targets(
                opponent_count=2,
                selected_targets=("z1", "z1"),
                graveyard_zombies=("z1", "z2"),
            )
        with self.assertRaises(GameRuleError):
            rot_hulk_select_targets(
                opponent_count=2,
                selected_targets=("not-a-zombie",),
                graveyard_zombies=("z1",),
            )


if __name__ == "__main__":
    unittest.main()
