from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import (
    registry_without_cap,
    build_cap_entry,
    upsert_capability_entries_registry,
)
from wire_assertion_support import assert_p2_handlers_discovered
# Constants migrated from retired quorune.compiler.p2_wire_b42 handlers to p2_wire_specs/sb_2.json.
SHARED_TRAUMA_CAPABILITY = 'spell.join_forces.each_player_pay_mana_mill_total'
SHARED_TRAUMA_CAPS = ('spell.join_forces.each_player_pay_mana_mill_total', 'zone.mill.fixed')
SHIELD_BROKER_CAPABILITY = 'trigger.etb.noncommander_shield_counter_control_duration'
SHIELD_BROKER_CAPS = ('continuous.control.fixed_owner_restoration', 'continuous.control.fixed_resolution', 'counter.producer.fixed_effect', 'trigger.etb.noncommander_shield_counter_control_duration', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SILKGUARD_CAPABILITY = 'spell.counters_x.modified_auras_equipment_hexproof_eot'
SILKGUARD_CAPS = ('counter.producer.fixed_permanent_target_set_effect', 'spell.counters_x.modified_auras_equipment_hexproof_eot', 'target.protection.hexproof_permanent')
SILVERQUILL_LECTURER_CAPABILITY = 'static.spell_grant.controlled_creatures_demonstrate'
SILVERQUILL_LECTURER_CAPS = (
    'keyword.demonstrate.intrinsic', 'stack.copy.cast_event_spell', 'static.spell_grant.controlled_creatures_demonstrate',
    'trigger.effect.fixed_event', 'trigger.event.normalized_spell_cast', 'trigger.placement.apnap',
)
SLIPPERY_BOGBONDER_CAPABILITY = 'trigger.etb.hexproof_counter_move_counters_from_controlled'
SLIPPERY_BOGBONDER_CAPS = ('counter.producer.chosen_movement', 'counter.producer.fixed_effect', 'trigger.etb.hexproof_counter_move_counters_from_controlled', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SOLDIER_MILITARY_PROGRAM_CAPABILITY = 'trigger.begin_combat.modal_commander_both_soldier_token_or_buff'
SOLDIER_MILITARY_PROGRAM_CAPS = ('choice.modal.commander_cast_both', 'counter.producer.fixed_permanent_target_set_effect', 'token.creation.fixed_definition', 'trigger.begin_combat.modal_commander_both_soldier_token_or_buff', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SPECTACULAR_SHOWDOWN_CAPABILITY = 'spell.overload.double_strike_counter_then_goad_added'
SPECTACULAR_SHOWDOWN_CAPS = ('casting.alternative_cost.overload_fixed_mana', 'combat.goad.fixed_instruction', 'counter.producer.fixed_effect', 'spell.overload.double_strike_counter_then_goad_added')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b42 import (
    FAMILY_CARDS,
    SOLDIER_MODE_BUFF,
    SOLDIER_MODE_CREATE,
    CounterMove,
    apply_shield_damage_replacement,
    apply_shield_destroy_replacement,
    can_sacrifice_with_shield,
    can_use_overload,
    compute_spectacular_showdown_cost,
    evaluate_goad_attack,
    evaluate_shield_broker_control,
    grants_demonstrate,
    is_legal_shield_broker_target,
    is_modified_creature,
    resolve_demonstrate_trigger,
    resolve_shared_trauma,
    resolve_shield_broker_etb,
    resolve_silkguard,
    resolve_slippery_bogbonder_etb,
    resolve_soldier_military_program,
    resolve_spectacular_showdown,
    should_trigger_soldier_program,
)
from p2_wire_compiler_assertions import assert_wire_card_exact
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Shared Trauma",
        SHARED_TRAUMA_CAPABILITY,
        tuple(c for c in SHARED_TRAUMA_CAPS if c != SHARED_TRAUMA_CAPABILITY),
        ("traditional", "commander_duel", "commander_review"),
    ),
    (
        "Shield Broker",
        SHIELD_BROKER_CAPABILITY,
        tuple(c for c in SHIELD_BROKER_CAPS if c != SHIELD_BROKER_CAPABILITY),
        ("traditional", "commander_duel", "commander_review"),
    ),
    (
        "Silkguard",
        SILKGUARD_CAPABILITY,
        tuple(c for c in SILKGUARD_CAPS if c != SILKGUARD_CAPABILITY),
        ("traditional", "commander_duel", "commander_review"),
    ),
    (
        "Silverquill Lecturer",
        SILVERQUILL_LECTURER_CAPABILITY,
        tuple(c for c in SILVERQUILL_LECTURER_CAPS if c != SILVERQUILL_LECTURER_CAPABILITY),
        ("traditional", "commander_duel", "commander_review"),
    ),
    (
        "Slippery Bogbonder",
        SLIPPERY_BOGBONDER_CAPABILITY,
        tuple(c for c in SLIPPERY_BOGBONDER_CAPS if c != SLIPPERY_BOGBONDER_CAPABILITY),
        ("traditional", "commander_duel", "commander_review"),
    ),
    (
        "SOLDIER Military Program",
        SOLDIER_MILITARY_PROGRAM_CAPABILITY,
        tuple(c for c in SOLDIER_MILITARY_PROGRAM_CAPS if c != SOLDIER_MILITARY_PROGRAM_CAPABILITY),
        ("commander_duel", "commander_review"),
    ),
    (
        "Spectacular Showdown",
        SPECTACULAR_SHOWDOWN_CAPABILITY,
        tuple(c for c in SPECTACULAR_SHOWDOWN_CAPS if c != SPECTACULAR_SHOWDOWN_CAPABILITY),
        ("traditional", "commander_duel", "commander_review"),
    ),
)


def _registry_with_fragment_caps(*, status: str = "trusted") -> CapabilityRegistry:
    entries = [
        build_cap_entry(
            cap_id=cap_id,
            status=status,
            official_rules=['603.2', '608.2', '613.1'],
            supported_profiles=profiles,
            dependencies=deps,
            implementation_components=['quorune.compiler.p2_wire_b42', 'quorune.rules.p2_b42'],
            summary=f'Dedicated p2-b42 lowering for {card_name}.',
            inputs=['oracle text matching canonical p2-b42 clause'],
            outputs=['exact non-lowerable OracleNode gated on capability closure'],
            exclusions=['non-matching oracle text or untrusted capability'],
            positive_tests=['test_p2_wire_b42_all_cards_exact_with_caps'],
            negative_tests=['test_p2_wire_b42_fail_closed_without_caps_or_none'],
            interaction_tests=['test_p2_wire_b42_preserves_bogbonder_exact_keywords_and_marks_wired_non_lowerable'],
            multiplayer_tests=['test_p2_wire_b42_ruling_shared_trauma_and_soldier_program'],
            privacy_tests=['test_p2_wire_b42_all_cards_exact_with_caps'],
            replay_tests=['test_p2_wire_b42_all_cards_exact_with_caps'],
            dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_b42.',
            implementation_mutation_rationale='Verified by fail-closed tests without capability.',
        )
        for card_name, cap_id, deps, profiles in _WIRED_CAP_SPECS
    ]
    return upsert_capability_entries_registry(
        entries,
        registry_path=_DEFAULT_REGISTRY_PATH,
        update_fields=("status",),
        owns_document=True,
    )


class P2WireB42CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_b42_handlers_discovered(self) -> None:
        assert_p2_handlers_discovered(
            self, discover_p2_face_handlers, "p2_wire_b42", set(FAMILY_CARDS) - {"Silverquill Lecturer"}
        )
        registered = {name for handler in discover_p2_face_handlers() for name in handler.face_names}
        self.assertFalse(registered.intersection({"Silverquill Lecturer"}))

    def test_p2_wire_b42_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_b42_preserves_bogbonder_exact_keywords_and_marks_wired_non_lowerable(self) -> None:
        bog_ir = compile_oracle_card(
            self.db.lookup("Slippery Bogbonder"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(bog_ir.status, "exact")
        n_flash, n_hexproof, n_etb = bog_ir.faces[0].nodes
        self.assertEqual(n_flash.template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(n_flash.lowerable)
        self.assertEqual(n_hexproof.template_id, "printed-keyword-list-v1")
        self.assertTrue(n_hexproof.lowerable)
        self.assertEqual(n_etb.template_id, "p2-b42-slippery-bogbonder-etb-v1")
        self.assertFalse(n_etb.lowerable)
        self.assertIn(SLIPPERY_BOGBONDER_CAPABILITY, n_etb.capability_dependencies)

        for card_name, cap_id, _, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                if cap_id == SILVERQUILL_LECTURER_CAPABILITY:
                    grant, child = ir.faces[0].nodes
                    self.assertTrue(grant.exact and grant.lowerable and child.exact and child.lowerable)
                    self.assertEqual(("static_ability", "battlefield", "spell.cast.demonstrate.grant",
                                      "battlefield-demonstrate-grant-v1"),
                                     (grant.kind, grant.active_zone, grant.event, grant.template_id))
                    self.assertEqual(("granted_triggered_ability", "stack", "spell.cast",
                                      "demonstrate-intrinsic-cast-v1"),
                                     (child.kind, child.active_zone, child.event, child.template_id))
                    self.assertTrue(set(SILVERQUILL_LECTURER_CAPS).issubset(grant.capability_dependencies))
                    self.assertIn("keyword.demonstrate.intrinsic", child.capability_dependencies)
                    descriptor, = grant.handlers
                    self.assertEqual("rule.spell.demonstrate.battlefield-grant.v1", descriptor["handler_id"])
                    self.assertIs(True, descriptor["requires_complete_card_program"])
                    self.assertEqual("demonstrate", ir.faces[0].oracle_text[child.span.start:child.span.end])
                    continue
                target_node = ir.faces[0].nodes[-1]
                self.assertTrue(target_node.exact)
                self.assertFalse(target_node.lowerable)
                self.assertIn(cap_id, target_node.capability_dependencies)

    def test_p2_wire_b42_fail_closed_without_caps_or_none(self) -> None:
        reg_impl = _registry_with_fragment_caps(status="implemented")
        for card_name, cap_id, _, _ in _WIRED_CAP_SPECS:
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="without_cap"):
                reg_without = registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_without,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="implemented_status"):
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_impl,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)


class P2WireB42RulingTests(unittest.TestCase):
    def test_p2_wire_b42_ruling_shared_trauma_and_soldier_program(self) -> None:
        res = resolve_shared_trauma(
            "st-1",
            ["p1", "p2", "p3"],
            "p2",
            {"p2": 2, "p3": 1, "p1": 0},
            {"p1": ["a", "b"], "p2": ["c", "d", "e", "f"], "p3": ["g", "h", "i"]},
        )
        self.assertEqual(res["join_forces_order"], ["p2", "p3", "p1"])
        self.assertEqual(res["total_mana_paid"], 3)
        self.assertEqual(res["milled_by_seat"]["p1"], ["a", "b"])
        self.assertEqual(len(res["milled_by_seat"]["p2"]), 3)

        self.assertTrue(should_trigger_soldier_program("beginning_of_combat", "p1", "p1"))
        self.assertFalse(should_trigger_soldier_program("beginning_of_combat", "p2", "p1"))
        perms = [
            {"id": "cmd", "controller": "p1", "is_commander": True, "type_line": "Legendary Creature — Human"},
            {"id": "s1", "controller": "p1", "type_line": "Creature — Soldier"},
        ]
        sol = resolve_soldier_military_program(
            "smp-1",
            "p1",
            [SOLDIER_MODE_CREATE, SOLDIER_MODE_BUFF],
            perms,
            buff_target_ids=["s1"],
        )
        self.assertTrue(sol["controls_commander"])
        self.assertEqual(len(sol["tokens_created"]), 1)
        self.assertEqual(sol["buffed_soldier_ids"], ["s1"])

    def test_p2_wire_b42_ruling_shield_broker_and_silkguard(self) -> None:
        ok, reason = is_legal_shield_broker_target(
            {"id": "c1", "controller": "p2", "type_line": "Creature — Bear", "is_commander": True},
            "p1",
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "is_commander")
        counters, eff = resolve_shield_broker_etb(
            "sb-1",
            "p1",
            {"id": "c2", "controller": "p2", "type_line": "Creature — Bear", "counters": {"shield": 1}},
        )
        self.assertEqual(counters["shield"], 2)
        unprev = apply_shield_damage_replacement(counters, 4, unpreventable=True)
        self.assertEqual(unprev["damage_dealt"], 4)
        self.assertTrue(unprev["shield_removed"])
        self.assertEqual(unprev["counters"]["shield"], 1)
        destr = apply_shield_destroy_replacement({"shield": 1})
        self.assertFalse(destr["destroyed"])
        self.assertTrue(can_sacrifice_with_shield({"shield": 1}))
        lost = evaluate_shield_broker_control(eff, {}, target_in_combat=True, combat_damage_assigned=False)
        self.assertTrue(lost["removed_from_combat"])
        self.assertEqual(lost["current_controller"], "p2")

        self.assertFalse(
            is_modified_creature(
                {"controller": "p1", "type_line": "Creature — Elf", "attached_auras": [{"controller": "p2"}]},
                "p1",
            )
        )
        sg = resolve_silkguard(
            "sg-1",
            "p1",
            1,
            ["c1"],
            [
                {"id": "c1", "controller": "p1", "type_line": "Creature — Elf"},
                {"id": "e1", "controller": "p1", "type_line": "Artifact — Equipment"},
            ],
        )
        self.assertEqual(set(sg["hexproof_until_eot_ids"]), {"c1", "e1"})

    def test_p2_wire_b42_ruling_lecturer_bogbonder_and_showdown(self) -> None:
        self.assertTrue(grants_demonstrate({"type_line": "Creature — Bird"}, "p1", "p1"))
        dem = resolve_demonstrate_trigger(
            {"id": "sp1", "name": "Bear", "type_line": "Creature — Bear", "x_value": 2, "kicked": True},
            "p1",
            ["p1", "p2"],
            controller_copies=True,
            chosen_opponent="p2",
            opponent_copies=True,
        )
        self.assertEqual(dem["resolution_order"], ["opponent_copy", "controller_copy", "original"])
        self.assertFalse(dem["stack_bottom_to_top"][1]["is_created_token"])

        bog = resolve_slippery_bogbonder_etb(
            "sbog-1",
            "p1",
            "opp",
            [
                {"id": "opp", "controller": "p2", "type_line": "Creature — Ogre"},
                {"id": "mine", "controller": "p1", "type_line": "Creature — Elf", "counters": {"+1/+1": 2}},
            ],
            moves=[CounterMove(from_creature_id="mine", counter_type="+1/+1", count=2)],
        )
        opp_state = next(c for c in bog["creatures"] if c["id"] == "opp")
        self.assertEqual(opp_state["counters"], {"hexproof": 1, "+1/+1": 2})

        self.assertFalse(can_use_overload(without_paying_mana_cost=True))
        cost = compute_spectacular_showdown_cost(overloaded=True, cost_increases=1, cost_reductions=2)
        self.assertEqual(cost["total_cost"], "{3}{R}{R}{R}")
        self.assertEqual(cost["mana_value"], 2)
        sd = resolve_spectacular_showdown(
            "sd-1",
            "p1",
            [
                {"id": "h1", "controller": "p2", "type_line": "Creature — Angel", "keywords": ["hexproof"]},
                {"id": "p1c", "controller": "p2", "type_line": "Creature — Golem", "prevent_counters": True},
            ],
            overloaded=True,
        )
        self.assertEqual(sd["goaded_ids"], ["h1"])
        ok, reason = evaluate_goad_attack(sd["goad_directives"][0], "p1", ["p1", "p3"])
        self.assertFalse(ok)
        self.assertEqual(reason, "must_attack_other_player_if_able")
