"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-72``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_72 import (
    CAP_FINALE_OF_PROMISE,
    CAP_FORGERS_FOUNDRY,
    CAP_GONTI_CANNY_ACQUISITOR,
    CAP_GRAYWATERS_FIXER,
    CAP_HAZEZON_SHAPER_OF_SAND,
    CAP_HEARTLESS_CONSCRIPTION,
    OUTLAW_CREATURE_TYPES,
    gonti_spell_cost_reduction,
    graywaters_fixer_encore_cost,
    hazezon_can_play_from_graveyard,
    is_outlaw_card,
    resolve_finale_of_promise,
    resolve_forgers_foundry_free_cast,
    resolve_forgers_foundry_mana_spend,
    resolve_gonti_combat_damage_exile,
    resolve_graywaters_fixer_encore_activation,
    resolve_hazezon_desert_enters,
    resolve_heartless_conscription,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_72_capabilities.json"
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


class P2WireSa72Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _assert_fail_closed_and_exact(
        self,
        name: str,
        cap_id: str,
        *,
        exact_indices: tuple[int, ...],
        wired_indices: tuple[int, ...],
    ) -> None:
        card = self.db.lookup(name)
        self.assertIsNotNone(card, f"missing card {name}")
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

        # Fail-closed when capability is missing from registry
        reg_without = _registry_without(self.base_reg, cap_id)
        ir_missing = compile_oracle_card(card, capability_registry=reg_without, capability_profile=PROFILE)
        self.assertTrue(ir_missing.faces[0].residuals)
        for idx in wired_indices:
            self.assertFalse(ir_missing.faces[0].nodes[idx].exact)
            self.assertFalse(ir_missing.faces[0].nodes[idx].lowerable)
        missing_blockers = [b for r in ir_missing.faces[0].residuals for b in r.blockers]
        self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

        # Fail-closed when capability_registry is None
        ir_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertTrue(ir_none.faces[0].residuals)
        none_blockers = [b for r in ir_none.faces[0].residuals for b in r.blockers]
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_72_finale_of_promise_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Finale of Promise",
            CAP_FINALE_OF_PROMISE,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_72_finale_of_promise_rulings(self) -> None:
        instant = {"id": "bolt", "name": "Lightning Bolt", "types": ["Instant"], "mana_value": 1, "has_x_in_mana_cost": True}
        sorcery = {"id": "spark", "name": "Spark Harvest", "types": ["Sorcery"], "mana_value": 1, "mandatory_additional_cost": "sac_or_pay_3b", "modal_choices": ["mode-a"]}
        res = resolve_finale_of_promise(
            x_value=10,
            instant_target=instant,
            sorcery_target=sorcery,
            additional_costs_paid={"spark": ["sac_or_pay_3b"]},
        )
        self.assertEqual(len(res["cast_spells"]), 2)
        self.assertEqual(res["cast_spells"][0]["chosen_x"], 0)
        self.assertTrue(all(s["exile_instead_of_graveyard"] for s in res["cast_spells"]))
        self.assertEqual(len(res["copies"]), 4)
        self.assertTrue(all(not c["is_cast"] and not c["triggers_cast_abilities"] for c in res["copies"]))
        self.assertTrue(all(c["can_choose_new_targets"] and not c["can_pay_additional_costs"] for c in res["copies"]))
        # Copies resolve before originals on the stack.
        self.assertFalse(res["stack_top_to_bottom"][0]["is_cast"])

        # Split card targeted twice can only be cast once.
        split = {"id": "fire-ice", "name": "Fire // Ice", "types": ["Instant", "Sorcery"], "mana_value": 4}
        split_res = resolve_finale_of_promise(x_value=4, instant_target=split, sorcery_target=split)
        self.assertEqual(len(split_res["cast_spells"]), 1)
        self.assertEqual(split_res["skipped_already_cast"], ["fire-ice"])

        with self.assertRaises(ValueError):
            resolve_finale_of_promise(x_value=1, instant_target=instant, alternative_cost_requested=True)
        with self.assertRaises(ValueError):
            resolve_finale_of_promise(x_value=1, sorcery_target=sorcery)

    def test_p2_wire_sa_72_forgers_foundry_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Forger's Foundry",
            CAP_FORGERS_FOUNDRY,
            exact_indices=(),
            wired_indices=(0, 1),
        )

    def test_p2_wire_sa_72_forgers_foundry_rulings(self) -> None:
        # Triggers even if Forger's Foundry left the battlefield.
        spend = resolve_forgers_foundry_mana_spend(
            source_id="ff-1",
            source_still_on_battlefield=False,
            spell={"id": "opt", "types": ["Instant"], "base_mana_value": 1},
        )
        self.assertTrue(spend["delayed_triggered"])
        self.assertTrue(spend["exiled_linked"])
        self.assertTrue(spend["can_spend_on_anything"])

        # X spell uses chosen X when determining MV <= 3.
        x_miss = resolve_forgers_foundry_mana_spend(
            source_id="ff-1",
            source_still_on_battlefield=True,
            spell={"id": "x-spell", "types": ["Sorcery"], "base_mana_value": 1, "has_x_in_mana_cost": True},
            chosen_x=3,
        )
        self.assertFalse(x_miss["delayed_triggered"])
        self.assertEqual(x_miss["destination"], "graveyard")

        cast_res = resolve_forgers_foundry_free_cast(
            source_id="ff-1",
            exiled_cards=[
                {"id": "c1", "name": "Opt", "linked_source_id": "ff-1"},
                {"id": "c2", "name": "Divination", "linked_source_id": "ff-1", "has_x_in_mana_cost": True},
                {"id": "other", "name": "Other", "linked_source_id": "ff-2"},
            ],
            chosen_ids=["c1", "c2"],
            is_sorcery_speed=True,
        )
        self.assertEqual([c["id"] for c in cast_res["stack_top_to_bottom"]], ["c2", "c1"])
        self.assertEqual(cast_res["cast_sequence"][1]["chosen_x"], 0)
        with self.assertRaises(ValueError):
            resolve_forgers_foundry_free_cast(source_id="ff-1", exiled_cards=[], chosen_ids=[], is_sorcery_speed=False)

    def test_p2_wire_sa_72_gonti_canny_acquisitor_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Gonti, Canny Acquisitor",
            CAP_GONTI_CANNY_ACQUISITOR,
            exact_indices=(),
            wired_indices=(0, 1),
        )

    def test_p2_wire_sa_72_gonti_canny_acquisitor_rulings(self) -> None:
        self.assertEqual(gonti_spell_cost_reduction(controller="p1", spell_owner="p2", generic_cost=2)["resulting_generic_cost"], 1)
        self.assertEqual(gonti_spell_cost_reduction(controller="p1", spell_owner="p1", generic_cost=2)["reduction"], 0)

        exiled = resolve_gonti_combat_damage_exile(
            controller="p1",
            damaged_player="p2",
            library_top_cards=[{"id": "stolen-land", "name": "Forest", "types": ["Land"]}],
        )
        self.assertTrue(exiled["exiled_now"]["face_down"])
        self.assertEqual(exiled["exiled_now"]["may_look"], ["p1"])

        # Playing exiled land leaves exile so it can't be played twice.
        played = resolve_gonti_combat_damage_exile(
            controller="p1",
            damaged_player="p2",
            library_top_cards=[],
            existing_exile=exiled["exile"],
            play_card_id="stolen-land",
            is_main_phase=True,
            stack_empty=True,
            land_plays_remaining=1,
        )
        self.assertTrue(played["played"]["left_exile"])
        self.assertEqual(played["exile"], [])

        # If controller leaves the game, cards remain face down indefinitely.
        left = resolve_gonti_combat_damage_exile(
            controller="p1",
            damaged_player="p2",
            library_top_cards=[],
            existing_exile=exiled["exile"],
            controller_left_game=True,
        )
        self.assertEqual(left["exile"][0]["may_look"], [])
        self.assertFalse(left["exile"][0]["may_play"])

    def test_p2_wire_sa_72_graywaters_fixer_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Graywater's Fixer",
            CAP_GRAYWATERS_FIXER,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_72_graywaters_fixer_rulings(self) -> None:
        self.assertEqual(OUTLAW_CREATURE_TYPES, frozenset({"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}))
        rogue = {"id": "r1", "name": "X-Rogue", "types": ["Creature"], "subtypes": ["Rogue"], "mana_value": 2}
        self.assertTrue(is_outlaw_card(rogue))
        self.assertEqual(graywaters_fixer_encore_cost(card=rogue)["encore_cost"], 2)
        self.assertFalse(graywaters_fixer_encore_cost(card=rogue, source_on_battlefield=False)["has_encore"])
        self.assertFalse(graywaters_fixer_encore_cost(card=rogue, source_id="r1")["has_encore"])

        act = resolve_graywaters_fixer_encore_activation(
            controller="p1",
            card=rogue,
            active_opponents=["p2", "p3"],
            token_controllers_at_end_step={"r1-encore-token-p3": "p3"},
        )
        self.assertEqual(act["exiled_as_cost"], "r1")
        self.assertEqual(len(act["tokens"]), 2)
        self.assertEqual(act["sacrificed_at_end_step"], ["r1-encore-token-p2"])
        self.assertEqual(act["retained_at_end_step"], ["r1-encore-token-p3"])

    def test_p2_wire_sa_72_hazezon_shaper_of_sand_exact_and_fail_closed(self) -> None:
        # Preserves node 0 (Desertwalk) as exact & lowerable.
        self._assert_fail_closed_and_exact(
            "Hazezon, Shaper of Sand",
            CAP_HAZEZON_SHAPER_OF_SAND,
            exact_indices=(0,),
            wired_indices=(1, 2),
        )

    def test_p2_wire_sa_72_hazezon_shaper_of_sand_rulings(self) -> None:
        desert = {"id": "d1", "name": "Arid Archway", "types": ["Land"], "subtypes": ["Desert"], "controller": "p1"}
        self.assertTrue(
            hazezon_can_play_from_graveyard(
                card=desert, is_main_phase=True, stack_empty=True, has_priority=True, land_plays_remaining=1
            )["allowed"]
        )
        self.assertFalse(
            hazezon_can_play_from_graveyard(
                card=desert, is_main_phase=True, stack_empty=True, has_priority=True, land_plays_remaining=1, is_activating_ability=True
            )["allowed"]
        )
        self.assertFalse(
            hazezon_can_play_from_graveyard(
                card=desert, is_main_phase=True, stack_empty=True, has_priority=True, land_plays_remaining=0
            )["allowed"]
        )
        etb = resolve_hazezon_desert_enters(controller="p1", entering_permanent=desert)
        self.assertTrue(etb["triggered"])
        self.assertEqual(len(etb["tokens"]), 2)
        self.assertEqual(etb["tokens"][0]["colors"], ("R", "G", "W"))

    def test_p2_wire_sa_72_heartless_conscription_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Heartless Conscription",
            CAP_HEARTLESS_CONSCRIPTION,
            exact_indices=(),
            wired_indices=(0,),
        )

    def test_p2_wire_sa_72_heartless_conscription_rulings(self) -> None:
        res = resolve_heartless_conscription(
            controller="p1",
            battlefield_permanents=[
                {"id": "c1", "name": "Grizzly Bears", "owner": "p2", "types": ["Creature"]},
                {"id": "l1", "name": "Animated Forest", "owner": "p2", "types": ["Land", "Creature"]},
                {"id": "t1", "name": "Goblin", "owner": "p2", "types": ["Creature"], "is_token": True},
                {"id": "a1", "name": "Sol Ring", "owner": "p2", "types": ["Artifact"]},
            ],
        )
        self.assertEqual(res["self_destination"], "exile")
        self.assertEqual([c["id"] for c in res["exiled_cards"]], ["c1", "l1"])
        self.assertTrue(res["exiled_cards"][1]["is_land"])
        self.assertFalse(res["exiled_cards"][1]["mana_of_any_type"])
        self.assertEqual(res["ceasing_tokens"], ["t1"])
        self.assertEqual([p["id"] for p in res["remaining_permanents"]], ["a1"])


if __name__ == "__main__":
    unittest.main()
