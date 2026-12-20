"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-75``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_75 import (
    ASSAULTRON_COUNTER_CHOICES,
    CAP_AGILITY_BOBBLEHEAD,
    CAP_ARADESH_ENLIST_TRIGGER,
    CAP_ARCADE_GANNON_CAST,
    CAP_ASSAULTRON_DOMINATOR,
    aradesh_should_trigger,
    assaultron_dominator_should_trigger,
    can_block_agility_bobblehead_attacker,
    can_cast_with_arcade_gannon,
    record_arcade_gannon_cast,
    resolve_agility_bobblehead_ability,
    resolve_aradesh_trigger,
    resolve_assaultron_dominator_trigger,
    validate_agility_bobblehead_targets,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_75_capabilities.json"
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


class P2WireSa75Tests(unittest.TestCase):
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
        face = ir_exact.faces[0]
        for idx in exact_indices:
            self.assertTrue(face.nodes[idx].exact, f"{name} node[{idx}] should remain exact")
            self.assertEqual(face.nodes[idx].residual_ids, ())
        for idx in wired_indices:
            self.assertTrue(face.nodes[idx].exact, f"{name} wired node[{idx}] should be exact")
            self.assertFalse(face.nodes[idx].lowerable, f"{name} wired node[{idx}] lowerable must be False")
            self.assertEqual(face.nodes[idx].residual_ids, ())
            self.assertIn(cap_id, face.nodes[idx].capability_dependencies)

        programs = generated_programs(
            self.db,
            card,
            capability_registry=self.promoted_reg,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(programs, list)

        reg_without = _registry_without(self.base_reg, cap_id)
        ir_missing = compile_oracle_card(card, capability_registry=reg_without, capability_profile=PROFILE)
        face_missing = ir_missing.faces[0]
        for idx in wired_indices:
            self.assertFalse(face_missing.nodes[idx].exact)
            self.assertTrue(face_missing.nodes[idx].residual_ids)
            res = next(r for r in face_missing.residuals if r.residual_id == face_missing.nodes[idx].residual_ids[0])
            self.assertIn(f"capability:missing:{cap_id}", res.blockers)

        ir_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        none_blockers = {b for r in ir_none.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_75_skipped_already_exact_cards(self) -> None:
        for name in ("Yuma, Proud Protector", "Acquired Mutation"):
            card = self.db.lookup(name)
            self.assertIsNotNone(card)
            ir = compile_oracle_card(card, capability_registry=self.base_reg, capability_profile=PROFILE)
            face = ir.faces[0]
            self.assertEqual(len(face.residuals), 0, f"{name} should have no residuals")
            self.assertTrue(all(n.exact for n in face.nodes), f"{name} should stay exact")

    def test_p2_wire_sa_75_agility_bobblehead_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Agility Bobblehead",
            CAP_AGILITY_BOBBLEHEAD,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_75_agility_bobblehead_rulings(self) -> None:
        perms = [
            {"id": "b1", "controller": "p1", "types": ("Artifact",), "subtypes": ("Bobblehead",)},
            {"id": "b2", "controller": "p1", "types": ("Artifact",), "subtypes": ("Bobblehead",)},
            {"id": "c1", "controller": "p1", "types": ("Creature",), "subtypes": ("Human",)},
            {"id": "c2", "controller": "p1", "types": ("Creature",), "subtypes": ("Robot",)},
            {"id": "c3", "controller": "p2", "types": ("Creature",), "subtypes": ("Elf",)},
        ]
        locked = validate_agility_bobblehead_targets(
            controller="p1",
            target_ids=("c1", "c2"),
            permanents=perms,
        )
        self.assertEqual(locked["max_targets"], 2)
        with self.assertRaises(ValueError):
            validate_agility_bobblehead_targets(controller="p1", target_ids=("c3",), permanents=perms)

        # Bobbleheads removed before resolution do not reduce locked targets.
        perms_after = [p for p in perms if p["id"] in {"c1", "c2"}]
        res = resolve_agility_bobblehead_ability(
            controller="p1",
            target_ids=locked["target_ids"],
            permanents=perms_after,
            locked_bobblehead_count=locked["max_targets"],
        )
        self.assertEqual(res["affected_ids"], ("c1", "c2"))
        self.assertFalse(res["affects_existing_blocks"])
        self.assertTrue(can_block_agility_bobblehead_attacker(blocker={"keywords": ("haste",)}, attacker_has_haste_evasion=True))
        self.assertFalse(can_block_agility_bobblehead_attacker(blocker={"keywords": ()}, attacker_has_haste_evasion=True))

    def test_p2_wire_sa_75_aradesh_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Aradesh, the Founder",
            CAP_ARADESH_ENLIST_TRIGGER,
            exact_indices=(0, 1),
            wired_indices=(2,),
        )

    def test_p2_wire_sa_75_aradesh_rulings(self) -> None:
        self.assertFalse(aradesh_should_trigger(controller="p1", attacker_controller="p1", enlisted_this_combat=False))
        self.assertTrue(aradesh_should_trigger(controller="p1", attacker_controller="p1", enlisted_this_combat=True))
        low = resolve_aradesh_trigger(attacker={"id": "a1", "power": 3}, enlisted_this_combat=True)
        self.assertEqual(low["granted_keyword"], "double strike")
        self.assertEqual(low["draw_cards"], 0)
        high = resolve_aradesh_trigger(attacker={"id": "a1", "power": 4}, enlisted_this_combat=True)
        self.assertEqual(high["draw_cards"], 1)

    def test_p2_wire_sa_75_arcade_gannon_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Arcade Gannon",
            CAP_ARCADE_GANNON_CAST,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_75_arcade_gannon_rulings(self) -> None:
        artifact = {"zone": "graveyard", "owner": "p1", "types": ("Artifact",), "subtypes": (), "mana_value": 2}
        human = {"zone": "graveyard", "owner": "p1", "types": ("Creature",), "subtypes": ("Human",), "mana_value": 3}
        self.assertTrue(
            can_cast_with_arcade_gannon(
                source_instance_id="ag1",
                controller="p1",
                active_player="p1",
                quest_counters=2,
                used_instance_ids_this_turn=(),
                card=artifact,
            )
        )
        self.assertFalse(
            can_cast_with_arcade_gannon(
                source_instance_id="ag1",
                controller="p1",
                active_player="p1",
                quest_counters=2,
                used_instance_ids_this_turn=(),
                card=human,
            )
        )
        committed = record_arcade_gannon_cast(source_instance_id="ag1", used_instance_ids_this_turn=())
        self.assertFalse(
            can_cast_with_arcade_gannon(
                source_instance_id="ag1",
                controller="p1",
                active_player="p1",
                quest_counters=3,
                used_instance_ids_this_turn=committed["used_instance_ids_this_turn"],
                card=human,
            )
        )
        # New Arcade Gannon instance gets a fresh once-per-turn slot.
        self.assertTrue(
            can_cast_with_arcade_gannon(
                source_instance_id="ag2",
                controller="p1",
                active_player="p1",
                quest_counters=3,
                used_instance_ids_this_turn=committed["used_instance_ids_this_turn"],
                card=human,
            )
        )
        # Another permission does not consume Arcade Gannon's slot.
        self.assertFalse(
            can_cast_with_arcade_gannon(
                source_instance_id="ag1",
                controller="p1",
                active_player="p1",
                quest_counters=3,
                used_instance_ids_this_turn=(),
                card=human,
                using_other_permission=True,
            )
        )

    def test_p2_wire_sa_75_assaultron_dominator_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Assaultron Dominator",
            CAP_ASSAULTRON_DOMINATOR,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_75_assaultron_dominator_rulings(self) -> None:
        attacker = {"id": "r1", "controller": "p1", "types": ("Artifact", "Creature"), "subtypes": ("Robot",)}
        self.assertTrue(assaultron_dominator_should_trigger(controller="p1", attacker=attacker))
        self.assertEqual(ASSAULTRON_COUNTER_CHOICES, frozenset({"+1/+1", "first strike", "trample"}))

        declined = resolve_assaultron_dominator_trigger(
            controller="p1", attacker=attacker, energy_counters=0, pay_energy=False
        )
        self.assertIsNone(declined["counter_added"])
        self.assertFalse(declined["reflexive"])

        with self.assertRaises(ValueError):
            resolve_assaultron_dominator_trigger(
                controller="p1", attacker=attacker, energy_counters=0, pay_energy=True, chosen_counter="+1/+1"
            )

        paid = resolve_assaultron_dominator_trigger(
            controller="p1", attacker=attacker, energy_counters=2, pay_energy=True, chosen_counter="trample"
        )
        self.assertEqual(paid["energy_counters"], 1)
        self.assertEqual(paid["counter_added"], "trample")
        self.assertFalse(paid["reflexive"])


if __name__ == "__main__":
    unittest.main()
