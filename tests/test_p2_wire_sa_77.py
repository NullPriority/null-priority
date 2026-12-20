"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-77``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_77 import (
    CAP_CAIT_ATTACK,
    CAP_CAMP_FORTIFY,
    CAP_CAMP_MANA_TRIGGER,
    CAP_CASS_DIES,
    CAP_COLONEL_AUTUMN_EXPLOIT,
    CAP_CONTAMINATED_DRINK,
    cass_should_trigger,
    colonel_autumn_should_trigger,
    resolve_cait_cage_brawler_attack_trigger,
    resolve_camp_fortified_land_mana_trigger,
    resolve_camp_fortify_activate,
    resolve_cass_hand_of_vengeance_dies_trigger,
    resolve_colonel_autumn_exploit_trigger,
    resolve_contaminated_drink,
    resolve_rad_counter_trigger,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_77_capabilities.json"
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


class P2WireSa77Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        self.assertIsNotNone(card, f"missing card {name}")
        return compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)

    def _assert_fail_closed_and_exact(
        self,
        name: str,
        cap_id: str,
        *,
        exact_indices: tuple[int, ...],
        wired_indices: tuple[int, ...],
    ) -> None:
        card = self.db.lookup(name)
        ir_exact = compile_oracle_card(card, capability_registry=self.promoted_reg, capability_profile=PROFILE)
        self.assertEqual(len(ir_exact.faces), 1)
        face = ir_exact.faces[0]
        self.assertEqual(face.residuals, ())
        for idx in exact_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertTrue(face.nodes[idx].lowerable)
        for idx in wired_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertFalse(face.nodes[idx].lowerable)
            self.assertIn(cap_id, face.nodes[idx].capability_dependencies)
        self.assertIsInstance(
            generated_programs(
                self.db,
                card,
                capability_registry=self.promoted_reg,
                capability_profile=PROFILE,
            ),
            list,
        )

        reg_missing = _registry_without(self.base_reg, cap_id)
        ir_missing = self._compile(name, reg_missing)
        self.assertTrue(ir_missing.faces[0].residuals)
        blockers = {b for r in ir_missing.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{cap_id}", blockers)
        for idx in wired_indices:
            self.assertFalse(ir_missing.faces[0].nodes[idx].exact)
            self.assertFalse(ir_missing.faces[0].nodes[idx].lowerable)

        ir_none = self._compile(name, None)
        blockers_none = {b for r in ir_none.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:{cap_id}", blockers_none)

    # 1. C.A.M.P.
    def test_p2_wire_sa_77_camp_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "C.A.M.P.",
            CAP_CAMP_MANA_TRIGGER,
            exact_indices=(),
            wired_indices=(0,),
        )
        self._assert_fail_closed_and_exact(
            "C.A.M.P.",
            CAP_CAMP_FORTIFY,
            exact_indices=(),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_77_camp_rulings(self) -> None:
        # Multi-color mana creates Junk token if creature shares at least one color
        res = resolve_camp_fortified_land_mana_trigger(
            controller="p1",
            target_creature={"id": "c1", "controller": "p1", "colors": ("R",), "on_battlefield": True},
            produced_mana_colors=("R", "G"),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["counters_added"], 1)
        self.assertTrue(res["created_junk"])
        self.assertEqual(res["tokens"][0]["name"], "Junk")

        # Fizzles if target is illegal at resolution (no counter, no Junk token)
        fizzle = resolve_camp_fortified_land_mana_trigger(
            controller="p1",
            target_creature={"id": "c1", "controller": "p2", "colors": ("R",), "on_battlefield": True},
            produced_mana_colors=("R",),
        )
        self.assertFalse(fizzle["resolved"])
        self.assertFalse(fizzle["created_junk"])
        self.assertEqual(fizzle["counters_added"], 0)

        # Fortify {3} attaches to land you control at sorcery speed
        fort = resolve_camp_fortify_activate(
            controller="p1",
            source_id="camp1",
            target_land={"id": "land1", "controller": "p1", "types": ("Land",), "on_battlefield": True},
            mana_paid_generic=3,
            is_sorcery_timing=True,
        )
        self.assertTrue(fort["resolved"])
        self.assertEqual(fort["attached_to"], "land1")
        with self.assertRaises(ValueError):
            resolve_camp_fortify_activate(
                controller="p1",
                source_id="camp1",
                target_land={"id": "land1", "controller": "p1", "types": ("Land",)},
                mana_paid_generic=3,
                is_sorcery_timing=False,
            )

    # 2. Cait, Cage Brawler
    def test_p2_wire_sa_77_cait_cage_brawler_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Cait, Cage Brawler",
            CAP_CAIT_ATTACK,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_77_cait_cage_brawler_rulings(self) -> None:
        # Tied MV grants 2 counters; {X} in mana cost counts as 0
        tie = resolve_cait_cage_brawler_attack_trigger(
            you_drawn=1,
            defending_drawn=1,
            you_discarded={"name": "Fireball", "mana_value": 1},
            defending_discarded={"name": "Shock", "mana_value": 1},
        )
        self.assertEqual(tie["counters_added"], 2)

        # Cannot discard -> 0 counters regardless of defending player's discard
        no_discard = resolve_cait_cage_brawler_attack_trigger(
            you_drawn=0,
            defending_drawn=1,
            you_discarded=None,
            defending_discarded={"name": "Mountain", "mana_value": 0},
        )
        self.assertEqual(no_discard["counters_added"], 0)

    # 3. Cass, Hand of Vengeance
    def test_p2_wire_sa_77_cass_hand_of_vengeance_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Cass, Hand of Vengeance",
            CAP_CASS_DIES,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_77_cass_hand_of_vengeance_rulings(self) -> None:
        self.assertFalse(
            cass_should_trigger(
                dying_creature_controller="p1",
                cass_controller="p1",
                was_enchanted=False,
                was_equipped=False,
            )
        )
        self.assertTrue(
            cass_should_trigger(
                dying_creature_controller="p1",
                cass_controller="p1",
                was_enchanted=True,
                was_equipped=False,
            )
        )
        # Aura with protection conflict cannot be returned
        res = resolve_cass_hand_of_vengeance_dies_trigger(
            controller="p1",
            target_creature={"id": "t1", "on_battlefield": True, "protection_colors": ("R",)},
            attached_auras_in_graveyard=(
                {"id": "a_red", "owner": "p1", "colors": ("R",), "can_attach": True},
                {"id": "a_white", "owner": "p1", "colors": ("W",), "can_attach": True},
            ),
            selected_aura_ids=("a_red", "a_white"),
            attached_equipment=({"id": "e1", "controller": "p1", "on_battlefield": True},),
            selected_equipment_ids=("e1",),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["returned_auras"], ("a_white",))
        self.assertEqual(res["rejected_auras"], ("a_red",))
        self.assertEqual(res["attached_equipment"], ("e1",))

    # 4. Colonel Autumn
    def test_p2_wire_sa_77_colonel_autumn_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Colonel Autumn",
            CAP_COLONEL_AUTUMN_EXPLOIT,
            exact_indices=(0, 1, 2, 3),
            wired_indices=(4,),
        )

    def test_p2_wire_sa_77_colonel_autumn_rulings(self) -> None:
        # Must still be on the battlefield when exploit resolves
        self.assertFalse(
            colonel_autumn_should_trigger(
                colonel_on_battlefield=False,
                colonel_controller="p1",
                exploiting_controller="p1",
                sacrificed_creature_id="c1",
            )
        )
        self.assertTrue(
            colonel_autumn_should_trigger(
                colonel_on_battlefield=True,
                colonel_controller="p1",
                exploiting_controller="p1",
                sacrificed_creature_id="c1",
            )
        )
        res = resolve_colonel_autumn_exploit_trigger(
            controller="p1",
            creatures=(
                {"id": "c1", "controller": "p1", "on_battlefield": True},
                {"id": "c2", "controller": "p2", "on_battlefield": True},
                {"id": "c3", "controller": "p1", "on_battlefield": True},
            ),
        )
        self.assertEqual(res["buffed_ids"], ("c1", "c3"))

    # 5. Contaminated Drink
    def test_p2_wire_sa_77_contaminated_drink_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Contaminated Drink",
            CAP_CONTAMINATED_DRINK,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_77_contaminated_drink_rulings(self) -> None:
        self.assertEqual(resolve_contaminated_drink(x_value=0)["rad_counters_gained"], 0)
        self.assertEqual(resolve_contaminated_drink(x_value=1)["rad_counters_gained"], 1)
        self.assertEqual(resolve_contaminated_drink(x_value=2)["rad_counters_gained"], 1)
        self.assertEqual(resolve_contaminated_drink(x_value=3)["rad_counters_gained"], 2)

        rad = resolve_rad_counter_trigger(
            rad_counters=4,
            library_top_to_bottom=(
                {"types": ("Land",)},
                {"types": ("Creature",)},
                {"types": ("Instant",)},
            ),
        )
        self.assertEqual(rad["milled_count"], 3)
        self.assertEqual(rad["nonland_milled"], 2)
        self.assertEqual(rad["life_lost"], 2)
        self.assertEqual(rad["rad_counters_remaining"], 2)
        self.assertTrue(rad["triggers_nonland_mill_once"])

    # 6. Commander Sofia Daguerre (already 100% exact, skipped from handler registration)
    def test_p2_wire_sa_77_commander_sofia_daguerre_already_exact(self) -> None:
        ir = self._compile("Commander Sofia Daguerre", self.base_reg)
        self.assertEqual(len(ir.faces), 1)
        self.assertEqual(ir.faces[0].residuals, ())
        self.assertTrue(all(node.exact and node.lowerable for node in ir.faces[0].nodes))


if __name__ == "__main__":
    unittest.main()
