"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-76``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_76 import (
    CAP_BATTLE_OF_HOOVER_DAM,
    CAP_BEHEMOTH_OF_VAULT_0,
    CAP_BLOATFLY_SWARM,
    CAP_BROTHERHOOD_OUTCAST,
    CAP_BROTHERHOOD_SCRIBE,
    CAP_BUTCH_DELORIA,
    apply_finality_counter_zone_replacement,
    apply_shield_counter_replacement,
    brotherhood_scribe_should_trigger,
    choose_battle_of_hoover_dam_mode,
    resolve_battle_of_hoover_dam_legion_trigger,
    resolve_battle_of_hoover_dam_ncr_trigger,
    resolve_behemoth_of_vault_0_dies_trigger,
    resolve_behemoth_of_vault_0_reflexive_destroy,
    resolve_bloatfly_swarm_damage_replacement,
    resolve_brotherhood_outcast_etb,
    resolve_brotherhood_scribe_trigger,
    resolve_butch_deloria_activate,
    resolve_butch_deloria_attack_trigger,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_76_capabilities.json"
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


class P2WireSa76Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, registry: CapabilityRegistry):
        card = self.db.lookup(name)
        self.assertIsNotNone(card, f"missing card {name}")
        return compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)

    # 1. Battle of Hoover Dam
    def test_p2_wire_sa_76_battle_of_hoover_dam_exact_and_fail_closed(self) -> None:
        card = self.db.lookup("Battle of Hoover Dam")
        ir = self._compile("Battle of Hoover Dam", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.residuals, ())
        for node in face.nodes:
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertTrue(node.template_id.startswith("p2-sa-76-battle-of-hoover-dam-"))
        self.assertIsInstance(
            generated_programs(
                self.db,
                card,
                capability_registry=self.promoted_reg,
                capability_profile=PROFILE,
            ),
            list,
        )

        missing = _registry_without(self.promoted_reg, CAP_BATTLE_OF_HOOVER_DAM)
        blocked_ir = self._compile("Battle of Hoover Dam", missing)
        self.assertTrue(blocked_ir.faces[0].residuals)
        self.assertIn(
            f"capability:missing:{CAP_BATTLE_OF_HOOVER_DAM}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_76_battle_of_hoover_dam_rulings(self) -> None:
        # No choice made (e.g., became a copy): neither trigger fires.
        self.assertIsNone(choose_battle_of_hoover_dam_mode(None))
        ncr_none = resolve_battle_of_hoover_dam_ncr_trigger(
            chosen_mode=None,
            controller="p1",
            target_card={"id": "c1", "owner": "p1", "types": ("Creature",), "mana_value": 2},
        )
        self.assertFalse(ncr_none["triggered"])
        legion_none = resolve_battle_of_hoover_dam_legion_trigger(
            chosen_mode=None,
            controller="p1",
            dying_creature={"id": "c1", "controller": "p1"},
            target_creature={"id": "c2", "controller": "p1", "plus1_counters": 0},
        )
        self.assertFalse(legion_none["triggered"])

        # NCR returns MV <= 3 creature card with finality counter.
        ncr = resolve_battle_of_hoover_dam_ncr_trigger(
            chosen_mode="NCR",
            controller="p1",
            target_card={"id": "c1", "owner": "p1", "types": ("Creature",), "mana_value": 3},
        )
        self.assertTrue(ncr["triggered"])
        self.assertEqual(ncr["finality_counters_added"], 1)

        # Legion puts two +1/+1 counters on target creature you control.
        legion = resolve_battle_of_hoover_dam_legion_trigger(
            chosen_mode="Legion",
            controller="p1",
            dying_creature={"id": "c1", "controller": "p1"},
            target_creature={"id": "c2", "controller": "p1", "plus1_counters": 1},
        )
        self.assertTrue(legion["triggered"])
        self.assertEqual(legion["new_plus1_counters"], 3)

        # Finality counter applies even without abilities, multiple are redundant,
        # and does not stop moves to zones other than graveyard.
        rep_gy = apply_finality_counter_zone_replacement(
            from_zone="battlefield",
            to_zone="graveyard",
            finality_counters=2,
            has_abilities=False,
        )
        self.assertTrue(rep_gy["replaced"])
        self.assertEqual(rep_gy["destination"], "exile")
        rep_hand = apply_finality_counter_zone_replacement(
            from_zone="battlefield",
            to_zone="hand",
            finality_counters=1,
            has_abilities=True,
        )
        self.assertFalse(rep_hand["replaced"])
        self.assertEqual(rep_hand["destination"], "hand")

    # 2. Behemoth of Vault 0
    def test_p2_wire_sa_76_behemoth_of_vault_0_exact_and_fail_closed(self) -> None:
        ir = self._compile("Behemoth of Vault 0", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(face.nodes[1].exact)
        self.assertTrue(face.nodes[1].lowerable)
        self.assertEqual(face.nodes[1].template_id, "place-fixed-player-counter-controller-v1")
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[2].lowerable)
        self.assertEqual(face.nodes[2].template_id, "p2-sa-76-behemoth-of-vault-0-dies-v1")

        missing = _registry_without(self.promoted_reg, CAP_BEHEMOTH_OF_VAULT_0)
        blocked_ir = self._compile("Behemoth of Vault 0", missing)
        self.assertTrue(blocked_ir.faces[0].residuals)
        self.assertIn(
            f"capability:missing:{CAP_BEHEMOTH_OF_VAULT_0}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_76_behemoth_of_vault_0_rulings(self) -> None:
        # Illegal target at resolution prevents paying energy.
        illegal = resolve_behemoth_of_vault_0_dies_trigger(
            controller="p1",
            available_energy=6,
            target_permanent={"id": "p_art", "types": ("Artifact",), "mana_value": 4},
            target_is_legal=False,
            pay_energy=True,
        )
        self.assertFalse(illegal["resolved"])
        self.assertEqual(illegal["energy_paid"], 0)
        self.assertIsNone(illegal["reflexive_trigger"])

        # Cannot pay more energy than available.
        with self.assertRaises(ValueError):
            resolve_behemoth_of_vault_0_dies_trigger(
                controller="p1",
                available_energy=2,
                target_permanent={"id": "p_art", "types": ("Artifact",), "mana_value": 4},
                target_is_legal=True,
                pay_energy=True,
            )

        # Valid payment creates targetless reflexive destroy trigger.
        paid = resolve_behemoth_of_vault_0_dies_trigger(
            controller="p1",
            available_energy=4,
            target_permanent={"id": "p_art", "types": ("Artifact",), "mana_value": 3},
            target_is_legal=True,
            pay_energy=True,
        )
        self.assertTrue(paid["resolved"])
        self.assertEqual(paid["energy_paid"], 3)
        self.assertEqual(paid["remaining_energy"], 1)
        self.assertFalse(paid["reflexive_trigger"]["has_target"])

        destroyed = resolve_behemoth_of_vault_0_reflexive_destroy(
            target_permanent={"id": "p_art", "indestructible": False}
        )
        self.assertTrue(destroyed["destroyed"])

    # 3. Bloatfly Swarm
    def test_p2_wire_sa_76_bloatfly_swarm_exact_and_fail_closed(self) -> None:
        ir = self._compile("Bloatfly Swarm", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].lowerable)
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(face.nodes[1].lowerable)
        self.assertEqual(face.nodes[1].template_id, "fixed-self-entry-counter-v1")
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[2].lowerable)
        self.assertEqual(face.nodes[2].template_id, "p2-sa-76-bloatfly-swarm-prevention-v1")

        missing = _registry_without(self.promoted_reg, CAP_BLOATFLY_SWARM)
        blocked_ir = self._compile("Bloatfly Swarm", missing)
        self.assertTrue(blocked_ir.faces[0].residuals)
        self.assertIn(
            f"capability:missing:{CAP_BLOATFLY_SWARM}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_76_bloatfly_swarm_rulings(self) -> None:
        # Preventable damage prevents damage, removes counters, gives each player rad counters.
        prev = resolve_bloatfly_swarm_damage_replacement(
            damage=3,
            plus1_counters=5,
            players=("p1", "p2", "p3"),
            damage_can_be_prevented=True,
        )
        self.assertEqual(prev["damage_dealt"], 0)
        self.assertEqual(prev["damage_prevented"], 3)
        self.assertEqual(prev["counters_removed"], 3)
        self.assertEqual(prev["remaining_plus1_counters"], 2)
        self.assertEqual(prev["rad_counters_given"], {"p1": 3, "p2": 3, "p3": 3})

        # Unpreventable damage is still dealt, still removes counters, still gives rad counters.
        unprev = resolve_bloatfly_swarm_damage_replacement(
            damage=4,
            plus1_counters=2,
            players=("p1", "p2"),
            damage_can_be_prevented=False,
        )
        self.assertEqual(unprev["damage_dealt"], 4)
        self.assertEqual(unprev["damage_prevented"], 0)
        self.assertEqual(unprev["counters_removed"], 2)
        self.assertEqual(unprev["remaining_plus1_counters"], 0)
        self.assertEqual(unprev["rad_counters_given"], {"p1": 2, "p2": 2})

        # Zero +1/+1 counters -> replacement does not apply.
        none_left = resolve_bloatfly_swarm_damage_replacement(
            damage=2,
            plus1_counters=0,
            players=("p1", "p2"),
        )
        self.assertFalse(none_left["replaced"])
        self.assertEqual(none_left["damage_dealt"], 2)

    # 4. Brotherhood Outcast
    def test_p2_wire_sa_76_brotherhood_outcast_exact_and_fail_closed(self) -> None:
        ir = self._compile("Brotherhood Outcast", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.residuals, ())
        for node in face.nodes:
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertTrue(node.template_id.startswith("p2-sa-76-brotherhood-outcast-"))

        missing = _registry_without(self.promoted_reg, CAP_BROTHERHOOD_OUTCAST)
        blocked_ir = self._compile("Brotherhood Outcast", missing)
        self.assertTrue(blocked_ir.faces[0].residuals)
        self.assertIn(
            f"capability:missing:{CAP_BROTHERHOOD_OUTCAST}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_76_brotherhood_outcast_rulings(self) -> None:
        # Aura returned without targeting attaches to legal (even hexproof) permanent.
        aura_ok = resolve_brotherhood_outcast_etb(
            controller="p1",
            mode="reanimate_aura_equipment",
            target_card={"id": "a1", "owner": "p1", "subtypes": ("Aura",), "mana_value": 2},
            enchant_target={"id": "opp_hex", "legal_for_enchant": True},
        )
        self.assertTrue(aura_ok["returned"])
        self.assertFalse(aura_ok["targeted_attachment"])

        # Aura with no legal permanent to attach to remains in graveyard.
        aura_fail = resolve_brotherhood_outcast_etb(
            controller="p1",
            mode="reanimate_aura_equipment",
            target_card={"id": "a1", "owner": "p1", "subtypes": ("Aura",), "mana_value": 2},
            enchant_target=None,
        )
        self.assertFalse(aura_fail["returned"])
        self.assertEqual(aura_fail["destination"], "graveyard")

        # Shield counter: multiple counters remove only 1 on damage; survives losing abilities;
        # does not prevent sacrifice; unpreventable damage still deals damage and removes 1.
        dmg_prev = apply_shield_counter_replacement(
            event="damage",
            shield_counters=2,
            damage=5,
            damage_can_be_prevented=True,
            has_abilities=False,
        )
        self.assertEqual(dmg_prev["damage_dealt"], 0)
        self.assertEqual(dmg_prev["shield_counters_removed"], 1)
        self.assertEqual(dmg_prev["remaining_shield_counters"], 1)

        dmg_unprev = apply_shield_counter_replacement(
            event="damage",
            shield_counters=1,
            damage=1,
            damage_can_be_prevented=False,
            source_has_deathtouch=True,
        )
        self.assertEqual(dmg_unprev["damage_dealt"], 1)
        self.assertEqual(dmg_unprev["shield_counters_removed"], 1)
        self.assertTrue(dmg_unprev["deathtouch_damage_marked"])

        sac = apply_shield_counter_replacement(event="sacrifice", shield_counters=1)
        self.assertFalse(sac["replaced"])

    # 5. Brotherhood Scribe
    def test_p2_wire_sa_76_brotherhood_scribe_exact_and_fail_closed(self) -> None:
        ir = self._compile("Brotherhood Scribe", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertEqual(face.nodes[0].template_id, "place-fixed-player-counter-controller-v1")
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.nodes[1].template_id, "p2-sa-76-brotherhood-scribe-trigger-v1")

        missing = _registry_without(self.promoted_reg, CAP_BROTHERHOOD_SCRIBE)
        blocked_ir = self._compile("Brotherhood Scribe", missing)
        self.assertTrue(blocked_ir.faces[0].residuals)
        self.assertIn(
            f"capability:missing:{CAP_BROTHERHOOD_SCRIBE}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_76_brotherhood_scribe_rulings(self) -> None:
        self.assertTrue(brotherhood_scribe_should_trigger(energy_gained=4, is_your_turn=True))
        self.assertFalse(brotherhood_scribe_should_trigger(energy_gained=4, is_your_turn=False))
        self.assertFalse(brotherhood_scribe_should_trigger(energy_gained=0, is_your_turn=True))
        pump = resolve_brotherhood_scribe_trigger(
            controller="p1",
            creatures=(
                {"id": "c1", "controller": "p1"},
                {"id": "c2", "controller": "p2"},
                {"id": "c3", "controller": "p1"},
            ),
        )
        self.assertEqual(pump["affected_creature_ids"], ["c1", "c3"])
        self.assertEqual(pump["power_delta"], 1)
        self.assertEqual(pump["toughness_delta"], 1)

    # 6. Butch DeLoria, Tunnel Snake
    def test_p2_wire_sa_76_butch_deloria_exact_and_fail_closed(self) -> None:
        ir = self._compile("Butch DeLoria, Tunnel Snake", self.promoted_reg)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.residuals, ())
        self.assertTrue(face.nodes[0].exact)
        self.assertTrue(face.nodes[0].lowerable)
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.nodes[1].template_id, "p2-sa-76-butch-deloria-attack-v1")
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[2].lowerable)
        self.assertEqual(face.nodes[2].template_id, "p2-sa-76-butch-deloria-activate-v1")

        missing = _registry_without(self.promoted_reg, CAP_BUTCH_DELORIA)
        blocked_ir = self._compile("Butch DeLoria, Tunnel Snake", missing)
        self.assertTrue(blocked_ir.faces[0].residuals)
        self.assertIn(
            f"capability:missing:{CAP_BUTCH_DELORIA}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_76_butch_deloria_rulings(self) -> None:
        # Permanent that is both Rogue and Snake is counted ONLY ONCE; self excluded.
        pump = resolve_butch_deloria_attack_trigger(
            controller="p1",
            source_id="butch",
            permanents=(
                {"id": "butch", "controller": "p1", "subtypes": ("Human", "Rogue")},
                {"id": "both", "controller": "p1", "subtypes": ("Rogue", "Snake")},
                {"id": "snake", "controller": "p1", "subtypes": ("Snake",)},
                {"id": "opp_rogue", "controller": "p2", "subtypes": ("Rogue",)},
            ),
        )
        self.assertEqual(pump["counted_ids"], ["both", "snake"])
        self.assertEqual(pump["power_delta"], 2)
        self.assertEqual(pump["toughness_delta"], 2)

        # Activated ability targets another creature, adds menace counter + Rogue subtype.
        with self.assertRaises(ValueError):
            resolve_butch_deloria_activate(
                source_id="butch",
                target_creature={"id": "butch", "subtypes": ("Human", "Rogue")},
            )
        act = resolve_butch_deloria_activate(
            source_id="butch",
            target_creature={"id": "ally", "subtypes": ("Bear",)},
        )
        self.assertEqual(act["menace_counters_added"], 1)
        self.assertEqual(act["new_subtypes"], ["Bear", "Rogue"])


if __name__ == "__main__":
    unittest.main()
