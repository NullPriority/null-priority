"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-73``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_73 import (
    CAP_LOCK_AND_LOAD,
    CAP_MARI_DEATH_EXILE_HIT,
    CAP_MARI_SUBTYPE_GRANT,
    CAP_NASHI_COMBAT_EXILE_PLAY,
    CAP_OROCHI_SOUL_REAVER,
    CAP_PYRETIC_CHARGE,
    CAP_SAND_SCOUT_LAND_GY,
    MARI_GRANTED_SUBTYPES,
    mari_grants_abilities,
    resolve_lock_and_load_draw_count,
    resolve_mari_granted_combat_damage,
    resolve_mari_opponent_creature_dies_exile,
    resolve_nashi_combat_damage_exile,
    resolve_nashi_play_choice,
    resolve_orochi_combat_damage_trigger,
    resolve_pyretic_charge,
    resolve_sand_scout_land_to_graveyard,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_73_capabilities.json"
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


class P2WireSa73Tests(unittest.TestCase):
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
        cap_ids: tuple[str, ...],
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
        wired_deps: set[str] = set()
        for idx in wired_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertFalse(face.nodes[idx].lowerable)
            wired_deps.update(face.nodes[idx].capability_dependencies)
        for cap_id in cap_ids:
            self.assertIn(cap_id, wired_deps)
        self.assertIsInstance(
            generated_programs(
                self.db,
                card,
                capability_registry=self.promoted_reg,
                capability_profile=PROFILE,
            ),
            list,
        )

        reg_missing = _registry_without(self.base_reg, *cap_ids)
        ir_missing = self._compile(name, reg_missing)
        self.assertTrue(ir_missing.faces[0].residuals)
        missing_blockers = {b for r in ir_missing.faces[0].residuals for b in r.blockers}
        for cap_id in cap_ids:
            self.assertIn(f"capability:missing:{cap_id}", missing_blockers)
        for idx in wired_indices:
            self.assertFalse(ir_missing.faces[0].nodes[idx].exact)
            self.assertFalse(ir_missing.faces[0].nodes[idx].lowerable)

        ir_none = self._compile(name, None)
        self.assertTrue(ir_none.faces[0].residuals)
        none_blockers = {b for r in ir_none.faces[0].residuals for b in r.blockers}
        for cap_id in cap_ids:
            self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_73_lock_and_load_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Lock and Load",
            (CAP_LOCK_AND_LOAD,),
            exact_indices=(1,),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_73_lock_and_load_rulings(self) -> None:
        res_self = resolve_lock_and_load_draw_count(instant_sorcery_cast_this_turn=4, exclude_self=True)
        self.assertEqual(res_self["other_instant_sorcery_count"], 3)
        self.assertEqual(res_self["draw_count"], 4)
        self.assertTrue(res_self["counts_countered_and_unresolved"])
        self.assertTrue(res_self["counts_spells_still_on_stack"])
        res_only = resolve_lock_and_load_draw_count(instant_sorcery_cast_this_turn=1, exclude_self=True)
        self.assertEqual(res_only["draw_count"], 1)

    def test_p2_wire_sa_73_mari_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Mari, the Killing Quill",
            (CAP_MARI_DEATH_EXILE_HIT, CAP_MARI_SUBTYPE_GRANT),
            exact_indices=(),
            wired_indices=(0, 1),
        )

    def test_p2_wire_sa_73_mari_rulings(self) -> None:
        self.assertEqual(MARI_GRANTED_SUBTYPES, frozenset({"Assassin", "Mercenary", "Rogue"}))
        own = resolve_mari_opponent_creature_dies_exile(
            controller="p1", creature={"id": "c1", "controller": "p1", "is_creature": True}
        )
        self.assertFalse(own["triggered"])
        opp = resolve_mari_opponent_creature_dies_exile(
            controller="p1", creature={"id": "c2", "controller": "p2", "is_creature": True}
        )
        self.assertTrue(opp["triggered"])
        self.assertEqual(opp["counter_kind"], "hit")
        self.assertEqual(opp["counters_placed"], 1)

        grant = mari_grants_abilities(
            {"controller": "p1", "subtypes": ["Human", "Rogue"]}, controller="p1"
        )
        self.assertTrue(grant["applies"])
        self.assertIn("deathtouch", grant["granted_keywords"])
        self.assertEqual(grant["layer"], 6)

        no_grant = mari_grants_abilities(
            {"controller": "p1", "subtypes": ["Warrior"]}, controller="p1"
        )
        self.assertFalse(no_grant["applies"])

        exiled = [
            {"id": "c2", "owner": "p2", "zone": "exile", "hit_counters": 1},
            {"id": "c3", "owner": "p3", "zone": "exile", "hit_counters": 2},
        ]
        hit = resolve_mari_granted_combat_damage(
            controller="p1", damaged_player="p2", exiled_cards=exiled, remove_from_card_id="c2"
        )
        self.assertTrue(hit["removed"])
        self.assertEqual(hit["draw_count"], 1)
        self.assertEqual(hit["treasure_tokens"], 2)
        wrong_owner = resolve_mari_granted_combat_damage(
            controller="p1", damaged_player="p2", exiled_cards=exiled, remove_from_card_id="c3"
        )
        self.assertFalse(wrong_owner["removed"])

    def test_p2_wire_sa_73_nashi_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Nashi, Moon Sage's Scion",
            (CAP_NASHI_COMBAT_EXILE_PLAY,),
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_73_nashi_rulings(self) -> None:
        ex = resolve_nashi_combat_damage_exile(
            controller="p1",
            libraries={
                "p1": [{"id": "l1", "is_land": True, "mana_value": 0}],
                "p2": [{"id": "s1", "is_land": False, "mana_value": 4}],
                "p3": [],
            },
        )
        self.assertEqual(len(ex["exiled_cards"]), 2)
        self.assertEqual(ex["max_plays_until_eot"], 1)

        land_ok = resolve_nashi_play_choice(
            controller="p1",
            exiled_cards=ex["exiled_cards"],
            chosen_card_id="l1",
            life_total=20,
            land_played_this_turn=False,
        )
        self.assertTrue(land_ok["allowed"])
        land_no = resolve_nashi_play_choice(
            controller="p1",
            exiled_cards=ex["exiled_cards"],
            chosen_card_id="l1",
            life_total=20,
            land_played_this_turn=True,
        )
        self.assertFalse(land_no["allowed"])
        self.assertEqual(land_no["reason"], "land_timing_rule")

        spell_ok = resolve_nashi_play_choice(
            controller="p1",
            exiled_cards=ex["exiled_cards"],
            chosen_card_id="s1",
            life_total=20,
        )
        self.assertTrue(spell_ok["allowed"])
        self.assertEqual(spell_ok["life_paid"], 4)
        self.assertEqual(spell_ok["remaining_life"], 16)

        alt_no = resolve_nashi_play_choice(
            controller="p1",
            exiled_cards=ex["exiled_cards"],
            chosen_card_id="s1",
            life_total=20,
            alternative_cost_requested=True,
        )
        self.assertFalse(alt_no["allowed"])
        x_no = resolve_nashi_play_choice(
            controller="p1",
            exiled_cards=ex["exiled_cards"],
            chosen_card_id="s1",
            life_total=20,
            x_value=2,
        )
        self.assertFalse(x_no["allowed"])
        self.assertEqual(x_no["reason"], "x_must_be_zero")

    def test_p2_wire_sa_73_orochi_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Orochi Soul-Reaver",
            (CAP_OROCHI_SOUL_REAVER,),
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_73_orochi_rulings(self) -> None:
        batched = resolve_orochi_combat_damage_trigger(
            controller="p1",
            damaged_player="p2",
            damaging_creature_ids=("a", "b"),
            target_library=[{"id": "top1", "is_creature": True}],
        )
        self.assertTrue(batched["triggered"])
        self.assertEqual(batched["treasure_tokens"], 1)
        m = batched["manifested_permanent"]
        self.assertIsNotNone(m)
        self.assertTrue(m["face_down"])
        self.assertEqual((m["power"], m["toughness"]), (2, 2))
        self.assertFalse(m["owner_can_look"])
        self.assertTrue(m["turn_face_up_for_mana_cost"])

    def test_p2_wire_sa_73_pyretic_charge_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Pyretic Charge",
            (CAP_PYRETIC_CHARGE,),
            exact_indices=(1,),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_73_pyretic_charge_rulings(self) -> None:
        res = resolve_pyretic_charge(
            hand_count=3,
            creatures_at_resolution=[{"id": "c1"}, {"id": "c2"}],
        )
        self.assertEqual(res["discarded_count"], 3)
        self.assertEqual(res["draw_count"], 4)
        self.assertEqual(res["power_bonus"], 3)
        self.assertEqual(res["toughness_bonus"], 0)
        self.assertTrue(res["locked_at_resolution"])
        self.assertEqual(res["affected_creature_ids"], ("c1", "c2"))

    def test_p2_wire_sa_73_sand_scout_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Sand Scout",
            (CAP_SAND_SCOUT_LAND_GY,),
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_73_sand_scout_rulings(self) -> None:
        off_bf = resolve_sand_scout_land_to_graveyard(
            source_on_battlefield=False, land_cards_put_in_gy=1, already_triggered_this_turn=False
        )
        self.assertFalse(off_bf["triggered"])
        first = resolve_sand_scout_land_to_graveyard(
            source_on_battlefield=True, land_cards_put_in_gy=2, already_triggered_this_turn=False
        )
        self.assertTrue(first["triggered"])
        self.assertEqual(first["token"]["colors"], ("R", "G", "W"))
        self.assertEqual((first["token"]["power"], first["token"]["toughness"]), (1, 1))
        second = resolve_sand_scout_land_to_graveyard(
            source_on_battlefield=True, land_cards_put_in_gy=1, already_triggered_this_turn=True
        )
        self.assertFalse(second["triggered"])


if __name__ == "__main__":
    unittest.main()
