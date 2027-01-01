from __future__ import annotations

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from scripts.quick_gate import build_plan


class QuickGatePlanTests(unittest.TestCase):
    def test_artifact_guard_precedes_expensive_checks_and_both_push_paths(self):
        for phase in ('normal', 'pre-corpus'):
            with self.subTest(phase=phase):
                steps = build_plan(('platform/test-shards.json',), phase=phase)['steps']
                names = [step.name for step in steps]
                guard, = [step for step in steps if step.name == 'repository-artifacts']
                self.assertEqual(('scripts/validate_repository.py', '--tracked-only'), guard.command[-2:])
                ownership, = [step for step in steps
                              if step.command[1:] == ('scripts/test_shards.py', 'validate')]
                self.assertEqual('test-shard-partition', ownership.name)
                self.assertLess(names.index(guard.name), names.index('explicit-text-encoding'))
                self.assertLess(names.index('explicit-text-encoding'), names.index(ownership.name))
                self.assertLess(names.index(ownership.name), names.index('compile'))
                self.assertLess(names.index(ownership.name), names.index('generated-owner-plan'))
        root = Path(__file__).resolve().parents[1]
        hook = (root / '.githooks' / 'pre-push').read_text(encoding='utf-8')
        guard = hook.index('scripts/validate_repository.py" --fast-push')
        self.assertLess(hook.index('scripts/validate_push_refs.py'), guard)
        self.assertNotIn('--verify-receipt', hook)
        self.assertNotIn('--check-source-readiness', hook)
        self.assertNotIn('scripts/quick_gate.py', hook)
        cloud = (root / '.github/workflows/generated-artifacts.yml').read_text(encoding='utf-8')
        plan = cloud.split('\n  database:', 1)[0]
        self.assertIn('python scripts/quick_gate.py', plan)
        self.assertIn('--phase pre-corpus', plan)
        self.assertIn('--base "${{ steps.source.outputs.base_sha }}"', plan)
        self.assertNotIn('continue-on-error: true', plan)

    def test_pre_corpus_publishes_the_exact_owner_plan_once(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import os
        from unittest.mock import patch
        from scripts import cloud_generated_artifacts as cloud, quick_gate

        workflow = (quick_gate.ROOT / ".github/workflows/generated-artifacts.yml").read_text(encoding="utf-8")
        job = workflow.split("\n  database:", 1)[0]
        self.assertNotIn("cloud_generated_artifacts.py plan", job)
        self.assertEqual(1, job.count("python scripts/quick_gate.py"))
        self.assertIn("- id: owners\n        name: Run pre-corpus sentinels", job)
        for name in ("database_required", "affected_owners"):
            self.assertIn("steps.owners.outputs." + name, job)

        base = "a" * 40
        plan = build_plan([".github/workflows/generated-artifacts.yml"], phase="pre-corpus", base_ref=base)
        owner, = [s for s in plan["steps"] if s.name == "generated-owner-plan"]
        self.assertEqual(("scripts/cloud_generated_artifacts.py", "plan", "--base-ref", base),
                         owner.command[1:])
        with tempfile.TemporaryDirectory() as raw:
            output = Path(raw) / "outputs"
            plan["database"] = str(Path(raw) / "test.db")

            def run(command, *, env, **kwargs):
                if command == owner.command:
                    self.assertEqual(str(output), env["GITHUB_OUTPUT"])
                    with patch.dict(os.environ, env, clear=True):
                        cloud.plan(command[-1])
                else:
                    self.assertNotIn("GITHUB_OUTPUT", env)
                return subprocess.CompletedProcess(command, 0)

            decision = {"owners": ["rules-derived"], "earliest_owner": "rules-derived",
                        "database_required": False}
            with (patch.dict(os.environ, GITHUB_OUTPUT=str(output)),
                  patch.object(cloud, "affected_owner_plan", return_value=decision) as resolve,
                  patch.object(quick_gate.subprocess, "run", side_effect=run),
                  redirect_stdout(StringIO())):
                self.assertEqual(0, quick_gate._run(plan))
            resolve.assert_called_once_with(base_ref=base, root=cloud.ROOT)
            self.assertEqual(['affected_owners=["rules-derived"]', 'database_required=false',
                              'earliest_owner=rules-derived'], output.read_text(encoding="utf-8").splitlines())

    def test_pre_corpus_owner_failure_stops_later_steps(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from scripts import quick_gate

        plan = build_plan([".github/workflows/ci.yml"], phase="pre-corpus")
        owner, = [s for s in plan["steps"] if s.name == "generated-owner-plan"]
        with tempfile.TemporaryDirectory() as raw, redirect_stdout(StringIO()):
            plan["database"] = str(Path(raw) / "test.db")
            failure = subprocess.CompletedProcess(owner.command, 7)
            with patch.object(quick_gate.subprocess, "run", return_value=failure) as run:
                plan["steps"] = (owner, quick_gate.QuickStep("later", ("unreachable",)))
                self.assertEqual(7, quick_gate._run(plan))
            run.assert_called_once()
            self.assertEqual(owner.command, run.call_args.args[0])

    def test_grammar_and_trust_changes_run_self_hosted_interaction_promotion_contract(self):
        for source in ('quorune/compiler/fixed_damage_roles.py', 'quorune/rules/temporary_keyword_removal.py',
                       'tests/high_risk_interaction_support.py', 'platform/reusable-piece-interaction-evidence.json'):
            for phase in ('normal', 'pre-corpus'):
                with self.subTest(source=source, phase=phase):
                    plan = build_plan((source,), phase=phase)
                    step, = [s for s in plan['steps'] if s.name == 'interaction-boundary-promotion-contract']
                    self.assertEqual(('test_high_risk_interaction_assurance.py', '-k', 'HighRiskPromotionSentinelTests'), step.command[-3:])
                    admission, = [s for s in plan['steps'] if s.name == 'compiler-promotion-admission-contract']
                    self.assertEqual(('fixed_subset_discard_draw','fixed_entwine','fixed_overload',
                                      'external_entry_tapped','external_entry_tapped','fixed_cleave',
                                      'source_tap_duration','activation_result_authority','activation_result_authority',
                                      'public_condition_self_replacements','public_condition_self_replacements',
                                      'optional_counter_payments','continuous_compiler_hardening','scoped_target_colors',
                                      'fixed_damage_effect_clauses','discard_results'),
                                     tuple(command.split('.')[1].removeprefix('test_') for command in admission.command[3:]))
                    self.assertTrue(all(command.startswith('tests.test_') for command in admission.command[3:]))
                    if phase == 'pre-corpus':
                        self.assertNotIn('affected-tests', [s.name for s in plan['steps']])
                        self.assertNotIn('build-test-database', [s.name for s in plan['steps']])
        unrelated = build_plan(('docs/index.md',), phase='pre-corpus')
        self.assertNotIn('interaction-boundary-promotion-contract', [s.name for s in unrelated['steps']])

    def test_player_sequence_changes_select_existing_compiler_consumers_before_census(self):
        # This unit checks routing. Real partition validation remains covered by
        # the manifest owner and the normal/pre-corpus integration check below.
        sources=('quorune/compiler/target_player_sequences.py',
            'quorune/compiler/bound_effect_programs.py',
            'quorune/compiler/effect_template_composition.py')
        for source in sources:
            for phase in ('normal','pre-corpus'):
                with self.subTest(source=source,phase=phase):
                    plan=build_plan((source,),phase=phase)
                    step,=[row for row in plan['steps'] if row.name=='target-player-sequence-owner-contract']
                    self.assertEqual(('tests.test_bound_effect_programs.BoundEffectProgramCompilerTests',
                        'tests.test_fixed_affected_player_discards.FixedAffectedPlayerDiscardCompilerTests',
                        'tests.test_fixed_player_counter_placement_effects.FixedPlayerCounterPlacementCompilerTests'),step.command[-3:])
        unrelated=build_plan(('docs/index.md',),phase='pre-corpus')
        self.assertNotIn('target-player-sequence-owner-contract',[row.name for row in unrelated['steps']])

    def test_retained_program_owner_changes_select_a_single_scoped_gate(self):
        token = "quorune/fixed_token_production.py"
        ordered = "quorune/rules/closed_effect_program_shapes.py"

        def selected(*paths):
            return [step.command[3:] for step in build_plan(paths, phase="pre-corpus")["steps"]
                    if step.name == "retained-program-owner-contract"]

        token_checks, = selected(token)
        ordered_checks, = selected(ordered)
        combined, = selected(token, ordered)
        self.assertEqual(1, len(token_checks))
        self.assertEqual(3, len(ordered_checks))
        self.assertEqual((*token_checks, *ordered_checks), combined)
        self.assertTrue(all(name.startswith("tests.test_") for name in combined))
        self.assertEqual([], selected("quorune/compiler/query_characteristic_templates.py"))

    def test_changed_workflows_run_the_generated_contract_early(self):
        for phase in ("normal", "pre-corpus"):
            with self.subTest(phase=phase):
                changed = build_plan((".github/workflows/ci.yml",), phase=phase)["steps"]
                names = [step.name for step in changed]
                contract = names.index("generated-workflow-contract")
                self.assertLess(contract, names.index("generated-owner-plan"))
                self.assertEqual(
                    "tests.test_generated_artifacts.GeneratedArtifactFinalizationTests."
                    "test_broad_generated_ci_uses_the_canonical_finalizer_only",
                    changed[contract].command[-1],
                )
                docs = build_plan(("docs/index.md",), phase=phase)["steps"]
                self.assertNotIn("generated-workflow-contract", [step.name for step in docs])

    def test_normal_inventory_contains_the_same_pre_corpus_obligations(self):
        paths=("quorune/compiler/collection_quantity_templates.py", "tests/test_quick_gate.py")
        pre=build_plan(paths,phase="pre-corpus")
        normal=build_plan(paths,phase="normal")
        inventory={step.name:step for step in normal["steps"]}
        self.assertIn("explicit-text-encoding",inventory)
        for step in pre["steps"]:
            with self.subTest(step=step.name):
                self.assertEqual(step,inventory[step.name])

    def test_pre_corpus_text_encoding_uses_bounded_command_and_exact_input(self):
        paths=('tests/test_quick_gate.py',)*1200+('docs/index.md',)
        plan=build_plan(paths,phase='pre-corpus')
        step=next(step for step in plan['steps'] if step.name=='explicit-text-encoding')
        self.assertLess(len(subprocess.list2cmdline(step.command)),1024)
        self.assertIn('--changed-files-stdin',step.command)
        self.assertEqual(list(paths[:-1]),json.loads(step.input_text))

    def test_large_explicit_file_list_reaches_real_encoding_validation_without_argv_growth(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            good=Path(directory)/'valid-source-é.py';bad=Path(directory)/'invalid-source.py'
            good.write_text("from pathlib import Path\nPath('x').read_text(encoding='utf-8')\n",encoding='utf-8')
            bad.write_text("from pathlib import Path\nPath('x').read_text()\n",encoding='utf-8')
            paths=[str(good)]*1200+[str(bad)]
            self.assertGreater(len(subprocess.list2cmdline([argument for path in paths for argument in ('--changed-file',path)])),32767)
            command=[sys.executable,'scripts/quick_gate.py','--validate-text-io','--changed-files-stdin']
            result=subprocess.run(command,cwd=root,input=json.dumps(paths),text=True,encoding='utf-8',capture_output=True)
            self.assertEqual(1,result.returncode,result.stderr)
            value=json.loads(result.stdout);self.assertEqual(1201,value['checked_python_files'])
            self.assertEqual([str(bad)],[row['path'] for row in value['violations']])
            empty=subprocess.run(command,cwd=root,input='[]',text=True,encoding='utf-8',capture_output=True)
            self.assertEqual(0,empty.returncode,empty.stderr);self.assertEqual(0,json.loads(empty.stdout)['checked_python_files'])

    def test_explicit_file_list_rejects_malformed_input_and_ambiguous_selection(self):
        root=Path(__file__).resolve().parents[1]
        command=[sys.executable,'scripts/quick_gate.py','--validate-text-io','--changed-files-stdin']
        for value in ('{}','true','[null]','[""]','not JSON'):
            with self.subTest(value=value):
                result=subprocess.run(command,cwd=root,input=value,text=True,encoding='utf-8',capture_output=True)
                self.assertEqual(2,result.returncode)
        result=subprocess.run([*command,'--changed-file','tests/test_quick_gate.py'],cwd=root,input='[]',text=True,encoding='utf-8',capture_output=True)
        self.assertEqual(2,result.returncode)

    def test_changed_test_and_subsystem_are_deduplicated(self):
        plan = build_plan(
            (
                "quorune/life_change.py",
                "tests/test_life_change.py",
            )
        )
        self.assertEqual(1, plan["test_modules"].count("test_life_change"))
        names = [step.name for step in plan["steps"]]
        self.assertIn("affected-tests", names)
        self.assertIn("compact-ci-dependencies", names)
        self.assertLess(
            names.index("compact-ci-dependencies"),
            names.index("affected-tests"),
        )
        self.assertIn("architecture", names)
        self.assertEqual(1, names.count("generated-finalization"))
        build = next(
            step.command
            for step in plan["steps"]
            if step.name == "build-test-database"
        )
        self.assertIn("build-ci", build)
        self.assertNotIn("--fixture", build)

    def test_docs_only_plan_runs_the_direct_policy_owner(self):
        plan = build_plan(("README.md",))
        names = [step.name for step in plan["steps"]]
        self.assertIn("build-test-database", names)
        self.assertIn("affected-tests", names)
        self.assertEqual(("test_documentation_policy",), plan["test_modules"])
        self.assertIn("generated-finalization", names)
        self.assertNotIn("documentation", names)

    def test_browser_plan_builds_without_running_e2e(self):
        plan = build_plan(("web/src/App.tsx",))
        names = [step.name for step in plan["steps"]]
        self.assertIn("browser-build", names)
        self.assertFalse(any("e2e" in name for name in names))

    def test_compiler_plan_checks_card_unlock_frontier(self):
        plan = build_plan(("quorune/compiler/oracle_parser.py",))
        names = [step.name for step in plan["steps"]]
        self.assertIn("generated-finalization", names)
        self.assertNotIn("card-unlock-frontier", names)
        self.assertNotIn("reusable-pieces", names)

    def test_pr322_escape_sources_select_focused_contract_modules(self):
        plan = build_plan(
            (
                "platform/rules-subsystems.json",
                "quorune/compiler/direct_target.py",
            )
        )

        self.assertIn("test_rules_scheduler", plan["test_modules"])
        self.assertIn(
            "test_targeted_return_to_hand_effect_clauses",
            plan["test_modules"],
        )

    def test_typed_query_change_selects_legacy_owner_overlap(self):
        plan = build_plan(
            ("quorune/compiler/query_characteristic_templates.py",)
        )

        self.assertIn(
            "test_fixed_public_state_characteristics",
            plan["test_modules"],
        )

        public_state_plan = build_plan(
            ("quorune/compiler/public_state_queries.py",)
        )
        self.assertIn(
            "test_indestructible_rules",
            public_state_plan["test_modules"],
        )
        self.assertIn(
            "test_rules_scheduler",
            public_state_plan["test_modules"],
        )

    def test_pre_corpus_plan_runs_identity_sentinels_without_generators(self):
        plan = build_plan(
            ("quorune/compiler/oracle_parser.py",),
            phase="pre-corpus",
            base_ref="origin/main",
        )
        names = [step.name for step in plan["steps"]]

        self.assertEqual("pre-corpus", plan["phase"])
        self.assertIn("generated-owner-plan", names)
        self.assertIn("compiler-identity", names)
        self.assertIn("architecture-policy", names)
        self.assertIn("capability-evidence-declarations", names)
        self.assertIn("rules-selection-policy", names)
        policy_step = next(
            step for step in plan["steps"] if step.name == "reusable-piece-policy"
        )
        self.assertEqual(
            ("scripts/update_reusable_piece_matrix.py", "--validate-policy"),
            policy_step.command[-2:],
        )
        self.assertIn("change-impact-contract", names)
        self.assertIn("mutation-patch-target-integrity", names)
        self.assertNotIn("generated-finalization", names)
        self.assertNotIn("compact-ci-dependencies", names)
        self.assertNotIn("build-test-database", names)
        self.assertNotIn("affected-tests", names)
        self.assertEqual((), plan["test_modules"])
        self.assertTrue(plan["deferred_test_modules"])

    def test_pre_corpus_search_change_checks_the_saga_residual_carrier(self):
        plan = build_plan(
            ("quorune/compiler/library_search_templates.py",),
            phase="pre-corpus",
        )
        step = next(
            step for step in plan["steps"]
            if step.name == "search-saga-residual-carrier-contract"
        )
        self.assertEqual(
            "test_counted_search_promotion_preserves_saga_reanimation_boundary",
            step.command[-1],
        )
        self.assertEqual((), plan["test_modules"])

    def test_pre_corpus_target_carrier_sentinel_is_owned_and_bounded(self):
        plan = build_plan(
            ("quorune/compiler/tap_state_event_bindings.py",),
            phase="pre-corpus",
        )
        steps = {step.name: step.command for step in plan["steps"]}
        self.assertIn("target-corpus-carrier-contract", steps)
        self.assertEqual(
            "test_tap_state_target_body_is_accepted_by_corpus_assurance",
            steps["target-corpus-carrier-contract"][-1],
        )
        self.assertNotIn("affected-tests", steps)

    def test_pre_corpus_quantity_change_selects_exact_adjacent_boundaries(self):
        plan = build_plan(
            ("quorune/compiler/collection_quantity_templates.py",),
            phase="pre-corpus",
        )
        boundaries = [step for step in plan["steps"]
                      if step.name.startswith("quantity-boundary-")]
        step, = boundaries
        self.assertEqual(("-m", "unittest", "-v"), step.command[1:4])
        selected = step.command[4:]
        self.assertTrue(all(name.startswith("tests.") for name in selected))
        self.assertEqual(
            (
                "test_versioned_codec_keeps_legacy_counts_and_closed_exclusions",
                "test_closed_characteristic_families_compile_exact_and_near_misses_remain_residual",
                "test_query_characteristic_grammar_keeps_ambiguous_families_residual",
                "test_query_power_toughness_definition_grammar_keeps_open_families_residual",
                "test_public_condition_closure_compiles_typed_queries_and_facts",
                "test_undefined_x_dynamic_targets_and_open_definitions_remain_residual",
            ),
            tuple(name.rsplit(".", 1)[-1] for name in selected),
        )
        self.assertEqual((), plan["test_modules"])

    def test_pre_corpus_plan_runs_affected_manual_performance_contract(self):
        plan = build_plan(
            ("quorune/card_programs/runtime.py",),
            phase="pre-corpus",
            base_ref="origin/main",
        )
        steps = {step.name: step.command for step in plan["steps"]}

        self.assertEqual(
            (
                str(Path(sys.executable).resolve()),
                "scripts/benchmark_continuous_effects.py",
                "--check",
            ),
            steps["continuous-effect-performance"],
        )

    def test_reusable_piece_change_checks_inventory(self):
        plan = build_plan(("quorune/reusable_pieces/generation.py",))
        names = [step.name for step in plan["steps"]]
        self.assertIn("generated-finalization", names)
        self.assertNotIn("reusable-pieces", names)

    def test_compact_card_dependency_sources_select_early_closure(self):
        for path in (
            "tests/fixtures/echo-rules-cards.json",
            "examples/mishra-eminent-one.txt",
            "platform/test-shards.json",
            "quorune/carddb.py",
        ):
            with self.subTest(path=path):
                plan = build_plan((path,))
                names = [step.name for step in plan["steps"]]
                self.assertIn("compact-ci-dependencies", names)
                if "affected-tests" in names:
                    self.assertLess(
                        names.index("compact-ci-dependencies"),
                        names.index("affected-tests"),
                    )

    def test_rust_lowering_and_rules_runtime_smoke_plans(self):
        python = str(Path(sys.executable).resolve())
        base_rust = [
            ("rust-command-schema", (python, "rust/rules-runtime/generate_command_schema.py", "--check")),
            ("rust-format", ("cargo", "fmt", "--all", "--", "--check")),
            ("rust-architecture", ("cargo", "run", "--locked", "-p", "xtask", "--", "arch")),
            ("rust-mana", ("cargo", "test", "--locked", "-p", "np-mana")),
            ("rust-rule-kernel", ("cargo", "test", "--locked", "-p", "np-rule-kernel")),
            ("rust-game-types", ("cargo", "test", "--locked", "-p", "np-game-types")),
            ("rust-rules", ("cargo", "test", "--locked", "-p", "np-rules-native", "--no-default-features")),
            ("rust-python-extension", ("cargo", "check", "--locked", "--manifest-path", "rust/python/Cargo.toml")),
        ]
        lowering_steps = [
            ("rust-lowering-lib", (
                "cargo", "test", "--locked", "-p", "np-lowering",
                "--no-default-features", "--features", "native-game", "--lib",
            )),
            ("rust-lowering-grammar", (
                "cargo", "test", "--locked", "-p", "np-lowering-input", "-p", "np-lower-queries",
                "-p", "np-lower-targets", "-p", "np-lower-costs",
            )),
            ("rust-lowering-bins", (
                "cargo", "test", "--locked", "-p", "np-lowering",
                "--no-default-features", "--features", "native-game", "--bins",
            )),
            ("rust-lowering-mana-and-graveyard", (
                "cargo", "test", "--locked", "-p", "np-lowering",
                "--no-default-features", "--features", "native-game", "--test", "mana_and_graveyard",
            )),
            ("rust-lowering-doc", (
                "cargo", "test", "--locked", "-p", "np-lowering",
                "--no-default-features", "--features", "native-game", "--doc",
            )),
        ]
        native_game_steps = [
            ("rust-native-game", (
                "cargo", "test", "--locked", "-p", "np-rules-native",
                "--no-default-features", "--features", "native-game", "--lib", "game::",
            )),
            ("rust-rules-artifact-admission", (
                "cargo", "test", "--locked", "-p", "np-rules-native",
                "--no-default-features", "--features", "native-game", "--test", "artifact_admission",
            )),
            ("rust-native-cli", (
                "cargo", "test", "--locked", "-p", "np-native-cli", "--all-targets",
            )),
            ("rust-rules-layers-and-combat", (
                "cargo", "test", "--locked", "-p", "np-rules-native",
                "--no-default-features", "--features", "native-game", "--test", "layers_and_combat",
            )),
            ("rust-native-game-python-adapter", (
                "cargo", "check", "--locked", "--manifest-path", "rust/python/Cargo.toml",
                "--no-default-features", "--features", "native-game", "--lib",
            )),
            ("rust-native-game-doc", (
                "cargo", "test", "--locked", "-p", "np-rules-native",
                "--no-default-features", "--features", "native-game", "--doc",
            )),
            ("rust-ai", ("cargo", "test", "--locked", "-p", "np-ai")),
        ]
        conformance_steps = [
            ("rust-engine-conformance", ("cargo", "test", "--locked", "-p", "np-engine-conformance")),
        ]
        expected_by_path = {
            "rust/lowering/src/lowering/triggers/steps_and_draw.rs": base_rust + conformance_steps + lowering_steps,
            "rust/lowering/tests/mana_and_graveyard.rs": base_rust + conformance_steps + lowering_steps,
            "rust/rules-runtime/src/game/effects/goad.rs": base_rust + conformance_steps + native_game_steps,
            "rust/rules-runtime/tests/artifact_admission.rs": base_rust + conformance_steps + native_game_steps,
            "rust/rules-runtime/tests/layers_and_combat.rs": base_rust + conformance_steps + native_game_steps,
            "rust/mana/src/mana_solver.rs": base_rust + native_game_steps + [
                ("rust-game-api-mana", ("cargo", "test", "--locked", "-p",
                 "null-priority-game-api", "--features", "native-game", "--test", "step_mana")),
            ],
        }
        for path, expected in expected_by_path.items():
            with self.subTest(path=path):
                steps = build_plan((path,))["steps"]
                rust_steps = [(step.name, step.command) for step in steps if step.name.startswith("rust-")]
                self.assertEqual(expected, rust_steps)
                # Plain np-python adapter check is always preserved.
                self.assertIn(
                    ("rust-python-extension", ("cargo", "check", "--locked", "--manifest-path", "rust/python/Cargo.toml")),
                    rust_steps,
                )
                # No command may request undefined feature `python` on np-python.
                for _, command in rust_steps:
                    if "rust/python/Cargo.toml" in command and "--features" in command:
                        features = command[command.index("--features") + 1].split(",")
                        self.assertNotIn("python", features)

    def test_lowering_capture_edit_keeps_composed_execution_check(self):
        steps = build_plan((
            "rust/lowering/src/lowering/project/fixtures/eldrazi_confluence_capture.json",
        ))["steps"]
        names = [step.name for step in steps]
        self.assertIn("rust-lowering-lib", names)
        self.assertIn("rust-engine-conformance", names)
        self.assertEqual(1, names.count("rust-engine-conformance"))

    def test_independent_rust_consumers_receive_their_own_checks(self):
        cases = {
            "rust/ai/src/lib.rs": "rust-ai",
            "rust/sim/src/bench.rs": "rust-sim",
            "rust/browser-runtime/src/lib.rs": "rust-browser",
            "rust/game-api/src/http.rs": "rust-game-api",
            "rust/game-api/examples/priority_handoff_benchmark.rs": "rust-game-api",
            "rust/game-api/python-host/src/lib.rs": "rust-python-host",
            "rust/game-api/bench-pyo3/src/lib.rs": "rust-pyo3-benchmark",
            "xtask/architecture.json": "rust-tooling",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                steps = build_plan((path,))["steps"]
                names = [step.name for step in steps]
                self.assertIn("rust-architecture", names)
                self.assertIn(expected, names)
                self.assertEqual(len(names), len(set(names)))

    def test_python_simulator_review_edit_does_not_compile_rust(self):
        steps = build_plan(("rust/sim/review/test_losses.py",))["steps"]
        self.assertFalse(any(step.command[0] == "cargo" for step in steps))

    def test_workspace_manifest_checks_outward_consumers(self):
        for path in ("Cargo.toml", "rust/game-types/src/identity.rs"):
            with self.subTest(path=path):
                names = {step.name for step in build_plan((path,))["steps"]}
                self.assertTrue({"rust-architecture", "rust-game-types", "rust-ai",
                                 "rust-sim", "rust-browser", "rust-game-api",
                                 "rust-python-host", "rust-pyo3-benchmark",
                                 "rust-tooling", "rust-lowering-lib"}.issubset(names))

    def test_native_record_is_not_scheduled_twice_with_game_api_suite(self):
        names = [step.name for step in build_plan(("rust/game-api/src/native_record.rs",))["steps"]]
        self.assertIn("rust-game-api", names)
        self.assertNotIn("rust-native-record", names)

    def test_native_build_receipt_consumers_select_cache_regressions(self):
        for path in (
            "rust/migration/build_native.py",
            "rust/migration/test_build_native.py",
            ".agents/skills/native-migration/scripts/prepare_game_profiles.py",
            "scripts/ci_native.py",
        ):
            with self.subTest(path=path):
                names = [step.name for step in build_plan((path,))["steps"]]
                self.assertIn("rust-build-tooling", names)

    def test_native_worker_stack_default_preserves_explicit_override(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import os
        from unittest.mock import patch
        from scripts import quick_gate

        for supplied, expected in (({}, "16777216"), ({"RUST_MIN_STACK": "33554432"}, "33554432")):
            with self.subTest(supplied=supplied), tempfile.TemporaryDirectory() as raw:
                command = ("cargo", "test", "-p", "np-rules-native", "--lib")
                plan = {"database": str(Path(raw) / "test.db"), "test_modules": (),
                        "steps": (quick_gate.QuickStep("rust-native-game", command),)}
                with (patch.dict(os.environ, supplied, clear=True),
                      patch.object(quick_gate.subprocess, "run",
                                   return_value=subprocess.CompletedProcess(command, 0)) as run,
                      redirect_stdout(StringIO())):
                    self.assertEqual(0, quick_gate._run(plan))
                self.assertEqual(expected, run.call_args.kwargs["env"]["RUST_MIN_STACK"])


if __name__ == "__main__":
    unittest.main()
