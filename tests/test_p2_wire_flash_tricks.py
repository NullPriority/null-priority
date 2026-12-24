"""Compiler-wiring and Scryfall-ruling tests for ``quorune.compiler.p2_wire_flash_tricks``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_flash_tricks to p2_wire_specs/sb_3.json.
ABOLETH_SPAWN_DEPENDENCIES = ('trigger.copy.opponent_entering_creature_etb', 'trigger.effect.fixed_event', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
ABOLETH_SPAWN_NAME = 'Aboleth Spawn'
ABOLETH_SPAWN_TEMPLATE_ID = 'aboleth-spawn-copy-opponent-etb-v1'
ALMS_COLLECTOR_DEPENDENCIES = ('replacement.draw.opponent_multidraw_split',)
ALMS_COLLECTOR_NAME = 'Alms Collector'
ALMS_COLLECTOR_TEMPLATE_ID = 'alms-collector-multidraw-split-v1'
PORTAL_MAGE_NAME = 'Portal Mage'
PORTAL_MAGE_REQUIRED_DEPENDENCIES = ('combat.attack.defender', 'combat.attack.reselect_recipient', 'state_query.permanent.public_state_predicate', 'target.revalidate_resolution', 'trigger.effect.fixed_event', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
PORTAL_MAGE_TEMPLATE_ID = 'portal-mage-declare-attackers-reselect-v1'
SEHTS_TIGER_DEPENDENCIES = ('protection.player.chosen_color_until_eot', 'trigger.effect.fixed_event', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
SEHTS_TIGER_NAME = "Seht's Tiger"
SEHTS_TIGER_TEMPLATE_ID = 'sehts-tiger-protection-chosen-color-v1'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.p2_flash_tricks import (
    ABOLETH_SPAWN_CAPABILITY,
    ALMS_COLLECTOR_CAPABILITY,
    AbolethSpawnTriggerSpec,
    AlmsCollectorSource,
    DrawInstruction,
    FAMILY_CARDS,
    PORTAL_MAGE_CAPABILITY,
    SEHTS_TIGER_CAPABILITY,
    apply_alms_collector_replacement,
    build_aboleth_spawn_copy_plan,
    build_portal_mage_reselection_plan,
    expire_eot_protections,
    grant_sehts_tiger_protection,
    protection_blocks_action,
    resolve_multi_player_multidraw,
    should_trigger_aboleth_spawn,
    should_trigger_portal_mage,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_flash_tricks_capabilities.json")
PROFILE = "commander_review"


def _make_trusted_registry(tmpdir: Path) -> CapabilityRegistry:
    base = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
    by_id = {entry["id"]: entry for entry in base["capabilities"]}

    additions = [
        (ABOLETH_SPAWN_CAPABILITY, ["trigger.event.normalized_zone_change", "trigger.placement.apnap", "trigger.effect.fixed_event"]),
        (ALMS_COLLECTOR_CAPABILITY, []),
        (SEHTS_TIGER_CAPABILITY, ["trigger.event.normalized_zone_change", "trigger.placement.apnap", "trigger.effect.fixed_event"]),
    ]
    for cap_id, deps in additions:
        entry = {
            "id": cap_id,
            "version": 1,
            "status": "trusted",
            "supported_profiles": [PROFILE],
            "dependencies": deps,
            "official_rules": ["603.2"],
            "implementation_components": ["quorune.rules.p2_flash_tricks"],
            "required_evidence": ["positive", "negative", "replay"],
            "positive_tests": ["test_p2_wire_flash_tricks_all_cards_exact_with_caps"],
            "negative_tests": ["test_p2_wire_flash_tricks_fail_closed_without_cap_or_none"],
            "interaction_tests": [],
            "multiplayer_tests": [],
            "privacy_tests": [],
            "replay_tests": ["test_p2_wire_flash_tricks_generated_programs_safe"],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Test overlay registry.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Test overlay registry.",
            "applicability": {
                "summary": f"Overlay entry for {cap_id}.",
                "inputs": ["card"],
                "outputs": ["ir"],
                "exclusions": [],
            },
            "blockers": [],
        }
        if cap_id in by_id:
            by_id[cap_id] = entry
        else:
            base["capabilities"].append(entry)
            by_id[cap_id] = entry

    registry = CapabilityRegistry(base)
    default_fp = load_default_capability_registry().evidence_fingerprint
    if default_fp is not None:
        registry.mark_evidence_verified(default_fp)
    return registry


def _make_registry_without(tmpdir: Path, removed_cap: str) -> CapabilityRegistry:
    base = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
    additions = [
        (ABOLETH_SPAWN_CAPABILITY, ["trigger.event.normalized_zone_change", "trigger.placement.apnap", "trigger.effect.fixed_event"]),
        (ALMS_COLLECTOR_CAPABILITY, []),
        (SEHTS_TIGER_CAPABILITY, ["trigger.event.normalized_zone_change", "trigger.placement.apnap", "trigger.effect.fixed_event"]),
    ]
    existing = {entry["id"] for entry in base["capabilities"]}
    for cap_id, deps in additions:
        if cap_id == removed_cap:
            continue
        if cap_id not in existing:
            base["capabilities"].append(
                {
                    "id": cap_id,
                    "version": 1,
                    "status": "trusted",
                    "supported_profiles": [PROFILE],
                    "dependencies": deps,
                    "official_rules": ["603.2"],
                    "implementation_components": ["quorune.rules.p2_flash_tricks"],
                    "required_evidence": ["positive", "negative", "replay"],
                    "positive_tests": ["test_p2_wire_flash_tricks_all_cards_exact_with_caps"],
                    "negative_tests": ["test_p2_wire_flash_tricks_fail_closed_without_cap_or_none"],
                    "interaction_tests": [],
                    "multiplayer_tests": [],
                    "privacy_tests": [],
                    "replay_tests": ["test_p2_wire_flash_tricks_generated_programs_safe"],
                    "dependency_fail_closed_status": "passed",
                    "dependency_fail_closed_rationale": "Test overlay registry.",
                    "implementation_mutation_status": "killed",
                    "implementation_mutation_rationale": "Test overlay registry.",
                    "applicability": {
                        "summary": f"Overlay entry for {cap_id}.",
                        "inputs": ["card"],
                        "outputs": ["ir"],
                        "exclusions": [],
                    },
                    "blockers": [],
                }
            )
    to_remove = {removed_cap}
    queue = [removed_cap]
    while queue:
        cur = queue.pop()
        for entry in base["capabilities"]:
            entry_id = entry["id"]
            if entry_id not in to_remove and cur in entry.get("dependencies", ()):
                to_remove.add(entry_id)
                queue.append(entry_id)
    base["capabilities"] = [c for c in base["capabilities"] if c["id"] not in to_remove]
    registry = CapabilityRegistry(base)
    default_fp = load_default_capability_registry().evidence_fingerprint
    if default_fp is not None:
        registry.mark_evidence_verified(default_fp)
    return registry


class P2WireFlashTricksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._tmp_path = Path(cls._tmpdir.name)
        cls.db = CardDatabase(PINNED_DB)
        cls.reg_with_caps = _make_trusted_registry(cls._tmp_path)
        cls.default_reg = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def test_p2_wire_flash_tricks_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source == "p2_wire_flash_tricks" for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS.keys()))

    def test_p2_wire_flash_tricks_all_cards_exact_with_caps(self) -> None:
        expected = {
            ABOLETH_SPAWN_NAME: (2, ABOLETH_SPAWN_TEMPLATE_ID, ABOLETH_SPAWN_DEPENDENCIES, 3),
            ALMS_COLLECTOR_NAME: (1, ALMS_COLLECTOR_TEMPLATE_ID, ALMS_COLLECTOR_DEPENDENCIES, 2),
            PORTAL_MAGE_NAME: (1, PORTAL_MAGE_TEMPLATE_ID, PORTAL_MAGE_REQUIRED_DEPENDENCIES, 2),
            SEHTS_TIGER_NAME: (1, SEHTS_TIGER_TEMPLATE_ID, SEHTS_TIGER_DEPENDENCIES, 2),
        }
        for name, (node_idx, template_id, deps, node_count) in expected.items():
            record = self.db.lookup(name)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            self.assertEqual(ir.status, "exact", f"{name} should compile exact")
            self.assertEqual(ir.material_residuals, (), f"{name} should have no material residuals")
            face = ir.faces[0]
            self.assertTrue(face.exact)
            self.assertEqual(len(face.nodes), node_count)
            # Already-exact keyword nodes stay exact and lowerable.
            for idx in range(node_idx):
                self.assertTrue(face.nodes[idx].exact)
                self.assertTrue(face.nodes[idx].lowerable)
            wired = face.nodes[node_idx]
            self.assertTrue(wired.exact)
            self.assertFalse(wired.lowerable)
            self.assertEqual(wired.template_id, template_id)
            self.assertEqual(wired.capability_dependencies, tuple(sorted(deps)))
            self.assertEqual(wired.residual_ids, ())

    def test_p2_wire_flash_tricks_fail_closed_without_cap_or_none(self) -> None:
        checks = [
            (ABOLETH_SPAWN_NAME, ABOLETH_SPAWN_CAPABILITY),
            (ALMS_COLLECTOR_NAME, ALMS_COLLECTOR_CAPABILITY),
            (PORTAL_MAGE_NAME, PORTAL_MAGE_CAPABILITY),
            (SEHTS_TIGER_NAME, SEHTS_TIGER_CAPABILITY),
        ]
        for name, cap_id in checks:
            record = self.db.lookup(name)
            reg_without = _make_registry_without(self._tmp_path, cap_id)
            ir_missing = compile_oracle_card(
                record,
                capability_registry=reg_without,
                capability_profile=PROFILE,
            )
            self.assertNotEqual(ir_missing.status, "exact", f"{name} must fail closed without {cap_id}")
            self.assertTrue(ir_missing.material_residuals)
            ir_none = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile=PROFILE,
            )
            self.assertNotEqual(ir_none.status, "exact", f"{name} must fail closed with registry=None")
            self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_flash_tricks_generated_programs_safe(self) -> None:
        for name in FAMILY_CARDS:
            record = self.db.lookup(name)
            programs = generated_programs(
                self.db,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            self.assertIsInstance(programs, list)
            # All four cards wire their residual node with lowerable=False, so no unverified generic program is emitted.
            for prog in programs:
                self.assertEqual(prog.oracle_id, record.oracle_id)

    def test_p2_wire_flash_tricks_aboleth_spawn_rulings(self) -> None:
        # Ruling 1 & 4: only triggered abilities of the entering creature itself, not other permanents or entry replacements.
        other_perm = AbolethSpawnTriggerSpec(
            spawn_object_id="s1",
            spawn_controller="A",
            entering_creature_id="c1",
            entering_controller="B",
            ability_source_id="other_perm",
            stack_item_id="st1",
        )
        self.assertFalse(should_trigger_aboleth_spawn(other_perm))

        replacement_only = AbolethSpawnTriggerSpec(
            spawn_object_id="s1",
            spawn_controller="A",
            entering_creature_id="c1",
            entering_controller="B",
            ability_source_id="c1",
            stack_item_id="st1",
            is_entry_replacement_only=True,
        )
        self.assertFalse(should_trigger_aboleth_spawn(replacement_only))

        # Ruling 3, 5, 6: modal choices preserved, placed above original, invalid new target stays unchanged.
        spec = AbolethSpawnTriggerSpec(
            spawn_object_id="s1",
            spawn_controller="A",
            entering_creature_id="c1",
            entering_controller="B",
            ability_source_id="c1",
            stack_item_id="st1",
            modes=("mode_1", "mode_2"),
            targets=("t0", "t1"),
        )
        plan = build_aboleth_spawn_copy_plan(
            spec,
            copy_accepted=True,
            chosen_targets={0: "new_t0", 1: "illegal_t1"},
            legal_target_fn=lambda idx, target: target != "illegal_t1",
        )
        self.assertTrue(plan.triggered)
        self.assertTrue(plan.copy_created)
        self.assertEqual(plan.modes, ("mode_1", "mode_2"))
        self.assertEqual(plan.targets, ("new_t0", "t1"))
        self.assertEqual(plan.unchanged_target_indices, (1,))
        self.assertEqual(plan.stack_placement, "above_original")
        self.assertTrue(plan.resolves_before_original)

        declined = build_aboleth_spawn_copy_plan(spec, copy_accepted=False)
        self.assertTrue(declined.triggered)
        self.assertFalse(declined.copy_created)

    def test_p2_wire_flash_tricks_alms_collector_rulings(self) -> None:
        c_a = AlmsCollectorSource(object_id="ac_a", controller="A", timestamp=1)
        c_b = AlmsCollectorSource(object_id="ac_b", controller="B", timestamp=2)

        # Ruling 1: two-player mirror, each draws 2+ -> both draw 2 cards total.
        totals = resolve_multi_player_multidraw(
            [
                DrawInstruction(event_id="d1", player="A", count=2),
                DrawInstruction(event_id="d2", player="B", count=2),
            ],
            [c_a, c_b],
        )
        self.assertEqual(totals, {"A": 2, "B": 2})

        # Ruling 3: non-draw hand moves pass through untouched.
        non_draw = DrawInstruction(event_id="nd1", player="B", count=3, is_draw_instruction=False)
        res_nd = apply_alms_collector_replacement(non_draw, [c_a])
        self.assertFalse(res_nd.replaced)
        self.assertEqual(res_nd.events, (non_draw,))

        # Ruling 4: third player drawing 2+ with two opponents controlling Alms Collector must choose.
        d_c = DrawInstruction(event_id="dc1", player="C", count=3)
        res_choice = apply_alms_collector_replacement(d_c, [c_a, c_b])
        self.assertTrue(res_choice.requires_choice)
        self.assertEqual(res_choice.eligible_collector_ids, ("ac_a", "ac_b"))

        res_picked = apply_alms_collector_replacement(d_c, [c_a, c_b], chosen_collector_id="ac_b")
        self.assertTrue(res_picked.replaced)
        self.assertTrue(res_picked.applied_before_per_card_replacements)
        self.assertEqual(res_picked.applied_collector_id, "ac_b")

        # Ruling 6: once applied, same collector cannot re-apply to a doubled resulting draw.
        opp_result = res_picked.events[1]
        doubled = DrawInstruction(
            event_id="dc1_doubled",
            player=opp_result.player,
            count=2,
            is_draw_instruction=True,
            already_replaced_by=opp_result.already_replaced_by,
        )
        res_again = apply_alms_collector_replacement(doubled, [c_b])
        self.assertFalse(res_again.replaced)

    def test_p2_wire_flash_tricks_portal_mage_rulings(self) -> None:
        # Ruling 2: entering outside declare attackers does not trigger.
        self.assertFalse(should_trigger_portal_mage("combat", "declare_blockers"))
        self.assertTrue(should_trigger_portal_mage("combat", "declare_attackers"))
        off_step = build_portal_mage_reselection_plan(
            phase="main1",
            step="main",
            attacker_id="atk1",
            attacker_controller="B",
            current_recipient="A",
            candidate_recipient="C",
        )
        self.assertFalse(off_step.triggered)

        # Rulings 3, 4, 5: ignores reqs/restrictions/costs, no attack triggers, still considered attacked original.
        plan = build_portal_mage_reselection_plan(
            phase="combat",
            step="declare attackers",
            attacker_id="atk1",
            attacker_controller="B",
            current_recipient="A",
            candidate_recipient="C",
            attacker_controller_permanents=("pw_b",),
        )
        self.assertTrue(plan.triggered)
        self.assertTrue(plan.reselected)
        self.assertEqual(plan.new_recipient, "C")
        self.assertTrue(plan.ignores_attack_requirements)
        self.assertTrue(plan.ignores_attack_restrictions)
        self.assertTrue(plan.ignores_attack_costs)
        self.assertFalse(plan.triggers_attack_abilities)
        self.assertTrue(plan.still_considered_attacked_original)

        with self.assertRaises(ValueError):
            build_portal_mage_reselection_plan(
                phase="combat",
                step="declare_attackers",
                attacker_id="atk1",
                attacker_controller="B",
                current_recipient="A",
                candidate_recipient="pw_b",
                attacker_controller_permanents=("pw_b",),
            )

    def test_p2_wire_flash_tricks_sehts_tiger_protection(self) -> None:
        grant = grant_sehts_tiger_protection("A", "red", source_object_id="tiger1", turn_number=4)
        self.assertEqual(grant.color, "R")
        self.assertTrue(
            protection_blocks_action(grant, action_kind="damage", source_colors=("R",), current_turn=4)
        )
        self.assertTrue(
            protection_blocks_action(grant, action_kind="target", source_colors=("R", "G"), current_turn=4)
        )
        self.assertFalse(
            protection_blocks_action(grant, action_kind="damage", source_colors=("U",), current_turn=4)
        )
        self.assertFalse(
            protection_blocks_action(grant, action_kind="damage", source_colors=("R",), current_turn=5)
        )
        self.assertEqual(expire_eot_protections((grant,), ending_turn=4), ())


if __name__ == "__main__":
    unittest.main()
