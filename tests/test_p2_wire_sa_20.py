"""Compiler wiring, fail-closed gating, and rulings tests for Stage A ``sa-20``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_20 import (
    CAPABILITY_DOCTOR_DOOM,
    CAPABILITY_DOOMS_TIME_PLATFORM,
    CAPABILITY_DRAGON_MAN,
    CAPABILITY_ENDLESS_RANKS_OF_HYDRA,
    CAPABILITY_EXTRACT_POWER,
    DOCTOR_DOOM_DEPS,
    DOOMS_TIME_PLATFORM_DEPS,
    DRAGON_MAN_DEPS,
    ENDLESS_RANKS_OF_HYDRA_DEPS,
    EXTRACT_POWER_DEPS,
    can_play_extract_power_exiled,
    compute_dragon_man_power,
    dragon_man_stats_in_zone,
    extract_power_public_view,
    is_doctor_doom_land_discard_trigger,
    resolve_doctor_doom_begin_combat_trigger,
    resolve_doctor_doom_discard_trigger,
    resolve_dooms_time_platform_attack_trigger,
    resolve_endless_ranks_of_hydra_graveyard_trigger,
    resolve_endless_ranks_of_hydra_spell,
    resolve_extract_power_spell,
    validate_dooms_time_platform_target,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_20_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values())
        if c.get("status") == "trusted"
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
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for residual in ir.material_residuals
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


class P2WireSa20Tests(unittest.TestCase):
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
        self.assertIn(f"capability:{cap_id}", _all_blockers(ir_none))

    def test_p2_wire_sa_20_dora_milaje_elite_untouched_exact(self) -> None:
        rec = self.db.lookup("Dora Milaje Elite", fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(3, len(ir.faces[0].nodes))
        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual(3, len(programs))

    def test_p2_wire_sa_20_doctor_doom_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Doctor Doom, King of Latveria",
            cap_id=CAPABILITY_DOCTOR_DOOM,
            deps=DOCTOR_DOOM_DEPS,
            expected_node_count=2,
            kept_exact_indices=(),
            wired_indices=(0, 1),
            expected_program_count=0,
        )

    def test_p2_wire_sa_20_doctor_doom_rulings(self) -> None:
        rec = self.db.lookup("Doctor Doom, King of Latveria", fuzzy=False)
        self.assertEqual([], _fetch_rulings(rec.oracle_id))
        # One or more land cards triggers once per discard event.
        self.assertFalse(is_doctor_doom_land_discard_trigger([{"type_line": "Instant"}]))
        self.assertTrue(
            is_doctor_doom_land_discard_trigger(
                [{"type_line": "Land"}, {"type_line": "Basic Land — Swamp"}]
            )
        )
        self.assertEqual(
            {},
            resolve_doctor_doom_discard_trigger(["p2", "p3"], [{"type_line": "Creature"}]),
        )
        self.assertEqual(
            {"p2": 2, "p3": 2},
            resolve_doctor_doom_discard_trigger(
                ["p2", "p3"],
                [{"type_line": "Land"}, {"type_line": "Land"}],
            ),
        )
        res_nonland = resolve_doctor_doom_begin_combat_trigger(
            target_type_line="Creature — Human Villain",
            target_controller="p1",
            controller="p1",
            discarded_card_type_line="Sorcery",
        )
        self.assertEqual("menace", res_nonland["granted_keyword"])
        self.assertEqual(1, res_nonland["plus_one_counters_added"])
        res_land = resolve_doctor_doom_begin_combat_trigger(
            target_type_line="Creature — Villain",
            target_controller="p1",
            controller="p1",
            discarded_card_type_line="Basic Land — Mountain",
        )
        self.assertEqual(0, res_land["plus_one_counters_added"])
        with self.assertRaises(ValueError):
            resolve_doctor_doom_begin_combat_trigger(
                target_type_line="Creature — Human Warrior",
                target_controller="p1",
                controller="p1",
                discarded_card_type_line="Sorcery",
            )
        with self.assertRaises(ValueError):
            resolve_doctor_doom_begin_combat_trigger(
                target_type_line="Creature — Villain",
                target_controller="p2",
                controller="p1",
                discarded_card_type_line="Sorcery",
            )

    def test_p2_wire_sa_20_dooms_time_platform_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Doom's Time Platform",
            cap_id=CAPABILITY_DOOMS_TIME_PLATFORM,
            deps=DOOMS_TIME_PLATFORM_DEPS,
            expected_node_count=1,
            kept_exact_indices=(),
            wired_indices=(0,),
            expected_program_count=0,
        )

    def test_p2_wire_sa_20_dooms_time_platform_rulings(self) -> None:
        rec = self.db.lookup("Doom's Time Platform", fuzzy=False)
        self.assertEqual([], _fetch_rulings(rec.oracle_id))
        self.assertFalse(
            validate_dooms_time_platform_target(
                zone="graveyard", owner="p1", controller="p1", type_line="Artifact Land"
            )
        )
        self.assertFalse(
            validate_dooms_time_platform_target(
                zone="graveyard", owner="p2", controller="p1", type_line="Sorcery"
            )
        )
        res = resolve_dooms_time_platform_attack_trigger(
            card_id="c1",
            zone="graveyard",
            owner="p1",
            controller="p1",
            type_line="Sorcery",
            already_has_suspend=False,
        )
        self.assertEqual("exile", res["new_zone"])
        self.assertEqual(2, res["time_counters"])
        self.assertTrue(res["has_suspend"])
        self.assertTrue(res["granted_suspend"])
        res_dup = resolve_dooms_time_platform_attack_trigger(
            card_id="c2",
            zone="graveyard",
            owner="p1",
            controller="p1",
            type_line="Creature — Wizard",
            already_has_suspend=True,
        )
        self.assertTrue(res_dup["has_suspend"])
        self.assertFalse(res_dup["granted_suspend"])
        with self.assertRaises(ValueError):
            resolve_dooms_time_platform_attack_trigger(
                card_id="c3",
                zone="graveyard",
                owner="p1",
                controller="p1",
                type_line="Land",
                already_has_suspend=False,
            )

    def test_p2_wire_sa_20_dragon_man_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Dragon Man, Reformed Robot",
            cap_id=CAPABILITY_DRAGON_MAN,
            deps=DRAGON_MAN_DEPS,
            expected_node_count=3,
            kept_exact_indices=(
                (0, "printed-keyword-list-v1"),
                (2, "self-graveyard-fixed-discard-v1"),
            ),
            wired_indices=(1,),
            expected_program_count=2,
        )

    def test_p2_wire_sa_20_dragon_man_rulings(self) -> None:
        rec = self.db.lookup("Dragon Man, Reformed Robot", fuzzy=False)
        self.assertEqual([], _fetch_rulings(rec.oracle_id))
        self.assertEqual(
            0,
            compute_dragon_man_power(
                noncreature_permanent_mvs=(),
                noncreature_graveyard_mvs=(),
            ),
        )
        self.assertEqual(
            7,
            compute_dragon_man_power(
                noncreature_permanent_mvs=(0, 3, 4),
                noncreature_graveyard_mvs=(2, 7, 5),
            ),
        )
        self.assertEqual(
            (6, 5),
            dragon_man_stats_in_zone(
                noncreature_permanent_mvs=(6,),
                noncreature_graveyard_mvs=(1, 2),
            ),
        )
        with self.assertRaises(ValueError):
            compute_dragon_man_power(
                noncreature_permanent_mvs=(-1,),
                noncreature_graveyard_mvs=(),
            )

    def test_p2_wire_sa_20_endless_ranks_of_hydra_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Endless Ranks of HYDRA",
            cap_id=CAPABILITY_ENDLESS_RANKS_OF_HYDRA,
            deps=ENDLESS_RANKS_OF_HYDRA_DEPS,
            expected_node_count=2,
            kept_exact_indices=(),
            wired_indices=(0, 1),
            expected_program_count=0,
        )

    def test_p2_wire_sa_20_endless_ranks_of_hydra_rulings(self) -> None:
        rec = self.db.lookup("Endless Ranks of HYDRA", fuzzy=False)
        self.assertEqual([], _fetch_rulings(rec.oracle_id))
        tokens = resolve_endless_ranks_of_hydra_spell(3)
        self.assertEqual(3, len(tokens))
        for tok in tokens:
            self.assertEqual(2, tok["power"])
            self.assertEqual(1, tok["toughness"])
            self.assertEqual(("B",), tok["colors"])
            self.assertEqual(("Villain",), tok["subtypes"])
            self.assertEqual(("menace",), tok["keywords"])
        self.assertEqual((), resolve_endless_ranks_of_hydra_spell(0))
        with self.assertRaises(ValueError):
            resolve_endless_ranks_of_hydra_spell(-1)
        self.assertFalse(
            resolve_endless_ranks_of_hydra_graveyard_trigger(
                card_zone="hand",
                event_is_own_commander_enter_or_attack=True,
                pays_cost=True,
            )["triggered"]
        )
        declined = resolve_endless_ranks_of_hydra_graveyard_trigger(
            card_zone="graveyard",
            event_is_own_commander_enter_or_attack=True,
            pays_cost=False,
        )
        self.assertTrue(declined["triggered"])
        self.assertFalse(declined["returned"])
        self.assertEqual("graveyard", declined["new_zone"])
        accepted = resolve_endless_ranks_of_hydra_graveyard_trigger(
            card_zone="graveyard",
            event_is_own_commander_enter_or_attack=True,
            pays_cost=True,
        )
        self.assertTrue(accepted["triggered"])
        self.assertTrue(accepted["returned"])
        self.assertEqual("{1}{B}", accepted["cost_paid"])
        self.assertEqual("hand", accepted["new_zone"])

    def test_p2_wire_sa_20_extract_power_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Extract Power",
            cap_id=CAPABILITY_EXTRACT_POWER,
            deps=EXTRACT_POWER_DEPS,
            expected_node_count=1,
            kept_exact_indices=(),
            wired_indices=(0,),
            expected_program_count=0,
        )

    def test_p2_wire_sa_20_extract_power_rulings(self) -> None:
        rec = self.db.lookup("Extract Power", fuzzy=False)
        self.assertEqual([], _fetch_rulings(rec.oracle_id))
        entries = resolve_extract_power_spell(
            {"p1": "c_p1", "p2": None, "p3": "c_p3"},
            caster="p1",
        )
        self.assertEqual(2, len(entries))
        self.assertTrue(can_play_extract_power_exiled(entries[0], player="p1", zone="exile"))
        self.assertFalse(can_play_extract_power_exiled(entries[0], player="p3", zone="exile"))
        self.assertFalse(can_play_extract_power_exiled(entries[0], player="p1", zone="graveyard"))
        caster_view = extract_power_public_view(entries, viewer="p1")
        self.assertEqual(["c_p1", "c_p3"], [e["card_id"] for e in caster_view])
        opp_view = extract_power_public_view(entries, viewer="p3")
        self.assertEqual([None, None], [e["card_id"] for e in opp_view])
        self.assertTrue(all(e["face_down"] for e in opp_view))
