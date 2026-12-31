from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.change_impact import (
    _symbols_for_ranges,
    changed_python_symbols,
    classify_changes,
    load_impact_policy,
)


class ChangeImpactTests(unittest.TestCase):
    def test_cast_payment_previews_select_projection_and_replay_contracts(self):
        expected = {"test_casting_payment_keywords", "test_any_number_phase_out", "test_convoke_cast_triggers"}
        for path in ("quorune/cast_payment_projection.py", "quorune/target_cardinality.py"):
            with self.subTest(path=path):
                self.assertLessEqual(expected, set(classify_changes([path]).test_modules))

    def test_room_admission_sources_select_upload_and_reuse_contracts(self):
        for path in ("server/room_admission.py", "server/room_deck_routes.py", "server/room_rules.py"):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertLessEqual({"test_room_admission", "test_server_room_rules_reuse"}, set(plan.test_modules))
                self.assertTrue(plan.browser_full)

    def test_strategist_sources_select_the_frozen_reference(self):
        from scripts.local_ai_gauntlet import STRATEGIST_SOURCES

        for path in ("scripts/local_ai_gauntlet.py", *STRATEGIST_SOURCES):
            with self.subTest(path=path):
                self.assertIn("test_local_ai_gauntlet", classify_changes([path]).test_modules)

    def test_persistent_alternative_sources_select_reader_discovery(self):
        from scripts.ui_persistent_discovery import ALTERNATES

        sources = {path for _, path, _, _ in ALTERNATES.values()}
        for path in ("scripts/ui_persistent_discovery.py", *sorted(sources)):
            with self.subTest(path=path):
                self.assertIn("test_ui_persistent_discovery", classify_changes([path]).test_modules)

    def test_promoted_declaration_and_land_animation_consumers(self):
        cases = {
            "quorune/compiler/public_state_queries.py": "test_b4_w1_cards",
            "quorune/declaration_restrictions.py": "test_b4_w1_cards",
            "quorune/compiler/static_land_animation.py": "test_fixed_basic_type_setting",
        }
        for path, module in cases.items():
            with self.subTest(path=path):
                self.assertIn(module, classify_changes([path]).test_modules)

    def test_shared_promotion_and_amount_owners_select_their_existing_retention_witnesses(self):
        cases = {
            'quorune/compiler/program_generation.py': {'test_support_integration_retention', 'test_qualified_quantity_retention', 'test_batch_admission_retention'},
            'quorune/compiler/nonleaf_effect_closure.py': {'test_qualified_quantity_retention', 'test_batch_admission_retention'},
            'quorune/rules/effect_node_capabilities.py': {'test_qualified_quantity_retention', 'test_batch_admission_retention'},
            'quorune/compiler/declared_effect_amounts.py': {'test_qualified_quantity_retention'},
        }
        for path, expected in cases.items():
            with self.subTest(owner=path):
                self.assertLessEqual(expected, set(classify_changes([path]).test_modules))

    def test_shared_execution_owners_add_retained_native_routes(self):
        expected = {
            "quorune/rules/activation/proposal.py": {"test_decision_opportunities", "test_library_search_rules"},
            "quorune/continuous_effects.py": {"test_rules_primitives"},
            "quorune/compiler/kicked_artifact_entry.py": {"test_kicked_entry_triggers", "test_entry_x_graveyard_targets"},
            "quorune/rules/kicked_artifact_entry.py": {"test_kicked_entry_triggers", "test_fixed_attachment_actions"},
            "quorune/rules/casting/costs.py": {"test_fixed_cleave", "test_fixed_entwine", "test_fixed_overload"},
        }
        for owner, required in expected.items():
            with self.subTest(owner=owner):
                impact = classify_changes([owner])
                self.assertEqual("ordinary_source", impact.risk_class)
                self.assertLessEqual(required, set(impact.test_modules))

    def test_manifest_zone_sources_select_current_zone_contracts(self):
        expected = {
            "test_entry_designations",
            "test_single_object_zone_transition",
            "test_zone_general_rules",
            "test_zone_transition_owner",
            "test_manifest",
            "test_morph_rules",
        }
        for owner in (
            "quorune/zone_transitions.py",
            "quorune/zone_transition_model.py",
            "quorune/zone_object_state.py",
            "quorune/semantic_runtime/zone_move_intent.py",
            "quorune/rules/morph_actions.py",
        ):
            with self.subTest(owner=owner):
                self.assertLessEqual(expected, set(classify_changes([owner]).test_modules))

    def test_batched_composition_sources_select_existing_integration_boundaries(self):
        cases = {
            'quorune/compiler/live_battlefield_quantities.py': {
                'test_declared_effect_amounts', 'test_public_query_effect_amounts',
                'test_query_scaled_counters', 'test_variable_library_counts'},
            'quorune/compiler/shared_characteristic_queries.py': {
                'test_declared_effect_amounts', 'test_query_scaled_counters', 'test_variable_library_counts'},
            'quorune/compiler/role_token_nodes.py': {
                'test_fixed_token_creation_effects', 'test_fixed_token_production'},
            'quorune/compiler/multisentence_effect_components.py': {'test_fixed_impulse_access'},
            'quorune/compiler/fixed_public_event_trigger_bindings.py': {'test_qualified_zone_event_queries'},
            'quorune/rules/morph_actions.py': {'test_split_second_rules', 'test_fixed_counter_player_cast_triggers'},
        }
        for path, consumers in cases.items():
            with self.subTest(path=path):
                self.assertLessEqual(consumers, set(classify_changes([path]).test_modules))

    def test_component_source_validation_selects_its_trust_consumers(self):
        for owner in ("quorune/rules/component_resolution.py", "quorune/rules/evidence.py"):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_rule_capabilities",
                        "test_capability_evidence",
                        "test_card_program_trust",
                        "test_game_record_v3",
                    },
                    set(plan.test_modules),
                )
                self.assertLessEqual(
                    {"capability-evidence", "card-unlock-frontier", "reusable-pieces"},
                    set(plan.checks),
                )
                self.assertIn("generated-finalization", plan.checks)

    def test_prospective_token_entry_selects_snapshot_and_counter_consumers(self):
        expected = {
            "test_bloodthirst_rules",
            "test_copied_self_entry_counters",
            "test_damage_result_events",
            "test_fixed_keyword_entry_counters",
            "test_history_entry_characteristics",
            "test_intrinsic_entry_counters",
            "test_riot_rules",
            "test_state_based_actions",
            "test_sunburst_rules",
            "test_unleash_rules",
        }
        for owner in (
            "quorune/semantic_runtime/zone_replacements.py",
            "quorune/token_creation.py",
        ):
            with self.subTest(owner=owner):
                self.assertLessEqual(
                    expected, set(classify_changes([owner]).test_modules)
                )

    def test_optional_payment_cardinality_selects_client_and_owner_contracts(self):
        expected={'test_choice_forms','test_fixed_optional_mana_payment_triggers','test_semantic_choice_model'}
        for owner in ('quorune/semantic_choices/model.py','quorune/semantic_choices/fixed_effect_payment.py','quorune/choice_forms.py','web/src/choices.ts'):
            with self.subTest(owner=owner):
                plan=classify_changes([owner])
                self.assertLessEqual(expected,set(plan.test_modules))
                self.assertTrue(plan.browser_full)

    def test_payment_composition_selects_optional_wrapper_consumers(self):
        for owner in ('quorune/compiler/fixed_effect_payment_templates.py', 'quorune/fixed_effect_payment.py', 'quorune/semantic_choices/fixed_effect_payment.py'):
            with self.subTest(owner=owner):
                self.assertIn('test_fixed_optional_effect_choices',classify_changes([owner]).test_modules)

    def test_fixed_modifier_schema_selects_all_current_descriptor_consumers(self):
        expected = {'test_card_program_trust', 'test_fixed_casting_surface', 'test_fixed_spell_cost_reductions'}
        for owner in ('quorune/cast_cost_modifiers.py', 'quorune/compiler/cast_cost_modifier_templates.py', 'quorune/compiler/public_cast_cost_modifiers.py', 'quorune/semantic_runtime/cast_costs.py'):
            with self.subTest(owner=owner):
                self.assertLessEqual(expected, set(classify_changes([owner]).test_modules))

    def test_rules_compiler_change_selects_compiler_and_evidence(self):
        plan = classify_changes(
            ["quorune/compiler/prevention_templates.py"]
        )
        self.assertIn("compiler-cardprogram", plan.test_suites)
        self.assertIn("capability-evidence", plan.checks)
        self.assertIn("card-unlock-frontier", plan.checks)
        self.assertIn("reusable-pieces", plan.checks)
        self.assertFalse(plan.browser_full)
        self.assertIn("generated-finalization", plan.checks)

    def test_policy_is_versioned_and_fingerprinted(self):
        policy, fingerprint = load_impact_policy()
        self.assertEqual(6, policy["schema_version"])
        self.assertIn("generated-finalization", policy["default_checks"])
        self.assertEqual(64, len(fingerprint))

    def test_compiler_promotion_owners_select_neighboring_expectations(self):
        cases = {
            "quorune/compiler/continuous_templates.py": {
                "test_fixed_query_keyword_grants",
                "test_typed_dynamic_characteristics",
            },
            "quorune/compiler/activated_costs.py": {
                "test_activated_draw_abilities",
                "test_capability_implementation_mutations",
                "test_fixed_counter_placement_effects",
                "test_fixed_nonrepeating_modal_programs",
                "test_fixed_target_effect_sequences",
                "test_high_risk_interaction_assurance",
            },
            "quorune/compiler/activated_zone_change_costs.py": {
                "test_activated_draw_abilities",
                "test_capability_implementation_mutations",
                "test_fixed_counter_placement_effects",
                "test_fixed_nonrepeating_modal_programs",
                "test_fixed_target_effect_sequences",
                "test_high_risk_interaction_assurance",
            },
            "quorune/compiler/saga_chapter_nodes.py": {
                "test_card_program_trust",
                "test_rules_scheduler",
                "test_saga_counter_progression",
            },
            "quorune/self_cast_reductions.py": {
                "test_card_program_trust",
                "test_fixed_spell_cost_reductions",
                "test_rules_scheduler",
            },
            "quorune/compiler/prevention_templates.py": {
                "test_fixed_token_creation_effects",
                "test_high_risk_interaction_assurance",
            },
        }
        for owner, expected in cases.items():
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(expected, set(plan.test_modules))
                self.assertTrue(
                    any(
                        rule.startswith("compiler-")
                        and rule.endswith("-expectations")
                        for rule in plan.matched_rule_ids
                    )
                )

    def test_spell_cast_characteristic_contract_selects_both_owner_modules(self):
        for owner in (
            "quorune/compiler/fixed_counter_trigger_nodes.py",
            "quorune/compiler/spell_cast_predicates.py",
            "quorune/rules/casting/commit.py",
            "quorune/rules/spell_cast_events.py",
            "quorune/trigger_discovery.py",
            "tests/fixtures/fixed-typed-event-trigger-cards.json",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_fixed_counter_event_triggers",
                        "test_prowess_rules",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "spell-cast-characteristic-trigger-contract",
                    plan.matched_rule_ids,
                )

    def test_stack_resolution_selects_fixed_zone_cast_lifecycle_contract(self):
        plan = classify_changes(["quorune/stack_resolution.py"])

        self.assertIn(
            "test_fixed_zone_cast_lifecycles",
            plan.test_modules,
        )
        self.assertIn(
            "fixed-zone-cast-lifecycle-contract",
            plan.matched_rule_ids,
        )

    def test_public_alternative_cost_owners_select_payment_and_history_contracts(self):
        for owner in (
            "quorune/compiler/fixed_public_alternative_costs.py",
            "quorune/public_alternative_costs.py",
            "quorune/life_state.py",
            "quorune/damage.py",
            "quorune/damage_turn_history.py",
            "quorune/rules/casting/alternative_costs.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertIn(
                    "fixed-public-alternative-cost-contract",
                    plan.matched_rule_ids,
                )
                self.assertLessEqual(
                    {
                        "test_fixed_public_alternative_costs",
                        "test_fixed_zone_change_additional_costs",
                        "test_life_state",
                        "test_turn_history_rules",
                    },
                    set(plan.test_modules),
                )

    def test_trigger_discovery_selects_attached_granted_trigger_consumers(self):
        plan = classify_changes(["quorune/trigger_discovery.py"])

        self.assertLessEqual(
            {
                "test_attached_static_characteristics",
                "test_fixed_attachment_actions",
                "test_fixed_query_quoted_ability_grants",
                "test_typed_ability_fragments",
            },
            set(plan.test_modules),
        )
        self.assertIn("typed-quoted-ability-grant-contract", plan.matched_rule_ids)

    def test_fixed_target_set_sources_select_owner_and_interaction_evidence(self):
        for owner in (
            "quorune/compiler/fixed_homogeneous_target_sets.py",
            "quorune/rules/fixed_homogeneous_target_set_capability_shapes.py",
            "quorune/selection/targeting.py",
            "quorune/semantic_runtime/fixed_target_set_handlers.py",
            "quorune/targets.py",
            "tests/fixtures/fixed-homogeneous-target-set-cards.json",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_fixed_homogeneous_target_sets",
                        "test_semantic_handlers",
                        "test_targeting_v070",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "fixed-homogeneous-target-set-contract",
                    plan.matched_rule_ids,
                )

    def test_effect_operation_sources_select_semantic_registry(self):
        for owner in (
            "quorune/effect_contracts.py",
            "quorune/effect_runtime/damage_life_and_turns.py",
            "quorune/semantics.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertIn("test_semantic_handlers", plan.test_modules)
                self.assertIn(
                    "semantic-effect-operation-registry-contract",
                    plan.matched_rule_ids,
                )

    def test_fixed_characteristic_sources_select_shared_layer_owners(self):
        for owner in (
            "quorune/compiler/continuous_templates.py",
            "quorune/continuous_effects.py",
            "quorune/effect_runtime/zones_and_attachments.py",
            "quorune/keyword_abilities.py",
            "quorune/rules/fixed_resolution_characteristic_shapes.py",
            "quorune/semantic_runtime/continuous_components.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_continuous_effect_duration",
                        "test_fixed_query_keyword_grants",
                        "test_rules_scheduler",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "fixed-resolution-characteristic-effect-contract",
                    plan.matched_rule_ids,
                )

    def test_effective_keyword_owner_selects_all_host_contracts(self):
        plan = classify_changes(["quorune/keyword_abilities.py"])

        self.assertLessEqual(
            {"test_aerial_blocking", "test_haste_rules"},
            set(plan.test_modules),
        )
        self.assertIn(
            "effective-keyword-host-contract",
            plan.matched_rule_ids,
        )

    def test_public_query_amount_owner_selects_effect_and_interaction_contracts(self):
        for owner in (
            "quorune/compiler/effect_template_composition.py",
            "quorune/compiler/public_query_effect_amounts.py",
            "quorune/query_effect_amount_model.py",
            "quorune/semantic_runtime/query_effect_amounts.py",
            "quorune/semantic_runtime/values.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_damage_prevention_shields",
                        "test_fixed_counter_event_triggers",
                        "test_fixed_damage_effect_clauses",
                        "test_fixed_player_life_effects",
                        "test_fixed_token_creation_effects",
                        "test_public_query_effect_amounts",
                        "test_token_creation_replacements",
                        "test_typed_query_self_characteristics",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "public-query-effect-amount-contract",
                    plan.matched_rule_ids,
                )

    def test_public_activation_condition_owner_selects_legality_contract(self):
        for owner in (
            "quorune/activation_condition_model.py",
            "quorune/rules/activation/conditions.py",
            "tests/test_public_activation_conditions.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_activation_conditions",
                        "test_casting_activation_proposal_equivalence",
                        "test_fixed_counter_placement_effects",
                        "test_public_activation_conditions",
                        "test_typed_activated_ability_catalog",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "public-activation-condition-contract",
                    plan.matched_rule_ids,
                )

    def test_public_activation_promotion_selects_entry_condition_consumer(self):
        historical_change = (
            "quorune/compiler/activated_costs.py",
            "quorune/compiler/activated_mana_nodes.py",
            "quorune/compiler/target_effect_corpus_assurance.py",
            "quorune/activation_condition_model.py",
            "quorune/rules/activation/conditions.py",
        )

        plan = classify_changes(historical_change)

        self.assertIn("test_fixed_entry_conditions", plan.test_modules)
        self.assertIn(
            "public-activation-condition-contract",
            plan.matched_rule_ids,
        )

    def test_complex_activation_mana_owner_selects_payment_contract(self):
        for owner in (
            "quorune/activation_mana_cost.py",
            "quorune/mana_provenance.py",
            "quorune/compiler/activation_mana_costs.py",
            "tests/fixtures/complex-activation-mana-cards.json",
            "tests/test_complex_activation_mana_costs.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertLessEqual(
                    {
                        "test_complex_activation_mana_costs",
                        "test_fixed_token_production",
                        "test_mana_abilities",
                        "test_typed_activated_ability_catalog",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "complex-activation-mana-cost-contract",
                    plan.matched_rule_ids,
                )

    def test_match_readiness_sources_select_the_bounded_reference(self):
        for owner in (
            "examples/mishra-eminent-one.txt",
            "quorune/card_programs/trust.py",
            "quorune/effect_runtime/state_and_permissions.py",
            "quorune/semantic_choices/payments.py",
            "quorune/turn_step_owner.py",
            "web/tests/four-player.spec.ts",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertIn(
                    "test_commander_match_readiness",
                    plan.test_modules,
                )
                self.assertIn(
                    "commander-match-readiness-reference",
                    plan.matched_rule_ids,
                )

    def test_continuous_runtime_changes_select_performance_contract(self):
        for owner in (
            "quorune/card_programs/runtime.py",
            "quorune/continuous_effects.py",
            "scripts/benchmark_continuous_effects.py",
        ):
            with self.subTest(owner=owner):
                plan = classify_changes([owner])
                self.assertIn(
                    "continuous-effect-performance",
                    plan.checks,
                )
                self.assertIn(
                    "test_continuous_effect_performance",
                    plan.test_modules,
                )
                self.assertIn(
                    "continuous-effect-performance-contract",
                    plan.matched_rule_ids,
                )

    def test_changed_test_module_is_run_exactly(self):
        plan = classify_changes(["tests/test_life_change.py"])
        self.assertEqual(("test_life_change",), plan.test_modules)
        self.assertEqual("ordinary_source", plan.risk_class)

    def test_deleted_test_and_unknown_path_force_high_risk(self):
        deleted = classify_changes(
            ["tests/test_life_change.py"],
            removed_paths=["tests/test_life_change.py"],
        )
        unknown = classify_changes(["unowned/new-surface.txt"])
        self.assertEqual("high_risk_source", deleted.risk_class)
        self.assertEqual("high_risk_source", unknown.risk_class)
        self.assertIn("removed:tests/test_life_change.py", deleted.risk_reasons)
        self.assertIn("unclassified:unowned/new-surface.txt", unknown.risk_reasons)

    def test_governance_and_merge_authority_risk_classes_are_explicit(self):
        docs = classify_changes(["docs/development/ci-pipeline.md"])
        planner = classify_changes(["scripts/ci_plan.py"])
        package = classify_changes(["pyproject.toml"])
        recovery = classify_changes(
            ["quorune/compiler/prevention_templates.py"],
            labels=("main-red-recovery",),
        )
        self.assertEqual("governance_only", docs.risk_class)
        self.assertEqual("high_risk_source", planner.risk_class)
        self.assertEqual("high_risk_source", package.risk_class)
        self.assertTrue(package.package_full)
        self.assertEqual("ordinary_source", recovery.risk_class)
        self.assertNotIn("label:main-red-recovery", recovery.risk_reasons)

    def test_browser_protocol_change_requests_full_browser_gate(self):
        plan = classify_changes(["web/src/protocol.ts"])
        self.assertTrue(plan.browser_full)
        self.assertIn("browser-build", plan.checks)
        self.assertIn("server-replay-privacy", plan.test_suites)

    def test_internal_action_and_choice_modules_do_not_force_browser(self):
        for path in (
            "quorune/rules/action_proposals.py",
            "quorune/semantic_choices/optional_draw.py",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertFalse(plan.browser_full)

    def test_rules_paths_select_only_their_focused_browser_journey(self):
        cases = {
            "quorune/fixed_mana_abilities.py": ("mana-action",),
            "quorune/declaration_restrictions.py": ("combat",),
            "quorune/drawing/coordinator.py": ("turn-draw",),
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertFalse(plan.browser_full)
                self.assertEqual(expected, plan.browser_focuses)

    def test_compiler_and_session_only_changes_keep_compact_smoke_only(self):
        for path in (
            "quorune/compiler/damage_templates.py",
            "quorune/session.py",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertFalse(plan.browser_full)
                self.assertEqual((), plan.browser_focuses)

    def test_engine_changes_force_complete_high_risk_gate(self):
        plan = classify_changes(["quorune/engine.py"])
        self.assertEqual("high_risk_source", plan.risk_class)
        self.assertTrue(plan.browser_full)
        self.assertTrue(plan.windows_full)

    def test_engine_priority_or_yield_symbols_require_complete_browser(self):
        for symbol in (
            "CommanderEngine._grant_priority",
            "CommanderEngine._set_yield",
            "CommanderEngine._record_action_opportunity",
        ):
            with self.subTest(symbol=symbol):
                plan = classify_changes(
                    ["quorune/engine.py"],
                    changed_symbols=(f"quorune/engine.py:{symbol}",),
                )
                self.assertTrue(plan.browser_full)
                self.assertIn(
                    "browser-facing-priority-and-yield",
                    plan.matched_rule_ids,
                )

    def test_changed_line_ranges_resolve_the_smallest_qualified_symbol(self):
        source = """\
class CommanderEngine:
    def _grant_priority(self):
        value = 1
        return value

    def unrelated(self):
        return 2
"""
        self.assertEqual(
            ("CommanderEngine._grant_priority",),
            _symbols_for_ranges(source, ((3, 3, ""),)),
        )

    def test_changed_symbol_discovery_includes_deleted_base_method(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(
                ["git", "config", "user.email", "tests@example.invalid"],
                cwd=root,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Impact Tests"],
                cwd=root,
                check=True,
            )
            module = root / "quorune" / "engine.py"
            module.parent.mkdir()
            module.write_text(
                "class CommanderEngine:\n"
                "    def _grant_priority(self):\n"
                "        return True\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-q", "-m", "base"],
                cwd=root,
                check=True,
            )
            base = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                text=True,
                encoding="ascii",
            ).strip()
            module.write_text(
                "class CommanderEngine:\n"
                "    def unrelated(self):\n"
                "        return False\n",
                encoding="utf-8",
            )

            symbols = changed_python_symbols(
                base,
                include_worktree=True,
                root=root,
            )

        self.assertIn(
            "quorune/engine.py:CommanderEngine._grant_priority",
            symbols,
        )

    def test_changed_symbols_batch_both_sides_and_preserve_untracked_scope(self):
        from unittest import mock

        from scripts import change_impact, generated_owner_cache

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root).decode("ascii").strip()

            def commit(message):
                git("add", ".")
                git("-c", "user.name=Impact Tests", "-c", "user.email=tests@example.invalid",
                    "commit", "--no-gpg-sign", "-qm", message)

            git("init", "-q")
            paths = [f"unit_{i}.py" for i in range(17)]
            for path in paths:
                (root / path).write_text("def previous(): return 'old'\n", encoding="utf-8")
            commit("base")
            base = git("rev-parse", "HEAD")
            for path in paths:
                (root / path).write_text("def upstream_only(): pass\n", encoding="utf-8")
            commit("upstream commit outside the candidate branch")
            upstream = git("rev-parse", "HEAD")
            git("branch", "impact-peer", upstream)
            git("checkout", "-q", "--detach", base)
            for path in paths:
                (root / path).write_text("def current(): return 'new'\n", encoding="utf-8")
            (root / "added.py").write_text("def added(): pass\n", encoding="utf-8")
            commit("changes")
            (root / "untracked.py").write_text("def local(): pass\n", encoding="utf-8")

            for worktree in (False, True):
                # Worktree diffs use the supplied revision, CI diffs its merge-base.
                historical = upstream if worktree else base
                old_name = "upstream_only" if worktree else "previous"
                expected = {f"{path}:{method}" for path in paths for method in (old_name, "current")}
                expected.add("added.py:added")
                with self.subTest(worktree=worktree), mock.patch.object(
                    generated_owner_cache, "_run_git", wraps=generated_owner_cache._run_git,
                ) as batch_git, mock.patch.object(
                    change_impact, "run_git", wraps=change_impact.run_git,
                ) as scalar_git:
                    actual = changed_python_symbols("impact-peer", root=root, include_worktree=worktree)
                    wanted = expected | ({"untracked.py:local"} if worktree else set())
                    self.assertEqual(tuple(sorted(wanted)), actual)
                    self.assertEqual(["ls-tree", "cat-file"], [c.args[1] for c in batch_git.call_args_list])
                    self.assertEqual(historical, batch_git.call_args_list[0].args[-1])
                    self.assertEqual([f"{historical}:added.py"], [
                        c.args[2] for c in scalar_git.call_args_list if c.args[1] == "show"
                    ])

    def test_base_source_batches_preserve_raw_framing_and_git_text_newlines(self):
        import hashlib
        from unittest import mock

        from scripts import change_impact, generated_owner_cache

        root = Path("unused")
        paths = [f"group {i}.py" for i in range(129)]
        body = "# café\r\n# second\rdef f(): pass\n".encode("utf-8")
        oid = hashlib.sha256(f"blob {len(body)}\0".encode() + body).hexdigest()
        row = f"{oid} blob {len(body)}\n".encode("ascii") + body + b"\n"

        def batch(_root, *args, input_bytes=None):
            if args[0] == "ls-tree":
                return b"".join(f"100644 blob {oid}\t{path}\0".encode() for path in paths)
            self.assertEqual(("cat-file", "--batch"), args)
            return row * len(input_bytes.splitlines())

        with mock.patch.object(generated_owner_cache, "_run_git", side_effect=batch) as calls:
            actual = list(change_impact._base_python_sources(root, "pinned", paths))
        self.assertEqual([(p, "# café\n# second\ndef f(): pass\n") for p in paths], actual)
        self.assertEqual([128, 1], [
            len(c.kwargs["input_bytes"].splitlines()) for c in calls.call_args_list if c.args[1] == "cat-file"
        ])

    def test_base_source_batch_failure_retries_every_row_with_original_error_handling(self):
        import hashlib
        from unittest import mock

        from scripts import change_impact, generated_owner_cache

        root = Path("unused")
        paths = [f"file{i}.py" for i in range(16)]
        bodies = [f"original {i}".encode() for i in range(len(paths))]
        oids = [hashlib.sha1(f"blob {len(b)}\0".encode() + b, usedforsecurity=False).hexdigest()
                for b in bodies]
        entries = b"".join(f"100644 blob {oid}\t{p}\0".encode() for oid, p in zip(oids, paths, strict=True))
        rows = [f"{oid} blob {len(body)}\n".encode() + body + b"\n"
                for oid, body in zip(oids, bodies, strict=True)]

        def original(_root, action, spec, *, text, encoding):
            self.assertEqual(("show", True, "utf-8"), (action, text, encoding))
            if spec == "base:file1.py":
                raise subprocess.CalledProcessError(128, "git show")
            if spec == "base:file2.py":
                return b"\xff".decode(encoding)
            return spec

        tails = b"".join(rows[2:])
        failures = {
            "promised blob missing": rows[0] + b"base:file1.py missing\n",
            "truncated": rows[0] + b"truncated",
            "bad UTF-8": rows[0] + f"{oids[1]} blob 1\n".encode() + b"\xff\n" + tails,
            "negative size": rows[0] + f"{oids[1]} blob -1\n".encode() + tails,
            "swapped objects": rows[1] + rows[0] + tails,
            "replaced body": rows[0] + rows[1].replace(b"original 1", b"original 0") + tails,
        }
        for reason, failure in failures.items():
            with self.subTest(reason=reason), mock.patch.object(
                generated_owner_cache, "_run_git", side_effect=[entries, failure],
            ), mock.patch.object(change_impact, "run_git", side_effect=original) as scalar:
                actual = list(change_impact._base_python_sources(root, "base", paths))
                self.assertEqual([(p, f"base:{p}") for p in paths if p not in paths[1:3]], actual)
                self.assertEqual(len(paths), scalar.call_count)

        with mock.patch.object(
            generated_owner_cache, "_run_git",
            side_effect=[entries, generated_owner_cache.GeneratedOwnerCacheError("promisor fetch failed")],
        ), mock.patch.object(change_impact, "run_git", side_effect=OSError("Git unavailable")):
            with self.assertRaisesRegex(OSError, "Git unavailable"):
                list(change_impact._base_python_sources(root, "base", paths))

    def test_persistence_and_projection_still_require_complete_browser(self):
        for path in (
            "quorune/persistence.py",
            "quorune/projection.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(classify_changes([path]).browser_full)

    def test_natural_winner_rules_owners_require_soak_group(self):
        for path in (
            "quorune/commander.py",
            "quorune/damage_results.py",
            "quorune/state_based_actions.py",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertTrue(plan.browser_full)
                self.assertIn(
                    "natural-winner-critical-path", plan.matched_rule_ids
                )

    def test_protection_changes_cover_each_interaction_owner(self):
        plan = classify_changes(["quorune/protection.py"])

        self.assertEqual(
            {
                "compiler-cardprogram",
                "counter-continuous-effects",
                "events-replacement-zone",
                "state-actions-damage",
                "targets-choices-continuations",
            },
            set(plan.test_suites),
        )
        self.assertIn(
            "protection-and-attachment-interactions",
            plan.matched_rule_ids,
        )
        self.assertFalse(plan.browser_full)

    def test_scheduler_sources_select_harvest_contract_fixtures(self):
        for path in (
            "platform/rules-subsystems.json",
            "quorune/work_selection_bundles.py",
            "scripts/harvest_outcome_history.py",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertIn("test_rules_scheduler", plan.test_modules)
                self.assertIn("rules-scheduler", plan.checks)
                self.assertIn(
                    "scheduler-harvest-contract", plan.matched_rule_ids
                )

    def test_restrictive_library_search_owner_selects_search_contract(self):
        for path in (
            "quorune/compiler/library_search_templates.py",
            "quorune/rules/library_search_capability_shapes.py",
            "quorune/selection/searching.py",
            "tests/fixtures/fixed-library-search-cards.json",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertLessEqual(
                    {
                        "test_card_program_trust",
                        "test_fixed_library_searches",
                        "test_rules_scheduler",
                        "test_semantic_searches",
                        "test_storm_rules",
                        "test_typecycling",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "fixed-restrictive-library-search-contract",
                    plan.matched_rule_ids,
                )

    def test_shared_target_sources_select_return_capability_inventory(self):
        for path in (
            "quorune/compiler/direct_target.py",
            "quorune/compiler/return_to_hand_templates.py",
            "quorune/rules/graveyard_card_targets.py",
            "quorune/rules/node_capability_shapes.py",
            "tests/fixtures/targeted-graveyard-return-cards.json",
            "tests/fixtures/targeted-return-to-hand-cards.json",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertLessEqual(
                    {
                        "test_fixed_counter_event_triggers",
                        "test_fixed_effect_clause_sequences",
                        "test_fixed_homogeneous_target_sets",
                        "test_fixed_optional_effect_choices",
                        "test_graveyard_return_rules",
                        "test_return_to_hand_rules",
                        "test_rules_scheduler",
                        "test_targeted_graveyard_return_effect_clauses",
                        "test_targeted_return_to_hand_effect_clauses",
                    },
                    set(plan.test_modules),
                )
                self.assertIn(
                    "targeted-return-capability-contract",
                    plan.matched_rule_ids,
                )

    def test_semantic_transition_sources_select_pr_evidence_contract(self):
        for path in (
            "platform/rules-subsystems.json",
            "scripts/harvest_outcome_history.py",
            "scripts/pr_evidence.py",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertIn("test_pr_body_policy", plan.test_modules)
                self.assertIn(
                    "semantic-transition-pr-evidence-contract",
                    plan.matched_rule_ids,
                )

    def test_source_combat_growth_owner_selects_public_event_contract(self):
        plan = classify_changes(
            ["quorune/compiler/fixed_source_combat_growth.py"]
        )
        self.assertIn(
            "source-combat-growth-trigger-contract",
            plan.matched_rule_ids,
        )
        self.assertTrue(
            {
                "test_attack_keyword_compiler",
                "test_attack_transitions",
                "test_block_keyword_compiler",
                "test_block_transitions",
                "test_fixed_counter_event_triggers",
                "test_prowess_rules",
                "test_rules_scheduler",
            }.issubset(plan.test_modules)
        )

    def test_entry_return_owner_selects_choice_and_zone_contracts(self):
        plan = classify_changes(
            ["quorune/compiler/fixed_entry_return_requirements.py"]
        )
        self.assertIn(
            "entry-return-trigger-contract",
            plan.matched_rule_ids,
        )
        self.assertTrue(
            {
                "test_card_program_trust",
                "test_fixed_affected_player_discards",
                "test_fixed_affected_player_sacrifices",
                "test_fixed_counter_event_triggers",
                "test_return_to_hand_rules",
                "test_rules_scheduler",
                "test_zone_general_rules",
            }.issubset(plan.test_modules)
        )

    def test_browser_action_and_choice_contracts_are_explicit(self):
        for path in (
            "quorune/rules/action_catalog.py",
            "quorune/choice_forms.py",
            "quorune/projection.py",
        ):
            with self.subTest(path=path):
                plan = classify_changes([path])
                self.assertTrue(plan.browser_full)
                self.assertTrue(plan.browser_full_reasons)

    def test_windows_sensitive_change_requests_full_windows_gate(self):
        plan = classify_changes(["server/launcher.py"])
        self.assertTrue(plan.windows_full)

    def test_workflow_change_exercises_both_platform_gates(self):
        plan = classify_changes([".github/workflows/ci.yml"])
        self.assertTrue(plan.browser_full)
        self.assertTrue(plan.windows_full)
        self.assertIn("generated-validation", plan.test_suites)
        self.assertEqual("high_risk_source", plan.risk_class)

    def test_unknown_core_module_falls_back_to_core_domain(self):
        plan = classify_changes(["quorune/example_future.py"])
        self.assertEqual(("core-domain",), plan.test_suites)

    def test_labels_can_force_expensive_platform_gates(self):
        plan = classify_changes(
            ["README.md"], labels=("browser-full", "windows-full")
        )
        self.assertTrue(plan.browser_full)
        self.assertTrue(plan.windows_full)

    def test_explicit_complete_label_selects_the_full_primary_inventory(self):
        from scripts.ci_plan import selected_test_plan
        from scripts.test_shards import load_manifest

        paths = ["quorune/mana_source_discovery.py"]
        self.assertEqual("ordinary_source", classify_changes(paths).risk_class)
        plan = classify_changes(paths, labels=("ci-complete",))
        self.assertEqual("high_risk_source", plan.risk_class)
        self.assertTrue(plan.browser_full)
        self.assertTrue(plan.windows_full)
        self.assertTrue(plan.package_full)
        expected = {module for modules in load_manifest()["primary_shards"].values() for module in modules}
        self.assertEqual(expected, set(selected_test_plan(plan)["selected_test_modules"]))

    def test_labels_can_select_focused_browser_journeys(self):
        plan = classify_changes(
            ["README.md"],
            labels=("browser-combat", "browser-turn-draw"),
        )
        self.assertFalse(plan.browser_full)
        self.assertEqual(("combat", "turn-draw"), plan.browser_focuses)
        self.assertEqual(("@combat", "@turn-draw"), plan.browser_focus_patterns)


if __name__ == "__main__":
    unittest.main()
