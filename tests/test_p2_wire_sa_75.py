"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-75``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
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
from common import resolve_pinned_card_db
from capability_registry_support import registry_with_fragment_caps_from_path, registry_without_caps

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_75_capabilities.json")
PROFILE = "commander_review"


class P2WireSa75Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = registry_with_fragment_caps_from_path(cls.base_reg, read_capability_registry_document(Path("quorune/rules/capability-registry.json")), FRAGMENT_PATH)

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

        reg_without = registry_without_caps(self.base_reg, cap_id, normalize_dependencies=True)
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
        card = self.db.lookup("Assaultron Dominator")
        ir = compile_oracle_card(card, capability_registry=self.base_reg, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(2, len(nodes))
        self.assertTrue(all(n.lowerable and n.exact and not n.residual_ids for n in nodes))
        self.assertEqual("fixed-counter-public-attack-trigger-v1", nodes[-1].template_id)
        self.assertIn(CAP_ASSAULTRON_DOMINATOR, nodes[-1].capability_dependencies)
        programs = generated_programs(self.db, card, capability_registry=self.base_reg, capability_profile=PROFILE)
        self.assertEqual(2, len(programs))
        missing = registry_without_caps(self.base_reg, CAP_ASSAULTRON_DOMINATOR, normalize_dependencies=True)
        denied = compile_oracle_card(card, capability_registry=missing, capability_profile=PROFILE)
        self.assertTrue(all(n.exact for n in denied.faces[0].nodes[:-1]))
        self.assertFalse(denied.faces[0].nodes[-1].exact)
        blockers = {b for r in denied.faces[0].residuals for b in r.blockers}
        self.assertIn("capability:missing:" + CAP_ASSAULTRON_DOMINATOR, blockers)
        unregistered = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        # Without a registry the generic trigger gate reports untrusted mechanics.
        self.assertNotEqual("exact", unregistered.status)
        attack = unregistered.faces[0].nodes[-1]
        self.assertEqual(nodes[-1].template_id, attack.template_id)
        self.assertFalse(attack.exact)
        self.assertTrue(attack.residual_ids)
        attack_blockers = {b for r in unregistered.material_residuals
                           if r.residual_id in attack.residual_ids for b in r.blockers}
        self.assertLessEqual({"mechanic:fixed-counter-event-trigger", "mechanic:fixed-optional-mana-payment"},
                             attack_blockers)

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
