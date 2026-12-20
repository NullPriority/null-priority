"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-67``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_67 import (
    CAP_FROGANTUA_LOST,
    CAP_FROGANTUA_MILL,
    CAP_OVERCLOCKED_DOUBLE,
    CAP_OVERCLOCKED_EXCESS,
    CAP_RAZORFIELD_ATTACK,
    CAP_RAZORFIELD_RECONFIGURE,
    CAP_SALVATION_UNEARTH,
    CAP_SATYA_ATTACK,
    CAP_SELECTIVE_OBLITERATION,
    compute_rampant_frogantua_bonus,
    resolve_overclocked_electromancer_double_power,
    resolve_overclocked_electromancer_excess_energy,
    resolve_rampant_frogantua_combat_mill,
    resolve_razorfield_reconfigure,
    resolve_razorfield_ripper_attack,
    resolve_salvation_colossus_unearth,
    resolve_satya_attack_trigger,
    resolve_selective_obliteration,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_67_capabilities.json")
PROFILE = "commander_review"

EXPECTED_WIRED = {
    "Overclocked Electromancer": (
        (1, CAP_OVERCLOCKED_DOUBLE),
        (2, CAP_OVERCLOCKED_EXCESS),
    ),
    "Rampant Frogantua": (
        (1, CAP_FROGANTUA_LOST),
        (2, CAP_FROGANTUA_MILL),
    ),
    "Razorfield Ripper": (
        (0, CAP_RAZORFIELD_ATTACK),
        (1, CAP_RAZORFIELD_RECONFIGURE),
    ),
    "Salvation Colossus": (
        (2, CAP_SALVATION_UNEARTH),
    ),
    "Satya, Aetherflux Genius": (
        (1, CAP_SATYA_ATTACK),
    ),
    "Selective Obliteration": (
        (0, CAP_SELECTIVE_OBLITERATION),
    ),
}

PRESERVED_EXACT = {
    "Overclocked Electromancer": {0: "fixed-counter-step-trigger-v1"},
    "Rampant Frogantua": {0: "printed-keyword-list-v1"},
    "Salvation Colossus": {
        0: "printed-keyword-list-v1",
        1: "fixed-typed-effect-public-attack-trigger-v1",
    },
    "Satya, Aetherflux Genius": {0: "printed-keyword-list-v1"},
}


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
        if entry["id"] in existing_ids:
            continue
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
            caps.append(promoted)
        else:
            caps[entry["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without_cap(base: CapabilityRegistry, cap_id: str) -> CapabilityRegistry:
    raw = _load_raw_registry()
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSA67Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(PINNED_DB)
        self.base_reg = load_default_capability_registry()
        self.wired_reg = _registry_with_fragment_caps(self.base_reg)

    def test_p2_wire_sa_67_all_cards_exact_with_caps(self) -> None:
        for card_name, expected_nodes in EXPECTED_WIRED.items():
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.wired_reg,
                capability_profile=PROFILE,
            )
            face = ir.faces[0]
            self.assertEqual(face.residuals, (), f"{card_name} had residuals: {face.residuals}")
            self.assertTrue(all(n.exact for n in face.nodes), f"{card_name} had non-exact node")
            for idx, cap_id in expected_nodes:
                node = face.nodes[idx]
                self.assertFalse(node.lowerable)
                self.assertIn(cap_id, node.capability_dependencies)
            for idx, template_id in PRESERVED_EXACT.get(card_name, {}).items():
                self.assertEqual(face.nodes[idx].template_id, template_id)
            programs = generated_programs(
                self.db,
                card,
                capability_registry=self.wired_reg,
                capability_profile=PROFILE,
            )
            self.assertIsInstance(programs, list)

    def test_p2_wire_sa_67_fail_closed_without_caps_or_none(self) -> None:
        for card_name, expected_nodes in EXPECTED_WIRED.items():
            card = self.db.lookup(card_name)
            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile=PROFILE,
            )
            self.assertNotEqual(ir_none.status, "exact")
            none_blockers = {
                b for f in ir_none.faces for r in f.residuals for b in r.blockers
            }
            for _idx, cap_id in expected_nodes:
                ir_missing = compile_oracle_card(
                    card,
                    capability_registry=_registry_without_cap(self.base_reg, cap_id),
                    capability_profile=PROFILE,
                )
                self.assertNotEqual(ir_missing.status, "exact", msg=f"{card_name}:{cap_id}")
                missing_blockers = {
                    b for f in ir_missing.faces for r in f.residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)
                self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_67_rulings_overclocked_electromancer(self) -> None:
        self.assertEqual(resolve_overclocked_electromancer_double_power(2), 2)
        self.assertEqual(resolve_overclocked_electromancer_double_power(5), 5)
        self.assertEqual(
            resolve_overclocked_electromancer_excess_energy(6, 3, to_creature=True),
            3,
        )
        self.assertEqual(
            resolve_overclocked_electromancer_excess_energy(6, 3, to_creature=False),
            0,
        )
        self.assertEqual(
            resolve_overclocked_electromancer_excess_energy(2, 0, to_creature=True),
            0,
        )

    def test_p2_wire_sa_67_rulings_rampant_frogantua(self) -> None:
        self.assertEqual(
            compute_rampant_frogantua_bonus(
                [
                    {"id": "p1", "has_lost": False},
                    {"id": "p2", "has_lost": True, "reason": "conceded_before_etb"},
                    {"id": "p3", "has_lost": True, "reason": "poison"},
                ]
            ),
            (20, 20),
        )
        short_lib = [{"id": "c1", "types": ("land",)}, {"id": "c2", "types": ("creature",)}]
        short_res = resolve_rampant_frogantua_combat_mill(
            3, short_lib, choose_to_mill=True, land_ids_to_put=("c1",)
        )
        self.assertFalse(short_res["can_mill"])
        self.assertEqual(short_res["milled"], ())
        self.assertEqual(len(short_res["remaining_library"]), 2)

        lib = [
            {"id": "l1", "types": ("land",)},
            {"id": "c1", "types": ("creature",)},
            {"id": "l2", "types": ("artifact", "land")},
            {"id": "s1", "types": ("sorcery",)},
        ]
        res = resolve_rampant_frogantua_combat_mill(
            3, lib, choose_to_mill=True, land_ids_to_put=("l1", "l2", "c1")
        )
        self.assertTrue(res["can_mill"])
        self.assertEqual(len(res["milled"]), 3)
        self.assertEqual([c["id"] for c in res["lands_entered_tapped"]], ["l1", "l2"])

    def test_p2_wire_sa_67_rulings_razorfield_ripper(self) -> None:
        self.assertFalse(resolve_razorfield_ripper_attack(2, is_self_or_equipped=False)["triggered"])
        atk = resolve_razorfield_ripper_attack(2, is_self_or_equipped=True)
        self.assertEqual(atk["new_energy"], 3)
        self.assertEqual((atk["power_bonus"], atk["toughness_bonus"]), (3, 3))

        att = resolve_razorfield_reconfigure(
            "attach", "energy", energy_available=3, target_creature_id="bear-1"
        )
        self.assertTrue(att["resolved"])
        self.assertFalse(att["is_creature"])
        self.assertFalse(att["is_equip_ability"])
        self.assertEqual(att["energy_spent"], 3)

        still_crit = resolve_razorfield_reconfigure(
            "attach",
            "mana",
            mana_available=2,
            target_creature_id="bear-1",
            source_is_still_creature=True,
        )
        self.assertTrue(still_crit["resolved"])
        self.assertIsNone(still_crit["attached_to"])
        self.assertTrue(still_crit["is_creature"])

        unatt = resolve_razorfield_reconfigure(
            "unattach", "mana", mana_available=2, source_is_attached=True
        )
        self.assertTrue(unatt["resolved"])
        self.assertTrue(unatt["is_creature"])

    def test_p2_wire_sa_67_rulings_salvation_colossus(self) -> None:
        self.assertFalse(
            resolve_salvation_colossus_unearth(8, in_graveyard=False)["resolved"]
        )
        self.assertFalse(
            resolve_salvation_colossus_unearth(7, in_graveyard=True)["resolved"]
        )
        res = resolve_salvation_colossus_unearth(10, in_graveyard=True)
        self.assertTrue(res["resolved"])
        self.assertFalse(res["is_spell_cast"])
        self.assertTrue(res["gains_haste"])
        self.assertTrue(res["delayed_exile_next_end_step"])
        self.assertTrue(res["leave_battlefield_replacement_exile"])
        self.assertEqual(res["remaining_energy"], 2)

    def test_p2_wire_sa_67_rulings_satya_aetherflux_genius(self) -> None:
        no_tgt = resolve_satya_attack_trigger(1, None)
        self.assertFalse(no_tgt["token_created"])
        self.assertEqual(no_tgt["new_energy"], 3)

        tok_tgt = resolve_satya_attack_trigger(1, {"name": "Token", "is_token": True, "mana_value": 2})
        self.assertFalse(tok_tgt["token_created"])
        self.assertEqual(tok_tgt["new_energy"], 3)

        paid = resolve_satya_attack_trigger(
            2,
            {"name": "Hydra", "is_token": False, "mana_value": 3},
            defending_target="opponent-2",
            pay_energy_at_end_step=True,
        )
        self.assertTrue(paid["token_created"])
        self.assertEqual(paid["token"]["x_in_mana_cost"], 0)
        self.assertEqual(paid["token"]["defending_target"], "opponent-2")
        self.assertFalse(paid["token_sacrificed_at_end_step"])
        self.assertEqual(paid["remaining_energy_after_end_step"], 1)

        unpaid = resolve_satya_attack_trigger(
            0,
            {"name": "Colossus", "is_token": False, "mana_value": 8},
            pay_energy_at_end_step=True,
        )
        self.assertTrue(unpaid["token_sacrificed_at_end_step"])
        self.assertEqual(unpaid["remaining_energy_after_end_step"], 2)

    def test_p2_wire_sa_67_rulings_selective_obliteration(self) -> None:
        res = resolve_selective_obliteration(
            ["p1", "p2"],
            {"p1": "U", "p2": "G"},
            [
                {"id": "land", "controller": "p1", "colors": ()},
                {"id": "p1_u", "controller": "p1", "colors": ("U",)},
                {"id": "p1_g", "controller": "p1", "colors": ("G",)},
                {"id": "p1_ug", "controller": "p1", "colors": ("U", "G")},
                {"id": "p2_g", "controller": "p2", "colors": ("G",)},
            ],
        )
        self.assertEqual(res["kept_ids"], ("land", "p1_u", "p2_g"))
        self.assertEqual(res["exiled_ids"], ("p1_g", "p1_ug"))
