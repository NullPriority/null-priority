"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-78``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_78 import (
    CAP_CRAIG_BOONE_ATTACK,
    CAP_CURIE_COPY,
    CAP_CURIE_DRAW,
    CAP_DESDEMONA_ESCAPE,
    CAP_DIAMOND_CITY_MOVE,
    CAP_DOGMEAT_ETB,
    CURIE_GRANTED_TRIGGER_TEXT,
    resolve_craig_boone_attack_and_reflexive,
    resolve_curie_become_copy,
    resolve_curie_combat_damage_draw,
    resolve_desdemona_grant_escape,
    resolve_diamond_city_move_shield_counter,
    resolve_dogmeat_etb_mill_return,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_78_capabilities.json")
PROFILE = "commander_review"

EXPECTED_WIRED = {
    "Craig Boone, Novac Guard": (
        (1, CAP_CRAIG_BOONE_ATTACK),
    ),
    "Curie, Emergent Intelligence": (
        (0, CAP_CURIE_DRAW),
        (1, CAP_CURIE_COPY),
    ),
    "Desdemona, Freedom's Edge": (
        (1, CAP_DESDEMONA_ESCAPE),
    ),
    "Diamond City": (
        (2, CAP_DIAMOND_CITY_MOVE),
    ),
    "Dogmeat, Ever Loyal": (
        (0, CAP_DOGMEAT_ETB),
    ),
}

PRESERVED_EXACT = {
    "Craig Boone, Novac Guard": {0: "printed-keyword-list-v1"},
    "Desdemona, Freedom's Edge": {0: "printed-keyword-list-v1"},
    "Diamond City": {
        0: "fixed-self-entry-counter-v1",
        1: "activated-mana-fixed-output-v1",
    },
    "Dogmeat, Ever Loyal": {1: "fixed-typed-effect-public-attack-trigger-v1"},
    "Duchess, Wayward Tavernkeep": {
        0: "fixed-counter-public-damage-trigger-v1",
        1: "create-fixed-junk-token-v1",
    },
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
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["official_rules"] = list(entry["official_rules"])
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


def _registry_without_cap(base: CapabilityRegistry, missing_id: str) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        if entry["id"] in existing_ids or entry["id"] == missing_id:
            continue
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["official_rules"] = list(entry["official_rules"])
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
    removed = {missing_id}
    entries_list = caps if isinstance(caps, list) else list(caps.values())
    changed = True
    while changed:
        changed = False
        for entry in entries_list:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    if isinstance(caps, list):
        raw["capabilities"] = [entry for entry in caps if entry["id"] not in removed]
    else:
        raw["capabilities"] = {k: v for k, v in caps.items() if k not in removed}
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSA78Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.trusted_registry = _registry_with_fragment_caps(cls.base_registry)

    def test_p2_wire_sa_78_all_cards_exact_with_caps(self) -> None:
        for name, specs in EXPECTED_WIRED.items():
            card = self.db.lookup(name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.trusted_registry,
                capability_profile=PROFILE,
            )
            face = ir.faces[0]
            self.assertFalse(face.residuals, msg=f"{name} had unexpected residuals: {face.residuals}")
            for idx, node in enumerate(face.nodes):
                self.assertTrue(node.exact, msg=f"{name}[{idx}] not exact")
            for idx, cap_id in specs:
                node = face.nodes[idx]
                self.assertFalse(node.lowerable, msg=f"{name}[{idx}] must stay lowerable=False")
                self.assertIn(cap_id, node.capability_dependencies)
            for idx, tpl in PRESERVED_EXACT.get(name, {}).items():
                self.assertEqual(face.nodes[idx].template_id, tpl)
            progs = generated_programs(
                self.db,
                card,
                capability_registry=self.trusted_registry,
                capability_profile=PROFILE,
            )
            self.assertIsInstance(progs, list)

        duchess = compile_oracle_card(
            self.db.lookup("Duchess, Wayward Tavernkeep"),
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
        )
        d_face = duchess.faces[0]
        self.assertFalse(d_face.residuals)
        for idx, tpl in PRESERVED_EXACT["Duchess, Wayward Tavernkeep"].items():
            self.assertEqual(d_face.nodes[idx].template_id, tpl)
            self.assertTrue(d_face.nodes[idx].exact)

    def test_p2_wire_sa_78_fail_closed_without_caps_or_none(self) -> None:
        for name, specs in EXPECTED_WIRED.items():
            card = self.db.lookup(name)
            for idx, cap_id in specs:
                reg_missing = _registry_without_cap(self.base_registry, cap_id)
                ir_missing = compile_oracle_card(
                    card,
                    capability_registry=reg_missing,
                    capability_profile=PROFILE,
                )
                node = ir_missing.faces[0].nodes[idx]
                self.assertFalse(node.exact, msg=f"{name}[{idx}] should fail closed without {cap_id}")
                blockers = tuple(
                    b for r in ir_missing.faces[0].residuals if r.residual_id in node.residual_ids for b in r.blockers
                )
                self.assertIn(f"capability:missing:{cap_id}", blockers)

                ir_none = compile_oracle_card(
                    card,
                    capability_registry=None,
                    capability_profile=PROFILE,
                )
                node_none = ir_none.faces[0].nodes[idx]
                self.assertFalse(node_none.exact, msg=f"{name}[{idx}] should fail closed with registry=None")
                none_blockers = {
                    b for f in ir_none.faces for r in f.residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_78_rulings_craig_boone(self) -> None:
        no_trig = resolve_craig_boone_attack_and_reflexive(attacking_creature_count=1, counters_before=2)
        self.assertFalse(no_trig["triggered"])

        doubled = resolve_craig_boone_attack_and_reflexive(
            attacking_creature_count=2,
            counters_before=0,
            counters_placed=4,
            source_on_battlefield=False,
            lki_quest_counters=4,
            target_creature="grizzly_bears",
            controller_redirects_to_self=True,
            target_controller="p2",
        )
        self.assertTrue(doubled["triggered"])
        self.assertEqual(doubled["reflexive_triggers"], 2)
        self.assertTrue(doubled["target_chosen_on_reflexive_stack"])
        self.assertEqual(doubled["damage_amount"], 4)
        self.assertEqual(doubled["damage_recipient"], "p2")
        self.assertEqual(doubled["damage_kind"], "player")

    def test_p2_wire_sa_78_rulings_curie(self) -> None:
        draw_res = resolve_curie_combat_damage_draw(
            base_power=1,
            power_setting_override=4,
            additive_power_bonus=5,
            source_on_battlefield=True,
        )
        self.assertEqual(draw_res["draw_count"], 4)

        draw_lki = resolve_curie_combat_damage_draw(
            base_power=1,
            source_on_battlefield=False,
            lki_base_power=6,
        )
        self.assertEqual(draw_lki["draw_count"], 6)
        self.assertTrue(draw_lki["used_lki"])

        copied = resolve_curie_become_copy(
            source_id="curie-1",
            exiled_permanent={
                "id": "clone-1",
                "controller": "p1",
                "is_token": False,
                "types": ("Artifact", "Creature"),
                "copying": {
                    "name": "Steel Hellkite",
                    "base_power": 5,
                    "base_toughness": 5,
                    "types": ("Artifact", "Creature"),
                    "mana_cost": "{6}",
                    "mana_value": 6,
                    "abilities": ("Flying",),
                },
            },
            controller_id="p1",
        )
        self.assertTrue(copied["ok"])
        self.assertEqual(copied["name"], "Steel Hellkite")
        self.assertEqual(copied["base_power"], 5)
        self.assertEqual(copied["x_in_mana_cost"], 0)
        self.assertIn(CURIE_GRANTED_TRIGGER_TEXT, copied["abilities"])
        self.assertFalse(copied["copies_counters"])
        self.assertFalse(copied["copies_tapped_state"])

        self.assertFalse(
            resolve_curie_become_copy(
                source_id="curie-1",
                exiled_permanent={"id": "curie-1", "controller": "p1", "is_token": False, "types": ("Artifact", "Creature")},
                controller_id="p1",
            )["ok"]
        )

    def test_p2_wire_sa_78_rulings_desdemona(self) -> None:
        ok = resolve_desdemona_grant_escape(
            target_card={"id": "myr-1", "types": ("Artifact", "Creature"), "mana_value": 6, "mana_cost": "{6}"},
            other_graveyard_cards=("land-1",),
            additional_cost_exiled_cards=("disc-1",),
        )
        self.assertTrue(ok["ok"])
        self.assertTrue(ok["can_pay_exile_cost"])
        self.assertEqual(ok["mana_value_unchanged"], 6)
        self.assertTrue(ok["returns_to_graveyard_on_death"])

        blocked_alt = resolve_desdemona_grant_escape(
            target_card={"id": "bear-1", "types": ("Creature",), "mana_value": 2, "mana_cost": "{1}{G}"},
            other_graveyard_cards=("c1", "c2"),
            chosen_alternative_cost="flashback",
        )
        self.assertFalse(blocked_alt["ok"])

        too_expensive = resolve_desdemona_grant_escape(
            target_card={"id": "titan-1", "types": ("Creature",), "mana_value": 6, "mana_cost": "{4}{G}{G}"},
            other_graveyard_cards=("c1", "c2"),
        )
        self.assertFalse(too_expensive["ok"])

    def test_p2_wire_sa_78_rulings_diamond_city(self) -> None:
        denied = resolve_diamond_city_move_shield_counter(
            creatures_entered_this_turn=1,
            source_shield_counters=1,
            target_shield_counters=0,
        )
        self.assertFalse(denied["ok"])

        moved = resolve_diamond_city_move_shield_counter(
            creatures_entered_this_turn=2,
            source_shield_counters=1,
            target_shield_counters=0,
        )
        self.assertTrue(moved["ok"])
        self.assertEqual(moved["source_shield_counters_after"], 0)
        self.assertEqual(moved["target_shield_counters_after"], 1)
        self.assertFalse(moved["is_keyword_counter"])
        self.assertFalse(moved["prevents_sacrifice"])
        self.assertFalse(moved["is_regeneration"])

    def test_p2_wire_sa_78_rulings_dogmeat(self) -> None:
        res = resolve_dogmeat_etb_mill_return(
            library=("l1", "l2", "l3", "l4", "l5", "l6"),
            graveyard=(
                {"id": "old-sword", "subtypes": ("Equipment",)},
                {"id": "old-aura", "subtypes": ("Aura",)},
                {"id": "old-bear", "subtypes": ()},
            ),
            chosen_return_id="old-sword",
        )
        self.assertEqual(res["milled_ids"], ["l1", "l2", "l3", "l4", "l5"])
        self.assertEqual(res["remaining_library"], ["l6"])
        self.assertEqual(res["returned_id"], "old-sword")
        self.assertFalse(res["must_be_from_milled"])


if __name__ == "__main__":
    unittest.main()
