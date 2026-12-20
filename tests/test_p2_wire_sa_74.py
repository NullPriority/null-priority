"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-74``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_74 import (
    CAP_SMIRKING_SPELLJACKER_ATTACK,
    CAP_SMIRKING_SPELLJACKER_ETB,
    CAP_VENGEFUL_REGROWTH,
    CAP_VIHAAN_GOLDWAKER,
    CAP_VOID_ATTENDANT,
    CAP_WE_RIDE_AT_DAWN,
    CAP_WINDING_WAY,
    resolve_smirking_spelljacker_attack,
    resolve_smirking_spelljacker_etb,
    resolve_vengeful_regrowth,
    resolve_vihaan_goldwaker_combat_trigger,
    resolve_void_attendant_activation,
    resolve_we_ride_at_dawn_trigger,
    resolve_winding_way,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_74_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        entry["dependencies"] = [dep for dep in entry.get("dependencies", ()) if dep not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSa74Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        self.assertIsNotNone(card, f"missing card {name}")
        return compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)

    # 1. Smirking Spelljacker -------------------------------------------------

    def test_p2_wire_sa_74_smirking_spelljacker_exact_and_fail_closed(self) -> None:
        ir = self._compile("Smirking Spelljacker", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 4)
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].exact)
        self.assertTrue(face.nodes[1].lowerable)
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[2].lowerable)
        self.assertTrue(face.nodes[3].exact)
        self.assertFalse(face.nodes[3].lowerable)
        self.assertEqual(face.residuals, ())
        card = self.db.lookup("Smirking Spelljacker")
        self.assertIsInstance(
            generated_programs(
                self.db,
                card,
                capability_registry=self.promoted_reg,
                capability_profile=PROFILE,
            ),
            list,
        )

        missing_reg = _registry_without(
            self.base_reg, CAP_SMIRKING_SPELLJACKER_ETB, CAP_SMIRKING_SPELLJACKER_ATTACK
        )
        blocked_ir = self._compile("Smirking Spelljacker", missing_reg)
        blockers = {b for r in blocked_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{CAP_SMIRKING_SPELLJACKER_ETB}", blockers)
        self.assertIn(f"capability:missing:{CAP_SMIRKING_SPELLJACKER_ATTACK}", blockers)

        none_ir = self._compile("Smirking Spelljacker", None)
        none_blockers = {b for r in none_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:{CAP_SMIRKING_SPELLJACKER_ETB}", none_blockers)
        self.assertIn(f"capability:{CAP_SMIRKING_SPELLJACKER_ATTACK}", none_blockers)

    def test_p2_wire_sa_74_smirking_spelljacker_rulings(self) -> None:
        exiled = resolve_smirking_spelljacker_etb(
            controller="p1",
            source_id="jacker-1",
            stack_spell={
                "id": "spell-1",
                "controller": "p2",
                "owner": "p2",
                "cant_be_countered": True,
                "has_x_in_mana_cost": True,
            },
        )
        self.assertTrue(exiled["bypassed_cant_be_countered"])
        self.assertFalse(exiled["countered"])
        self.assertFalse(exiled["resolved"])
        self.assertEqual(exiled["exiled_with"], "jacker-1")

        # Cannot exile own spell
        with self.assertRaises(ValueError):
            resolve_smirking_spelljacker_etb(
                controller="p1",
                source_id="jacker-1",
                stack_spell={"id": "own-1", "controller": "p1"},
            )

        # Intervening-if: no card exiled with this source -> does not trigger
        no_card = resolve_smirking_spelljacker_attack(
            controller="p1", source_id="jacker-1", exiled_card=None, cast_card=True
        )
        self.assertFalse(no_card["triggered"])

        linked = {"id": "spell-1", "exiled_with": "jacker-1", "has_x_in_mana_cost": True}
        # Cannot choose alternative cost
        with self.assertRaises(ValueError):
            resolve_smirking_spelljacker_attack(
                controller="p1",
                source_id="jacker-1",
                exiled_card=linked,
                cast_card=True,
                chosen_alternative_cost=True,
            )
        # X must be 0
        with self.assertRaises(ValueError):
            resolve_smirking_spelljacker_attack(
                controller="p1",
                source_id="jacker-1",
                exiled_card=linked,
                cast_card=True,
                chosen_x=3,
            )
        # Mandatory additional cost must be paid
        with self.assertRaises(ValueError):
            resolve_smirking_spelljacker_attack(
                controller="p1",
                source_id="jacker-1",
                exiled_card=linked,
                cast_card=True,
                has_mandatory_additional_cost=True,
                additional_costs_paid=False,
            )
        cast_res = resolve_smirking_spelljacker_attack(
            controller="p1",
            source_id="jacker-1",
            exiled_card=linked,
            cast_card=True,
            chosen_x=0,
        )
        self.assertTrue(cast_res["cast"])
        self.assertTrue(cast_res["ignored_type_timing"])
        self.assertTrue(cast_res["cast_during_resolution"])
        self.assertEqual(cast_res["x_value"], 0)
        self.assertIsNone(cast_res["exiled_with_after"])

    # 2. Vengeful Regrowth ----------------------------------------------------

    def test_p2_wire_sa_74_vengeful_regrowth_exact_and_fail_closed(self) -> None:
        ir = self._compile("Vengeful Regrowth", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertFalse(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].exact)
        self.assertTrue(face.nodes[1].lowerable)
        self.assertEqual(face.residuals, ())

        missing_reg = _registry_without(self.base_reg, CAP_VENGEFUL_REGROWTH)
        blocked_ir = self._compile("Vengeful Regrowth", missing_reg)
        blockers = {b for r in blocked_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{CAP_VENGEFUL_REGROWTH}", blockers)

    def test_p2_wire_sa_74_vengeful_regrowth_rulings(self) -> None:
        # 3 targeted, 2 exiled in response -> only 1 returns and 1 token is created
        res = resolve_vengeful_regrowth(
            controller="p1",
            target_ids=("l1", "l2", "l3"),
            graveyard=[{"id": "l2", "types": ("Land",)}],
        )
        self.assertEqual(res["returned_count"], 1)
        self.assertEqual(res["token_count"], 1)
        self.assertTrue(res["returned_lands"][0]["tapped"])
        tok = res["tokens_created"][0]
        self.assertEqual((tok["power"], tok["toughness"]), (4, 2))
        self.assertEqual(tok["colors"], ("G",))
        self.assertEqual(tok["subtypes"], ("Plant", "Warrior"))
        self.assertIn("reach", tok["keywords"])

        with self.assertRaises(ValueError):
            resolve_vengeful_regrowth(
                controller="p1",
                target_ids=("l1", "l2", "l3", "l4"),
                graveyard=[],
            )

    # 3. Vihaan, Goldwaker ----------------------------------------------------

    def test_p2_wire_sa_74_vihaan_goldwaker_exact_and_fail_closed(self) -> None:
        ir = self._compile("Vihaan, Goldwaker", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.residuals, ())

        missing_reg = _registry_without(self.base_reg, CAP_VIHAAN_GOLDWAKER)
        blocked_ir = self._compile("Vihaan, Goldwaker", missing_reg)
        blockers = {b for r in blocked_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{CAP_VIHAAN_GOLDWAKER}", blockers)

    def test_p2_wire_sa_74_vihaan_goldwaker_rulings(self) -> None:
        opp_turn = resolve_vihaan_goldwaker_combat_trigger(
            controller="p1", active_player="p2", permanents=[], accept=True
        )
        self.assertFalse(opp_turn["triggered"])

        res = resolve_vihaan_goldwaker_combat_trigger(
            controller="p1",
            active_player="p1",
            permanents=[
                {
                    "id": "tr1",
                    "controller": "p1",
                    "types": ("Artifact",),
                    "subtypes": ("Treasure",),
                    "base_power": 5,
                    "base_toughness": 5,
                    "plus1_counters": 2,
                    "power_modifier": 1,
                    "toughness_modifier": 0,
                },
                {
                    "id": "tr_opp",
                    "controller": "p2",
                    "types": ("Artifact",),
                    "subtypes": ("Treasure",),
                },
            ],
            accept=True,
        )
        self.assertEqual(res["animated_ids"], ["tr1"])
        tr = res["animated_permanents"][0]
        self.assertEqual((tr["base_power"], tr["base_toughness"]), (3, 3))
        self.assertEqual((tr["power"], tr["toughness"]), (6, 5))
        self.assertIn("Assassin", tr["subtypes"])
        self.assertIn("Construct", tr["subtypes"])
        self.assertIn("Creature", tr["types"])
        self.assertTrue(tr["is_outlaw"])
        self.assertTrue(tr["retains_abilities"])

    # 4. Void Attendant -------------------------------------------------------

    def test_p2_wire_sa_74_void_attendant_exact_and_fail_closed(self) -> None:
        ir = self._compile("Void Attendant", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.residuals, ())

        missing_reg = _registry_without(self.base_reg, CAP_VOID_ATTENDANT)
        blocked_ir = self._compile("Void Attendant", missing_reg)
        blockers = {b for r in blocked_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{CAP_VOID_ATTENDANT}", blockers)

    def test_p2_wire_sa_74_void_attendant_rulings(self) -> None:
        res = resolve_void_attendant_activation(
            controller="p1",
            exiled_cards=[
                {"id": "ex1", "owner": "p2", "face_down": False},
                {"id": "own1", "owner": "p1", "face_down": False},
            ],
            chosen_card_id="ex1",
        )
        self.assertTrue(res["cost_paid"])
        self.assertTrue(res["cost_unrespondable"])
        self.assertEqual(res["processed_card"]["zone"], "graveyard")
        self.assertEqual(res["processed_card"]["destination_owner"], "p2")
        tok = res["token_created"]
        self.assertEqual((tok["power"], tok["toughness"]), (1, 1))
        self.assertEqual(tok["colors"], ())
        self.assertEqual(tok["abilities"][0]["kind"], "mana_ability")
        self.assertFalse(tok["abilities"][0]["uses_stack"])

        # Face-down exile group random selection
        fd_res = resolve_void_attendant_activation(
            controller="p1",
            exiled_cards=[
                {"id": "fd1", "owner": "p2", "face_down": True, "exile_source_id": "s1", "exile_order": 1},
                {"id": "fd2", "owner": "p2", "face_down": True, "exile_source_id": "s1", "exile_order": 1},
                {"id": "fd3", "owner": "p2", "face_down": True, "exile_source_id": "s1", "exile_order": 2},
            ],
            chosen_face_down_group=("s1", 1),
            rng=random.Random(42),
        )
        self.assertIn(fd_res["processed_card"]["id"], {"fd1", "fd2"})

        with self.assertRaises(ValueError):
            resolve_void_attendant_activation(
                controller="p1",
                exiled_cards=[{"id": "fd1", "owner": "p2", "face_down": True, "exile_source_id": "s1", "exile_order": 1}],
                chosen_card_id="fd1",
            )

    # 5. We Ride at Dawn ------------------------------------------------------

    def test_p2_wire_sa_74_we_ride_at_dawn_exact_and_fail_closed(self) -> None:
        ir = self._compile("We Ride at Dawn", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.residuals, ())

        missing_reg = _registry_without(self.base_reg, CAP_WE_RIDE_AT_DAWN)
        blocked_ir = self._compile("We Ride at Dawn", missing_reg)
        blockers = {b for r in blocked_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{CAP_WE_RIDE_AT_DAWN}", blockers)

    def test_p2_wire_sa_74_we_ride_at_dawn_rulings(self) -> None:
        res = resolve_we_ride_at_dawn_trigger(
            enchantment_owner="p1",
            attacking_creatures=[
                # p1's commander controlled by p2 -> triggers!
                {"id": "cmd1", "is_commander": True, "commander_owner": "p1", "controller": "p2"},
                # p1's partner commander -> triggers second time!
                {"id": "cmd2", "is_commander": True, "commander_owner": "p1", "controller": "p1"},
                # p2's commander controlled by p1 -> does NOT trigger!
                {"id": "cmd_opp", "is_commander": True, "commander_owner": "p2", "controller": "p1"},
            ],
        )
        self.assertEqual(res["trigger_count"], 2)
        self.assertEqual(res["commander_ids"], ["cmd1", "cmd2"])
        tok = res["tokens_created"][0]
        self.assertEqual((tok["power"], tok["toughness"]), (1, 1))
        self.assertEqual(tok["colors"], ("R",))
        self.assertEqual(tok["subtypes"], ("Mercenary",))
        self.assertTrue(tok["abilities"][0]["sorcery_speed_only"])

    # 6. Winding Way ----------------------------------------------------------

    def test_p2_wire_sa_74_winding_way_exact_and_fail_closed(self) -> None:
        ir = self._compile("Winding Way", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 1)
        self.assertTrue(face.nodes[0].exact)
        self.assertFalse(face.nodes[0].lowerable)
        self.assertEqual(face.residuals, ())

        missing_reg = _registry_without(self.base_reg, CAP_WINDING_WAY)
        blocked_ir = self._compile("Winding Way", missing_reg)
        blockers = {b for r in blocked_ir.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{CAP_WINDING_WAY}", blockers)

    def test_p2_wire_sa_74_winding_way_rulings(self) -> None:
        res = resolve_winding_way(
            library_top_first=[
                {"id": "c1", "types": ("Artifact", "Creature")},
                {"id": "c2", "types": ("Land",)},
                {"id": "c3", "types": ("Instant",)},
                {"id": "c4", "types": ("Creature",)},
                {"id": "c5", "types": ("Creature",)},
            ],
            chosen_type="creature",
        )
        self.assertEqual([c["id"] for c in res["to_hand"]], ["c1", "c4"])
        self.assertEqual([c["id"] for c in res["to_graveyard"]], ["c2", "c3"])
        self.assertEqual([c["id"] for c in res["remaining_library"]], ["c5"])

        with self.assertRaises(ValueError):
            resolve_winding_way(library_top_first=[], chosen_type="artifact")


if __name__ == "__main__":
    unittest.main()
