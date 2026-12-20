"""Tests for ``sa-13`` Commander precon batch wiring and rulings."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
CAPABILITY_SCRAPSHOOTER = 'trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment'
CAPABILITY_SERRA_AVENGER = 'casting.prohibition.own_first_three_turns'
CAPABILITY_TANGLEWEAVE_ARMOR = 'continuous.equipment.pump_greatest_commander_mana_value'
CAPABILITY_UNDEAD_BUTLER = 'trigger.dies.optional_exile_self_reflexive_return_creature'
CAPABILITY_WOJEK_INVESTIGATOR = 'trigger.upkeep.investigate_per_opponent_larger_hand'
SCRAPSHOOTER_DEPS = ('trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment', 'casting.additional_cost.gift_card_spell', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
SERRA_AVENGER_DEPS = ('casting.prohibition.own_first_three_turns', 'casting.prohibition.fixed_public')
TANGLEWEAVE_ARMOR_DEPS = ('continuous.equipment.pump_greatest_commander_mana_value', 'attachment.equip.fixed_mana', 'format.commander.designated_construction')
UNDEAD_BUTLER_DEPS = ('trigger.dies.optional_exile_self_reflexive_return_creature', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
WOJEK_INVESTIGATOR_DEPS = ('trigger.upkeep.investigate_per_opponent_larger_hand', 'token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_13 import (
    CLUE_TOKEN_SPEC,
    CommanderSnapshot,
    GraveyardCardSnapshot,
    ScrapshooterTargetCandidate,
    greatest_commander_mana_value,
    resolve_scrapshooter_etb,
    resolve_undead_butler_dies,
    resolve_wojek_investigator_upkeep,
    sa_13_state_digest,
    scrapshooter_legal_targets,
    scrapshooter_trigger_should_fire,
    serra_avenger_cast_allowed,
    tangleweave_armor_bonus,
    undead_butler_reflexive_targets,
    wojek_investigator_clue_count,
)
from common import resolve_pinned_card_db

PROFILE = "commander_duel"
PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_TEST_CARDS_DB",
        resolve_pinned_card_db(),
    )
)
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_13_capabilities.json")


def _registry_raw(base: CapabilityRegistry) -> dict[str, object]:
    reg_path = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
    return read_capability_registry_document(reg_path)


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _registry_raw(base)
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in fragment["capabilities"]:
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


def _registry_without(base: CapabilityRegistry, cap_id: str) -> CapabilityRegistry:
    raw = _registry_raw(base)
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [c for c in caps if c.get("id") != cap_id]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep != cap_id]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir: object) -> set[str]:
    return {
        blocker
        for residual in ir.material_residuals  # type: ignore[attr-defined]
        for blocker in residual.blockers
    }


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(PINNED_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class P2WireSa13Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = _registry_with_fragment_caps(base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _assert_card_exact_and_fail_closed(
        self,
        *,
        name: str,
        cap_id: str,
        deps: tuple[str, ...],
        expected_node_count: int,
        kept_exact_indices: tuple[tuple[int, str], ...],
        wired_indices: tuple[int, ...],
        expected_program_count: int,
    ) -> None:
        rec = self.db.lookup(name, fuzzy=False)
        self.assertIsNotNone(rec, name)

        ir = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, f"{name} residuals={ir.material_residuals!r}")
        self.assertEqual((), ir.material_residuals)
        self.assertTrue(ir.faces[0].exact)
        self.assertEqual(expected_node_count, len(ir.faces[0].nodes))

        for idx, template_id in kept_exact_indices:
            self.assertTrue(ir.faces[0].nodes[idx].exact)
            self.assertEqual(template_id, ir.faces[0].nodes[idx].template_id)

        for idx in wired_indices:
            node = ir.faces[0].nodes[idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(tuple(sorted(deps)), node.capability_dependencies)
            self.assertEqual(PROFILE, node.capability_profile)
            self.assertTrue(node.capability_closure)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(expected_program_count, len(programs))
        for prog in programs:
            self.assertEqual(rec.oracle_id, prog.oracle_id)
            self.assertTrue(prog.key)

        reg_without = _registry_without(self.base_registry, cap_id)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_sa_13_scrapshooter_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Scrapshooter",
            cap_id=CAPABILITY_SCRAPSHOOTER,
            deps=SCRAPSHOOTER_DEPS,
            expected_node_count=3,
            kept_exact_indices=(
                (0, "gift-permanent-etb-conditional-v1"),
                (1, "printed-keyword-list-v1"),
            ),
            wired_indices=(2,),
            expected_program_count=2,
        )

    def test_p2_wire_sa_13_serra_avenger_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Serra Avenger",
            cap_id=CAPABILITY_SERRA_AVENGER,
            deps=SERRA_AVENGER_DEPS,
            expected_node_count=2,
            kept_exact_indices=((1, "printed-keyword-list-v1"),),
            wired_indices=(0,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_13_tangleweave_armor_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Tangleweave Armor",
            cap_id=CAPABILITY_TANGLEWEAVE_ARMOR,
            deps=TANGLEWEAVE_ARMOR_DEPS,
            expected_node_count=3,
            kept_exact_indices=(
                (0, "create-attached-equipment-token-v2"),
                (2, "printed-keyword-list-v1"),
            ),
            wired_indices=(1,),
            expected_program_count=3,
        )

    def test_p2_wire_sa_13_the_elder_dragon_war_already_exact(self) -> None:
        rec = self.db.lookup("The Elder Dragon War", fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(4, len(ir.faces[0].nodes))
        self.assertEqual("read-ahead-saga-entry-choice-v1", ir.faces[0].nodes[0].template_id)

    def test_p2_wire_sa_13_undead_butler_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Undead Butler",
            cap_id=CAPABILITY_UNDEAD_BUTLER,
            deps=UNDEAD_BUTLER_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "mill-fixed-controller-v1"),),
            wired_indices=(1,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_13_wojek_investigator_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Wojek Investigator",
            cap_id=CAPABILITY_WOJEK_INVESTIGATOR,
            deps=WOJEK_INVESTIGATOR_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "printed-keyword-list-v1"),),
            wired_indices=(1,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_13_scrapshooter_rulings(self) -> None:
        rec = self.db.lookup("Scrapshooter", fuzzy=False)
        self.assertEqual(8, len(_fetch_rulings(rec.oracle_id)))
        perms = (
            ScrapshooterTargetCandidate("own-art", "p1", ("Artifact",)),
            ScrapshooterTargetCandidate("opp-art", "p2", ("Artifact",)),
            ScrapshooterTargetCandidate("opp-enc", "p2", ("Enchantment",)),
            ScrapshooterTargetCandidate("opp-cre", "p2", ("Creature",)),
            ScrapshooterTargetCandidate("opp-ind", "p2", ("Artifact",), indestructible=True),
        )
        self.assertFalse(scrapshooter_trigger_should_fire(gift_promised=False))
        self.assertFalse(scrapshooter_trigger_should_fire(gift_promised=True, is_copy_of_permanent=True))
        self.assertEqual(
            ("opp-art", "opp-enc", "opp-ind"),
            scrapshooter_legal_targets(controller="p1", permanents=perms),
        )
        self.assertEqual(
            {"fired": True, "destroyed": "opp-art", "reason": "destroyed"},
            resolve_scrapshooter_etb(controller="p1", gift_promised=True, target_id="opp-art", permanents=perms),
        )
        self.assertEqual(
            {"fired": True, "destroyed": None, "reason": "indestructible"},
            resolve_scrapshooter_etb(controller="p1", gift_promised=True, target_id="opp-ind", permanents=perms),
        )
        self.assertEqual(
            {"fired": False, "destroyed": None, "reason": "gift_not_promised"},
            resolve_scrapshooter_etb(controller="p1", gift_promised=False, target_id="opp-art", permanents=perms),
        )

    def test_p2_wire_sa_13_serra_avenger_rulings(self) -> None:
        rec = self.db.lookup("Serra Avenger", fuzzy=False)
        self.assertEqual(3, len(_fetch_rulings(rec.oracle_id)))
        for turn in (1, 2, 3):
            self.assertFalse(
                serra_avenger_cast_allowed(
                    caster="p1",
                    active_player="p1",
                    turns_taken_by_caster=turn,
                    has_flash_or_instant_speed=True,
                )
            )
        # Turn 4 (including via extra turn) is allowed.
        self.assertTrue(
            serra_avenger_cast_allowed(caster="p1", active_player="p1", turns_taken_by_caster=4)
        )
        # Another player's 1st/2nd/3rd turn is allowed if instant-speed permission exists.
        self.assertTrue(
            serra_avenger_cast_allowed(
                caster="p1",
                active_player="p2",
                turns_taken_by_caster=1,
                has_flash_or_instant_speed=True,
            )
        )
        self.assertFalse(
            serra_avenger_cast_allowed(
                caster="p1",
                active_player="p2",
                turns_taken_by_caster=1,
                has_flash_or_instant_speed=False,
            )
        )

    def test_p2_wire_sa_13_tangleweave_armor_rulings(self) -> None:
        rec = self.db.lookup("Tangleweave Armor", fuzzy=False)
        self.assertEqual(5, len(_fetch_rulings(rec.oracle_id)))
        commanders = (
            CommanderSnapshot("c1", "p1", "command", 3),
            CommanderSnapshot("c2", "p1", "graveyard", 6),
            CommanderSnapshot("opp", "p2", "battlefield", 10),
        )
        self.assertEqual(6, greatest_commander_mana_value(controller="p1", commanders=commanders))
        self.assertEqual((6, 6), tangleweave_armor_bonus(controller="p1", commanders=commanders))
        self.assertEqual((0, 0), tangleweave_armor_bonus(controller="p3", commanders=commanders))

    def test_p2_wire_sa_13_undead_butler_reflexive_rulings(self) -> None:
        gy = (
            GraveyardCardSnapshot("self", "p1", ("Creature", "Zombie")),
            GraveyardCardSnapshot("ally", "p1", ("Creature", "Skeleton")),
            GraveyardCardSnapshot("spell", "p1", ("Sorcery",)),
            GraveyardCardSnapshot("opp", "p2", ("Creature",)),
        )
        self.assertEqual(
            (),
            undead_butler_reflexive_targets(
                controller="p1", self_object_id="self", self_was_exiled=False, graveyard=gy
            ),
        )
        self.assertEqual(
            ("ally",),
            undead_butler_reflexive_targets(
                controller="p1", self_object_id="self", self_was_exiled=True, graveyard=gy
            ),
        )
        self.assertEqual(
            {"exiled_self": True, "reflexive_triggered": True, "returned_to_hand": "ally"},
            resolve_undead_butler_dies(
                controller="p1",
                self_object_id="self",
                self_in_graveyard=True,
                choose_to_exile=True,
                target_creature_id="ally",
                graveyard=gy,
            ),
        )
        self.assertEqual(
            {"exiled_self": True, "reflexive_triggered": True, "returned_to_hand": None},
            resolve_undead_butler_dies(
                controller="p1",
                self_object_id="self",
                self_in_graveyard=True,
                choose_to_exile=True,
                target_creature_id="self",
                graveyard=gy,
            ),
        )
        self.assertEqual(
            {"exiled_self": False, "reflexive_triggered": False, "returned_to_hand": None},
            resolve_undead_butler_dies(
                controller="p1",
                self_object_id="self",
                self_in_graveyard=True,
                choose_to_exile=False,
                target_creature_id="ally",
                graveyard=gy,
            ),
        )

    def test_p2_wire_sa_13_wojek_investigator_rulings(self) -> None:
        rec = self.db.lookup("Wojek Investigator", fuzzy=False)
        self.assertEqual(5, len(_fetch_rulings(rec.oracle_id)))
        self.assertEqual(
            2,
            wojek_investigator_clue_count(
                controller="p1",
                hand_sizes={"p1": 3, "p2": 3, "p3": 4, "p4": 7},
            ),
        )
        res = resolve_wojek_investigator_upkeep(
            controller="p1",
            hand_sizes={"p1": 3, "p2": 2, "p3": 5, "p4": 4},
        )
        self.assertEqual(2, res["clue_count"])
        self.assertEqual((CLUE_TOKEN_SPEC, CLUE_TOKEN_SPEC), res["tokens_created"])
        self.assertEqual(64, len(sa_13_state_digest(res)))


if __name__ == "__main__":
    unittest.main()
