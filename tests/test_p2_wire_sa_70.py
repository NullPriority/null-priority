"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-70``."""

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
from quorune.rules.p2_sa_70 import (
    CAP_AETHERBORN_MOVE_COUNTERS,
    CAP_ARCANE_BOMBARDMENT,
    CAP_BACK_IN_TOWN,
    CAP_BLADEGRIFF_PROTOTYPE,
    CAP_BLOODTHIRSTY_ADVERSARY,
    CAP_CATACLYSMIC_PROSPECTING,
    OUTLAW_CREATURE_TYPES,
    arcane_bombardment_should_trigger,
    is_outlaw_card,
    resolve_aetherborn_marauder_move_counters,
    resolve_arcane_bombardment_trigger,
    resolve_back_in_town,
    resolve_bladegriff_prototype_trigger,
    resolve_bloodthirsty_adversary_etb,
    resolve_cataclysmic_prospecting,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_70_capabilities.json"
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


class P2WireSa70Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, registry: CapabilityRegistry):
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

        ir_none = compile_oracle_card(
            self.db.lookup(name),
            capability_registry=None,
            capability_profile=PROFILE,
        )
        none_blockers = {b for r in ir_none.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_70_aetherborn_marauder_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Aetherborn Marauder",
            CAP_AETHERBORN_MOVE_COUNTERS,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_70_aetherborn_marauder_rulings(self) -> None:
        perms = [
            {"id": "marauder", "controller": "p1", "types": ("creature",), "plus1_counters": 0, "base_toughness": 2, "marked_damage": 0},
            {"id": "bear_a", "controller": "p1", "types": ("creature",), "plus1_counters": 2, "base_toughness": 2, "marked_damage": 3},
            {"id": "bear_b", "controller": "p1", "types": ("creature",), "plus1_counters": 1, "base_toughness": 1, "marked_damage": 0},
            {"id": "opp_c", "controller": "p2", "types": ("creature",), "plus1_counters": 2, "base_toughness": 2, "marked_damage": 0},
        ]
        zero_res = resolve_aetherborn_marauder_move_counters(
            controller="p1", source_id="marauder", permanents=perms, moves={}
        )
        self.assertEqual(zero_res["total_moved"], 0)
        res = resolve_aetherborn_marauder_move_counters(
            controller="p1",
            source_id="marauder",
            permanents=perms,
            moves={"bear_a": 2, "bear_b": 1},
        )
        self.assertEqual(res["total_moved"], 3)
        self.assertEqual(res["updated_permanents"]["marauder"]["plus1_counters"], 3)
        self.assertIn("bear_a", res["lethal_sba_ids"])
        with self.assertRaises(ValueError):
            resolve_aetherborn_marauder_move_counters(
                controller="p1", source_id="marauder", permanents=perms, moves={"opp_c": 1}
            )

    def test_p2_wire_sa_70_arcane_bombardment_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Arcane Bombardment",
            CAP_ARCANE_BOMBARDMENT,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_70_arcane_bombardment_rulings(self) -> None:
        self.assertFalse(
            arcane_bombardment_should_trigger(
                entered_this_turn=True,
                instant_or_sorcery_cast_count_this_turn=2,
                spell_types=("instant",),
                is_controller=True,
            )
        )
        self.assertTrue(
            arcane_bombardment_should_trigger(
                entered_this_turn=False,
                instant_or_sorcery_cast_count_this_turn=1,
                spell_types=("sorcery",),
                is_controller=True,
            )
        )
        gy = [
            {"id": "bolt", "name": "Lightning Bolt", "types": ("instant",), "has_x_cost": False},
            {"id": "fb", "name": "Fireball", "types": ("sorcery",), "has_x_cost": True},
            {"id": "triggering", "name": "Opt", "types": ("instant",), "has_x_cost": False},
        ]
        res = resolve_arcane_bombardment_trigger(
            source_instance_id="ab-1",
            triggering_spell_id="triggering",
            graveyard=gy,
            exiled_by_instance={"ab-old": [{"id": "old", "name": "Shock", "types": ("instant",)}]},
            rng=random.Random(1),
        )
        self.assertNotEqual(res["newly_exiled_id"], "triggering")
        self.assertNotIn("old", res["available_copies"])
        res2 = resolve_arcane_bombardment_trigger(
            source_instance_id="ab-1",
            triggering_spell_id=None,
            graveyard=[{"id": "fb", "name": "Fireball", "types": ("sorcery",), "has_x_cost": True}],
            exiled_by_instance={},
            cast_order_ids=["fb"],
        )
        self.assertEqual(res2["cast_copies"][0]["x_value"], 0)
        self.assertTrue(res2["cast_copies"][0]["without_paying_mana_cost"])
        self.assertTrue(res2["cast_copies"][0]["cast_during_resolution"])

    def test_p2_wire_sa_70_back_in_town_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Back in Town",
            CAP_BACK_IN_TOWN,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_70_back_in_town_rulings(self) -> None:
        self.assertEqual(
            OUTLAW_CREATURE_TYPES,
            frozenset({"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}),
        )
        self.assertTrue(is_outlaw_card({"subtypes": ("Rogue", "Vampire")}))
        self.assertFalse(is_outlaw_card({"subtypes": ("Goblin",)}))
        gy = [
            {"id": "c1", "types": ("creature",), "subtypes": ("Assassin",)},
            {"id": "c2", "types": ("creature",), "subtypes": ("Pirate", "Rogue")},
            {"id": "c3", "types": ("creature",), "subtypes": ("Goblin",)},
        ]
        res = resolve_back_in_town(x_value=2, graveyard=gy, target_ids=["c1", "c2"])
        self.assertEqual(res["returned_ids"], ("c1", "c2"))
        self.assertEqual(len(res["remaining_graveyard"]), 1)
        with self.assertRaises(ValueError):
            resolve_back_in_town(x_value=1, graveyard=gy, target_ids=["c3"])

    def test_p2_wire_sa_70_bladegriff_prototype_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Bladegriff Prototype",
            CAP_BLADEGRIFF_PROTOTYPE,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_70_bladegriff_prototype_rulings(self) -> None:
        perms = [
            {"id": "p2_sol", "controller": "p2", "types": ("artifact",)},
            {"id": "p3_land", "controller": "p3", "types": ("land",)},
            {"id": "p3_enc", "controller": "p3", "types": ("enchantment",)},
            {"id": "p1_art", "controller": "p1", "types": ("artifact",)},
        ]
        res = resolve_bladegriff_prototype_trigger(
            controller="p1",
            damaged_player="p2",
            opponents_in_game=["p2", "p3"],
            permanents=perms,
            chosen_target_id="p3_enc",
        )
        self.assertEqual(res["ability_controller"], "p1")
        self.assertEqual(res["target_chooser"], "p2")
        self.assertEqual(res["destroyed_id"], "p3_enc")
        self.assertNotIn("p3_land", res["legal_targets"])
        self.assertNotIn("p1_art", res["legal_targets"])
        # Damaged player left the game before trigger went on the stack
        res_dead = resolve_bladegriff_prototype_trigger(
            controller="p1",
            damaged_player="p2",
            opponents_in_game=["p3"],
            permanents=perms,
            chooser_override="p3",
            chosen_target_id="p3_enc",
        )
        self.assertEqual(res_dead["target_chooser"], "p3")

    def test_p2_wire_sa_70_bloodthirsty_adversary_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Bloodthirsty Adversary",
            CAP_BLOODTHIRSTY_ADVERSARY,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_70_bloodthirsty_adversary_rulings(self) -> None:
        gy = [
            {"id": "s1", "name": "Bolt", "types": ("instant",), "mana_value": 1, "has_x_cost": False},
            {"id": "s2", "name": "Big", "types": ("sorcery",), "mana_value": 4, "has_x_cost": False},
            {"id": "s3", "name": "XSpell", "types": ("sorcery",), "mana_value": 1, "has_x_cost": True},
        ]
        zero = resolve_bloodthirsty_adversary_etb(times_paid=0, graveyard=gy)
        self.assertFalse(zero["reflexive_triggered"])
        self.assertEqual(zero["counters_added"], 0)
        res = resolve_bloodthirsty_adversary_etb(
            times_paid=2,
            graveyard=gy,
            target_ids=["s1", "s3"],
            cast_order_ids=["s3"],
        )
        self.assertTrue(res["reflexive_triggered"])
        self.assertEqual(res["counters_added"], 2)
        self.assertEqual(res["exiled_ids"], ("s1", "s3"))
        # Original exiled cards remain in exile even if not cast
        self.assertEqual([c["id"] for c in res["remaining_graveyard"]], ["s2"])
        self.assertEqual(res["cast_copies"][0]["x_value"], 0)
        self.assertTrue(res["cast_copies"][0]["cast_during_resolution"])
        with self.assertRaises(ValueError):
            resolve_bloodthirsty_adversary_etb(times_paid=1, graveyard=gy, target_ids=["s2"])

    def test_p2_wire_sa_70_cataclysmic_prospecting_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Cataclysmic Prospecting",
            CAP_CATACLYSMIC_PROSPECTING,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_70_cataclysmic_prospecting_rulings(self) -> None:
        creatures = [{"id": "c1"}, {"id": "c2"}]
        res = resolve_cataclysmic_prospecting(
            x_value=4,
            desert_mana_spent=2,
            creatures=creatures,
        )
        self.assertEqual(res["damage_by_creature"], {"c1": 4, "c2": 4})
        self.assertEqual(len(res["tapped_treasure_tokens"]), 2)
        self.assertTrue(all(t["tapped"] for t in res["tapped_treasure_tokens"]))
        self.assertTrue(all("Treasure" in t["subtypes"] for t in res["tapped_treasure_tokens"]))


if __name__ == "__main__":
    unittest.main()
