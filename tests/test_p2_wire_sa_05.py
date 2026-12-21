"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A sa-05."""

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
from quorune.rules.p2_sa_05 import (
    CAPABILITY_BASHIR_ATTACK_REANIMATE,
    CAPABILITY_HUGH_REPLICATE_GRANT,
    CAPABILITY_JANICE_COMMANDER_RAMP,
    CAPABILITY_JOIN_COLLECTIVE_SWEEP,
    CAPABILITY_KTINGA_FLYING_GRANT,
    CAPABILITY_PICARD_HISTORIC_DRAW,
    CAPABILITY_PICARD_SEEK_OUT_COUNTERS,
    HUGH_DEPS,
    HUGH_NAME,
    JANICE_RAND_DEPS,
    JANICE_RAND_NAME,
    JEAN_LUC_PICARD_NAME,
    JOIN_THE_COLLECTIVE_DEPS,
    JOIN_THE_COLLECTIVE_NAME,
    JULIAN_BASHIR_DEPS,
    JULIAN_BASHIR_NAME,
    KTINGA_DEPS,
    KTINGA_NAME,
    P2SA05Error,
    PICARD_HISTORIC_DEPS,
    PICARD_SEEK_OUT_DEPS,
    compute_station_charge_counters_added,
    is_historic_object,
    ktinga_is_flying_creature,
    mana_value_x_is_zero,
    plan_hugh_replicate_copies,
    resolve_janice_rand_trigger,
    resolve_join_the_collective,
    resolve_julian_bashir_attack_reanimate,
    resolve_ktinga_flying_grant,
    resolve_picard_seek_out,
    should_picard_historic_trigger,
    should_seek_out_trigger,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_05_capabilities.json")
PROFILE = "commander_review"

ORACLE_IDS = {
    HUGH_NAME: "9964f2fe-b7f4-40f5-8e71-948756d27f0a",
    JANICE_RAND_NAME: "2130193c-3518-4a7d-9cb3-ea65aec845b4",
    JEAN_LUC_PICARD_NAME: "b95a6001-2773-43c1-a5ad-a37ef7c9f054",
    JOIN_THE_COLLECTIVE_NAME: "b1a6d794-0e48-4bbe-b3a3-d9957ed1bfbf",
    JULIAN_BASHIR_NAME: "bbc8c2b4-9949-416f-a722-b1645eff64d7",
    KTINGA_NAME: "8ea8ee52-30e1-415c-af52-66b209f05f0a",
}


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c
        for c in (caps if isinstance(caps, list) else caps.values())
        if c.get("status") == "trusted"
    )
    existing_ids = (
        {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    )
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


class P2WireSA05CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = _registry_with_fragment_caps(base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_05_all_cards_exact_with_caps(self) -> None:
        expected = [
            (HUGH_NAME, 1, {0: HUGH_DEPS}, ()),
            (JANICE_RAND_NAME, 1, {0: JANICE_RAND_DEPS}, ()),
            (JEAN_LUC_PICARD_NAME, 2, {0: PICARD_HISTORIC_DEPS, 1: PICARD_SEEK_OUT_DEPS}, ()),
            (JOIN_THE_COLLECTIVE_NAME, 1, {0: JOIN_THE_COLLECTIVE_DEPS}, ()),
            (
                JULIAN_BASHIR_NAME,
                2,
                {1: JULIAN_BASHIR_DEPS},
                ((0, "fixed-counter-controller-second-draw-trigger-v1"),),
            ),
            (
                KTINGA_NAME,
                4,
                {0: KTINGA_DEPS},
                (
                    (1, "ordinary-station-activation-v1"),
                    (2, "printed-keyword-list-v1"),
                    (3, "station-symbol-scopes-v1"),
                ),
            ),
        ]
        for name, node_count, wired_map, preserved in expected:
            rec = self.db.lookup(name, fuzzy=False)
            self.assertIsNotNone(rec, name)
            ir = compile_oracle_card(
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            self.assertEqual("exact", ir.status, f"{name}: {ir.material_residuals!r}")
            self.assertEqual((), ir.material_residuals, name)
            face = ir.faces[0]
            self.assertTrue(face.exact, name)
            self.assertEqual(node_count, len(face.nodes), name)
            for idx, deps in wired_map.items():
                nd = face.nodes[idx]
                self.assertTrue(nd.exact, f"{name}[{idx}]")
                self.assertEqual(name in (JEAN_LUC_PICARD_NAME, JULIAN_BASHIR_NAME), nd.lowerable, f"{name}[{idx}]")
                if name == JEAN_LUC_PICARD_NAME:
                    deps = (
                        ("zone.draw.library_to_hand", "trigger.historic_etb_mv_ge_3.draw_card", "trigger.placement.apnap",
                         "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "state_query.permanent.receiver_union")
                        if idx == 0 else
                        ("trigger.event.normalized_public_action", "trigger.placement.apnap",
                         "trigger.seek_out.plus_one_counter_and_two_charge_counters_spacecraft", "trigger.effect.fixed_event",
                         "trigger.event.normalized_card_draw", "target.permanent.characteristic_predicate",
                         "counter.producer.fixed_effect", "counter.placement.quantity_replacement")
                    )
                if name == JULIAN_BASHIR_NAME:
                    deps = (
                        "target.card.mana_value_source_power", "target.revalidate_resolution",
                        "trigger.attack.reanimate_creature_mv_le_source_power", "trigger.effect.fixed_event",
                        "trigger.event.normalized_public_action", "trigger.placement.apnap", "zone.reanimate.fixed_target",
                    )
                self.assertEqual(tuple(sorted(deps)), nd.capability_dependencies, f"{name}[{idx}]")
                self.assertEqual(PROFILE, nd.capability_profile)
                self.assertTrue(nd.capability_closure)
            for idx, tpl in preserved:
                nd = face.nodes[idx]
                self.assertTrue(nd.exact, f"{name}[{idx}]")
                self.assertTrue(nd.lowerable, f"{name}[{idx}]")
                self.assertEqual(tpl, nd.template_id, f"{name}[{idx}]")

            programs = generated_programs(
                self.db,
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            for prog in programs:
                self.assertEqual(ORACLE_IDS[name], prog.oracle_id)
                self.assertTrue(prog.key)

        bashir_keys = {
            p.key
            for p in generated_programs(
                self.db,
                self.db.lookup(JULIAN_BASHIR_NAME, fuzzy=False),
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(f"{ORACLE_IDS[JULIAN_BASHIR_NAME]}:trigger:front:n1", bashir_keys)

        ktinga_keys = {
            p.key
            for p in generated_programs(
                self.db,
                self.db.lookup(KTINGA_NAME, fuzzy=False),
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(f"{ORACLE_IDS[KTINGA_NAME]}:ability:ab2", ktinga_keys)
        self.assertIn(f"{ORACLE_IDS[KTINGA_NAME]}:static:front:n3", ktinga_keys)
        self.assertIn(f"{ORACLE_IDS[KTINGA_NAME]}:static:front:n3:station-symbol-scope", ktinga_keys)

    def test_p2_wire_sa_05_fail_closed_without_caps_or_none(self) -> None:
        cases = [
            (HUGH_NAME, CAPABILITY_HUGH_REPLICATE_GRANT),
            (JANICE_RAND_NAME, CAPABILITY_JANICE_COMMANDER_RAMP),
            (JEAN_LUC_PICARD_NAME, CAPABILITY_PICARD_HISTORIC_DRAW),
            (JEAN_LUC_PICARD_NAME, CAPABILITY_PICARD_SEEK_OUT_COUNTERS),
            (JOIN_THE_COLLECTIVE_NAME, CAPABILITY_JOIN_COLLECTIVE_SWEEP),
            (JULIAN_BASHIR_NAME, CAPABILITY_BASHIR_ATTACK_REANIMATE),
            (KTINGA_NAME, CAPABILITY_KTINGA_FLYING_GRANT),
        ]
        for name, cap_id in cases:
            rec = self.db.lookup(name, fuzzy=False)
            stripped = _registry_without(self.base_registry, cap_id)
            ir_missing = compile_oracle_card(
                rec,
                capability_registry=stripped,
                capability_profile=PROFILE,
            )
            self.assertNotEqual("exact", ir_missing.status, f"{name} missing {cap_id}")
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_missing))

            ir_none = compile_oracle_card(
                rec,
                capability_registry=None,
                capability_profile=PROFILE,
            )
            self.assertNotEqual("exact", ir_none.status, f"{name} registry=None")
            self.assertIn(f"capability:{cap_id}", _all_blockers(ir_none))


class P2WireSA05RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_05_ruling_hugh_replicate_individual_counter(self) -> None:
        self.assertTrue(_fetch_rulings(ORACLE_IDS[HUGH_NAME]))
        plan = plan_hugh_replicate_copies(
            source_spell_ref="spell-1",
            controller="p1",
            is_artifact_spell=True,
            times_paid=2,
        )
        self.assertEqual(2, len(plan.copy_refs))
        remaining = plan.counter_individual_spell("spell-1")
        self.assertEqual(plan.copy_refs, remaining)
        non_artifact = plan_hugh_replicate_copies(
            source_spell_ref="spell-2",
            controller="p1",
            is_artifact_spell=False,
            times_paid=3,
        )
        self.assertEqual((), non_artifact.copy_refs)

    def test_p2_wire_sa_05_ruling_janice_rand_any_commander(self) -> None:
        self.assertTrue(_fetch_rulings(ORACLE_IDS[JANICE_RAND_NAME]))
        library = [
            {"ref": "c1", "type_line": "Instant"},
            {"ref": "c2", "type_line": "Creature — Bear"},
            {"ref": "l1", "type_line": "Basic Land — Forest"},
            {"ref": "c3", "type_line": "Sorcery"},
        ]
        res = resolve_janice_rand_trigger(
            commander_ref="opp-cmdr",
            is_commander=True,
            controller="p1",
            ability_controller="p1",
            library_top_to_bottom=library,
            rng_seed=7,
        )
        self.assertTrue(res.triggered)
        self.assertEqual("opp-cmdr", res.counter_target_ref)
        self.assertEqual("l1", res.land_to_battlefield_tapped)
        self.assertEqual({"c1", "c2"}, set(res.bottom_library_random_order))

    def test_p2_wire_sa_05_ruling_picard_historic_and_seek_out(self) -> None:
        self.assertEqual(3, len(_fetch_rulings(ORACLE_IDS[JEAN_LUC_PICARD_NAME])))
        self.assertTrue(is_historic_object("Legendary Artifact Creature — Borg"))
        self.assertTrue(is_historic_object("Enchantment — Saga"))
        self.assertFalse(is_historic_object("Creature — Human"))
        self.assertEqual(2, mana_value_x_is_zero("{X}{X}{U}{B}"))
        self.assertFalse(
            should_picard_historic_trigger(
                is_other_permanent=True,
                controller="p1",
                ability_controller="p1",
                type_line="Artifact — Equipment",
                mana_cost="{X}{1}{U}",
            )
        )
        self.assertTrue(
            should_picard_historic_trigger(
                is_other_permanent=True,
                controller="p1",
                ability_controller="p1",
                type_line="Legendary Artifact Creature — Borg",
                mana_cost="{1}{W}{U}",
            )
        )
        self.assertTrue(
            should_seek_out_trigger(
                draws_this_turn_by_controller=2,
                controls_source_on_second_draw=True,
                controlled_source_on_first_draw=False,
            )
        )
        res = resolve_picard_seek_out(
            draws_this_turn_by_controller=2,
            controls_source_on_second_draw=True,
            source_ref="picard",
            other_creature_target_ref="riker",
            spacecraft_target_ref="enterprise",
            spacecraft_type_line="Artifact — Spacecraft",
        )
        self.assertTrue(res.triggered)
        self.assertEqual("riker", res.plus_one_target_ref)
        self.assertEqual(2, res.charge_counters_added)
        with self.assertRaises(P2SA05Error):
            resolve_picard_seek_out(
                draws_this_turn_by_controller=2,
                controls_source_on_second_draw=True,
                source_ref="picard",
                other_creature_target_ref="picard",
            )

    def test_p2_wire_sa_05_ruling_join_the_collective_destroyed_count(self) -> None:
        self.assertEqual(2, len(_fetch_rulings(ORACLE_IDS[JOIN_THE_COLLECTIVE_NAME])))
        res = resolve_join_the_collective(
            [
                {"ref": "a1", "type_line": "Creature — Human", "zone_redirect": "exile"},
                {"ref": "a2", "type_line": "Creature — Angel", "indestructible": True},
                {"ref": "a3", "type_line": "Artifact Creature — Borg"},
                {"ref": "a4", "type_line": "Creature — Elf"},
            ]
        )
        self.assertEqual(("a1", "a3", "a4"), res.destroyed_refs)
        self.assertEqual(2, res.nonartifact_destroyed_count)
        self.assertEqual(2, len(res.tokens_created))

    def test_p2_wire_sa_05_ruling_julian_bashir_lki_and_x_cost(self) -> None:
        self.assertEqual(3, len(_fetch_rulings(ORACLE_IDS[JULIAN_BASHIR_NAME])))
        failed = resolve_julian_bashir_attack_reanimate(
            target_ref="gy-1",
            target_type_line="Creature — Dragon",
            target_mana_cost="{3}{R}",
            bashir_current_power=2,
            bashir_last_known_power=4,
        )
        self.assertFalse(failed.resolved)
        lki = resolve_julian_bashir_attack_reanimate(
            target_ref="gy-2",
            target_type_line="Creature — Hydra",
            target_mana_cost="{X}{G}{G}",
            bashir_current_power=None,
            bashir_last_known_power=2,
        )
        self.assertTrue(lki.resolved)
        self.assertTrue(lki.used_last_known_information)
        self.assertEqual(2, lki.target_mana_value)

    def test_p2_wire_sa_05_ruling_ktinga_station_and_flying_targets(self) -> None:
        self.assertEqual(13, len(_fetch_rulings(ORACLE_IDS[KTINGA_NAME])))
        self.assertEqual(0, compute_station_charge_counters_added(-3))
        self.assertEqual(5, compute_station_charge_counters_added(5))
        self.assertFalse(ktinga_is_flying_creature(3))
        self.assertTrue(ktinga_is_flying_creature(4))
        granted = resolve_ktinga_flying_grant(
            [
                {"ref": "w1", "controller": "p1", "type_line": "Creature — Klingon Officer"},
                {"ref": "w2", "controller": "p1", "type_line": "Creature — Human Warrior"},
            ],
            ability_controller="p1",
        )
        self.assertEqual(("w1", "w2"), granted)
        with self.assertRaises(P2SA05Error):
            resolve_ktinga_flying_grant(
                [{"ref": "h1", "controller": "p1", "type_line": "Creature — Human Advisor"}],
                ability_controller="p1",
            )


if __name__ == "__main__":
    unittest.main()
