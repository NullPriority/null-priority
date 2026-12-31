"""Compiler wiring, fail-closed gating, and rulings tests for Stage A ``sa-20``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_20 import (
    CAPABILITY_DOOMS_TIME_PLATFORM,
    CAPABILITY_DRAGON_MAN,
    CAPABILITY_ENDLESS_RANKS_OF_HYDRA,
    CAPABILITY_EXTRACT_POWER,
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
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from capability_registry_support import registry_with_fragment_caps_from_path, registry_without_caps
from session_fixture_support import all_blockers as _all_blockers, fetch_rulings
from wire_assertion_support import assert_card_exact_and_fail_closed

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_20_capabilities.json")
PROFILE = "commander_review"


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    return fetch_rulings(PINNED_DB, oracle_id)


class P2WireSa20Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = registry_with_fragment_caps_from_path(base, read_capability_registry_document(Path("quorune/rules/capability-registry.json")), FRAGMENT_PATH)

    tearDownClass = native_database_teardown(temporary_attribute=None)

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
        ir_none = assert_card_exact_and_fail_closed(
            self,
            self.db,
            rec=rec,
            cap_id=cap_id,
            deps=deps,
            expected_node_count=expected_node_count,
            kept_exact_indices=kept_exact_indices,
            wired_indices=wired_indices,
            expected_program_count=expected_program_count,
            reg_with_caps=self.reg_with_caps,
            base_registry=self.base_registry,
            compile_fn=compile_oracle_card,
            generated_programs_fn=generated_programs,
            registry_without_fn=registry_without_caps,
            all_blockers_fn=_all_blockers,
            profile=PROFILE,
        )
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
        from quorune.rules.connive_capability_shapes import COMBAT_CONNIVE_CAPABILITY
        from wire_assertion_support import assert_fail_closed_without_capability

        card = self.db.by_oracle_id("9c9cd0fd-bfe9-409c-a9a9-146f5f4a2ef4")
        ir = compile_oracle_card(card, capability_registry=self.base_registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        group, combat = ir.faces[0].nodes
        self.assertTrue(group.lowerable and combat.lowerable)
        self.assertEqual("controller-land-discard-batch-opponent-life-loss-v1", group.template_id)
        self.assertEqual("controller-combat-grant-menace-then-connive-v1", combat.template_id)
        self.assertIn(COMBAT_CONNIVE_CAPABILITY, combat.capability_dependencies)
        self.assertNotIn(COMBAT_CONNIVE_CAPABILITY, group.capability_dependencies)
        self.assertIn("life.change.effect", group.capability_dependencies)
        self.assertNotIn("life.change.effect", combat.capability_dependencies)
        self.assertNotIn("trigger.event.normalized_discard_batch", combat.capability_dependencies)
        for cap in ("trigger.event.normalized_discard_batch", COMBAT_CONNIVE_CAPABILITY):
            with self.subTest(removed=cap):
                assert_fail_closed_without_capability(
                    self, card, self.base_registry, cap, registry_without_fn=registry_without_caps,
                    all_blockers_fn=_all_blockers, compile_fn=compile_oracle_card, profile=PROFILE,
                )

    def test_p2_wire_sa_20_doctor_doom_rulings(self) -> None:
        from quorune.card_programs.validation import rulings_source_hash

        card = self.db.lookup("Doctor Doom, King of Latveria", fuzzy=False)
        self.assertEqual([], _fetch_rulings(card.oracle_id))
        programs = generated_programs(
            self.db, card, capability_registry=self.base_registry, capability_profile=PROFILE,
        )
        self.assertEqual(2, len(programs))
        self.assertEqual({"card.discarded.batch", "step.begin"}, {p.event for p in programs})
        for program in programs:
            self.assertEqual(card.oracle_id, program.oracle_id)
            self.assertEqual(rulings_source_hash(self.db, card), program.provenance["source_rulings_hash"])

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
        rec = self.db.lookup("Doom's Time Platform", fuzzy=False)
        ir = compile_oracle_card(rec, capability_registry=self.base_registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable and node.exact and node.capability_closure)
        self.assertIn(CAPABILITY_DOOMS_TIME_PLATFORM, node.capability_dependencies)
        program, = generated_programs(self.db, rec, capability_registry=self.base_registry, capability_profile=PROFILE)
        self.assertEqual(("creature.attacks", "battlefield"), (program.event, program.active_zone))
        self.assertIn("one_or_more_event_batch", program.coverage)
        self.assertEqual(2, program.effects[0]["with_time_counters"])
        from wire_assertion_support import assert_fail_closed_without_capability
        absent = assert_fail_closed_without_capability(
            self, rec, self.base_registry, CAPABILITY_DOOMS_TIME_PLATFORM,
            registry_without_fn=registry_without_caps, all_blockers_fn=_all_blockers,
            compile_fn=compile_oracle_card, profile=PROFILE,
        )
        self.assertTrue(_all_blockers(absent))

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
        record = self.db.lookup("Extract Power", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.base_registry, capability_profile=PROFILE)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertTrue(set(EXTRACT_POWER_DEPS) <= set(node.capability_dependencies))
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(("stack", "resolve", None), (node.active_zone, node.event, node.target_schema))
        self.assertEqual(({"op": "exile_each_library_top_private_free_play", "schema_version": 1,
                           "player": "$controller"},), node.effects)

        # Even the complete printed mechanic allowlist cannot supply private access
        # or authorize destination replacement without the capability registry.
        options = dict(trusted_mechanics=node.mechanics, capability_registry=None, capability_profile=PROFILE)
        denied = compile_oracle_card(record, **options)
        blocked, = denied.faces[0].nodes
        self.assertFalse(blocked.exact)
        self.assertTrue(blocked.lowerable)
        self.assertEqual(node.effects, blocked.effects)
        self.assertEqual(node.capability_dependencies, blocked.capability_dependencies)
        self.assertFalse(blocked.capability_closure)
        self.assertEqual({f"capability:{owner}" for owner in EXTRACT_POWER_DEPS}, _all_blockers(denied))
        with self.assertRaisesRegex(ValueError, "cannot be promoted to trusted generated semantics"):
            generated_programs(self.db, record, trust_level="trusted", **options)

        self._assert_card_exact_and_fail_closed(
            name="Extract Power",
            cap_id=CAPABILITY_EXTRACT_POWER,
            deps=EXTRACT_POWER_DEPS,
            expected_node_count=1,
            kept_exact_indices=(),
            wired_indices=(),
            expected_program_count=1,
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
