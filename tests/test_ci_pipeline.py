from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.common import ROOT
from scripts.ci_metrics import (
    build_metrics,
    load_python_reports,
    load_windows_reports,
    markdown,
)
from scripts.ci_plan import (
    _write_github_output,
    browser_matrix,
    ci_concurrency_budget,
    python_matrix,
    recovery_impact_plan,
    selected_test_plan,
    workflow_job_ids,
)
from scripts.change_impact import classify_changes, load_impact_policy
from scripts.ci_risk_sentinel import requires_high_risk_gate
from scripts.main_broad_ci import MAIN_BROAD_PLATFORMS, main_broad_concurrency_budget, main_broad_python_matrix
from scripts.main_health import MainHealthError, verify_main_health
from scripts.nightly_ci import nightly_concurrency_budget, nightly_python_matrix
from scripts.shard_result_validation import suite_expectation
from scripts.shard_result_validation import (
    ShardResultError,
    validate_result_document,
)
from scripts.test_shards import (
    functional_shards,
    load_manifest,
    primary_matrix,
    suite_modules,
)
from scripts import verify_ci_needs
from scripts.verify_ci_needs import failed_dependencies
from scripts.verify_windows_ci import (
    WindowsCertificationError,
    expected_suites,
    validate_dependencies,
    validate_results,
)
from scripts.verify_nightly_ci import (
    NightlyCertificationError,
    validate_dependencies as validate_nightly_dependencies,
    validate_results as validate_nightly_results,
)
from scripts.verify_main_broad_ci import (
    validate_dependencies as validate_main_broad_dependencies,
    validate_reused_dependencies as validate_main_broad_reused_dependencies,
)


class CiPipelineTests(unittest.TestCase):
    def test_wheel_verifier_starts_before_quorune_is_installed(self):
        program = """
import builtins
import runpy
import sys

original_import = builtins.__import__
def guard(name, *args, **kwargs):
    if name == 'quorune' or name.startswith('quorune.'):
        raise AssertionError('Wheel verifier imported Quorune before its clean installation')
    return original_import(name, *args, **kwargs)
builtins.__import__ = guard
path = sys.argv[1]
sys.argv = [path, '--help']
runpy.run_path(path, run_name='__main__')
"""
        result = subprocess.run(
            [sys.executable, "-I", "-c", program, str(ROOT / "scripts/verify_wheel.py")],
            cwd=ROOT, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("--dist", result.stdout)

    def test_selected_matrices_follow_configured_shard_order_instead_of_mapping_order(self):
        from unittest.mock import patch
        manifest = load_manifest()
        expected = list(reversed([name for name in manifest['execution_order'] if name != 'generated-validation']))
        reordered = {**manifest, 'execution_order': ['generated-validation', *expected]}
        for path in ('.github/workflows/ci.yml', 'quorune/compiler/program_generation.py'):
            with self.subTest(path=path), patch('scripts.ci_plan.load_manifest', return_value=reordered):
                rows = selected_test_plan(classify_changes([path]))['python_matrix']['include']
                selected = {row['shard'] for row in rows}
                self.assertGreater(len(selected), 1)
                self.assertNotIn('generated-validation', selected)
                self.assertEqual([name for name in expected if name in selected], [row['shard'] for row in rows])

    def test_quick_gate_isolates_only_the_compile_step_bytecode_cache(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import os
        from types import SimpleNamespace
        from unittest.mock import patch

        from scripts import quick_gate

        compile_command = (quick_gate._python(), "-m", "compileall", "-q", "quorune")
        sentinel_command = (quick_gate._python(), "-V")
        observed = []

        def run(command, *, cwd, env):
            prefix = env.get("PYTHONPYCACHEPREFIX")
            observed.append((command, prefix))
            if command == compile_command:
                self.assertTrue(Path(prefix).is_dir())
            return SimpleNamespace(returncode=0)

        with TemporaryDirectory() as directory:
            plan = {
                "database": str(Path(directory) / "test-ci.sqlite3"),
                "test_modules": (),
                "steps": (
                    quick_gate.QuickStep("compile", compile_command),
                    quick_gate.QuickStep("sentinel", sentinel_command),
                ),
            }
            with patch.dict(os.environ, {"PYTHONPYCACHEPREFIX": ""}), (
                patch.object(quick_gate.subprocess, "run", side_effect=run)
            ), redirect_stdout(StringIO()):
                self.assertEqual(0, quick_gate._run(plan))
                self.assertEqual("", os.environ["PYTHONPYCACHEPREFIX"])

        (compile_call, prefix), (sentinel_call, sentinel_prefix) = observed
        self.assertEqual(compile_command, compile_call)
        self.assertIsNotNone(prefix)
        self.assertTrue(Path(prefix).name.startswith("quorune-gate-bytecode-"))
        self.assertFalse(Path(prefix).exists())
        self.assertEqual((sentinel_command, ""), (sentinel_call, sentinel_prefix))

    def test_pre_corpus_validates_pinned_contracts_without_opening_the_database(self):
        from unittest import mock
        from scripts.quick_gate import build_plan, implicit_text_encoding_lines
        from scripts import update_card_unlock_frontier as frontier
        from quorune.mechanic_contracts import MechanicContractError
        plan = build_plan(('mechanics/contracts/morph.json','quorune/compiler/paired_spell_faces.py',
            'quorune/compiler/cycle_or_discard_bindings.py','quorune/morph.py',
            'quorune/rules/casting/fixed_text_variant_costs.py','quorune/compiler/casting_keyword_nodes.py'), phase='pre-corpus')
        step = next(row for row in plan['steps'] if row.name=='mechanic-contract-source')
        paired = next(row for row in plan['steps'] if row.name=='paired-spell-target-corpus-carrier-contract')
        self.assertIn('test_corpus_assurance_validates_both_source_bound_paid_spell_variants', paired.command)
        combined = next(row for row in plan['steps'] if row.name=='combined-discard-public-action-contract')
        self.assertIn('test_public_action_event_suffixes_remain_fail_closed', combined.command)
        self.assertNotIn('hybrid-face-down-probe-contract', {row.name for row in plan['steps']})
        for step_name, method in (
                ('reviewed-legacy-text-alternative-contract','test_current_reviewed_legacy_alternative_keeps_its_declared_cost_owner'),
                ('casting-dispatch-omission-contract','test_fixed_public_alternative_cost_dependency_and_compiler_mutations_fail_closed')):
            self.assertIn(method, next(row.command for row in plan['steps'] if row.name==step_name))
        from scripts import quick_gate
        with TemporaryDirectory() as directory:
            temporary = Path(directory)
            (temporary / 'coverage').mkdir(parents=True)
            (temporary / 'coverage' / 'rules-dependency-queue.json').write_text('{}', encoding='utf-8')
            with mock.patch.object(quick_gate, 'ROOT', temporary):
                normal_plan = build_plan(('quorune/morph.py',), phase='normal')
        self.assertIn(
            'test_fixed_face_down_lifecycle_probe_is_closed',
            next(row.command for row in normal_plan['steps'] if row.name == 'hybrid-face-down-probe-contract'),
        )
        self.assertEqual((1,), implicit_text_encoding_lines("Path('data.json').read_text()"))
        self.assertEqual((), implicit_text_encoding_lines("Path('data.json').read_text(encoding='utf-8')"))
        self.assertEqual((), implicit_text_encoding_lines("Path('data.json').read_text('utf-8')"))
        self.assertEqual((), implicit_text_encoding_lines("example = 'path.read_text()' # not a data read"))
        self.assertIn('--validate-text-io', next(row.command for row in plan['steps'] if row.name=='explicit-text-encoding'))
        contract = json.loads((ROOT/'mechanics/contracts/morph.json').read_text(encoding='utf-8'))
        with TemporaryDirectory() as directory:
            temporary = Path(directory)
            for relative in ('rules','mechanics/contracts'):
                (temporary/relative).mkdir(parents=True,exist_ok=True)
            (temporary/'rules/manifest.json').write_text(json.dumps({'effective_date':contract['effective_date'],
                'source_sha256':contract['source_sha256']}),encoding='utf-8')
            (temporary/'rules/rule-index.json').write_text(json.dumps({'rules':[{'rule_id':rule}
                for rule in contract['rule_references']]}),encoding='utf-8')
            path = temporary/'mechanics/contracts/morph.json'
            path.write_text(json.dumps(contract),encoding='utf-8')
            with mock.patch.object(frontier,'ROOT',temporary), mock.patch.object(frontier,'CardDatabase',
                    side_effect=AssertionError('Source preflight opened the database')):
                exec(compile(step.command[-1], '<mechanic-source-preflight>', 'exec'), {})
                contract['effective_date']='1900-01-01'
                path.write_text(json.dumps(contract),encoding='utf-8')
                with self.assertRaisesRegex(MechanicContractError, 'effective_date'):
                    exec(compile(step.command[-1], '<mechanic-source-preflight>', 'exec'), {})

    def test_pre_corpus_checks_exploit_target_carrier_before_census(self):
        from scripts.quick_gate import build_plan
        for source in ('quorune/compiler/keyword_event_effect_nodes.py',
                       'quorune/compiler/target_effect_corpus_assurance.py'):
            plan=build_plan((source,),phase='pre-corpus')
            step=next(row for row in plan['steps'] if row.name=='exploit-target-corpus-carrier-contract')
            self.assertIn('test_fixed_keyword_event_effects.py',step.command)
            self.assertIn('test_exploit_target_result_is_accepted_by_corpus_assurance_and_rejects_changed_effect',step.command)

    def test_stale_corpus_fails_plan_before_matrix_without_weakening_final_checks(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        plan = workflow.split("\n  plan:\n", 1)[1].split("\n  python:\n", 1)[0]
        self.assertIn("python scripts/build_test_database.py validate-ci", plan)
        self.assertIn("python scripts/build_test_database.py build-ci --output local/pr-compact-db/test-ci.sqlite3", plan)
        self.assertNotIn("run: python scripts/update_compiler_corpus_coverage.py --check", plan)
        self.assertNotIn("run: python scripts/update_architecture_audit.py --check-source-readiness", plan)
        self.assertIn("uses: ./.github/workflows/generated-artifacts.yml", workflow)
        self.assertIn("Create exact-head certification receipt", workflow)
        self.assertIn("run: python scripts/verify_ci_needs.py", workflow)
        self.assertIn("python scripts/pr_evidence.py", plan)
        self.assertIn("--format markdown", plan)
        self.assertNotIn("--require-support-delivery", workflow)

    @staticmethod
    def _windows_result(suite: str, *, tests_run: int = 3) -> dict:
        modules, exact_count, fingerprint = suite_expectation(suite)
        count = 0 if tests_run == 0 else exact_count
        backend = "unittest" if suite == "generated-validation" else "pytest-xdist"
        return {
            "schema_version": 3,
            "type": (
                "unittest-shard-result"
                if backend == "unittest"
                else "pytest-xdist-shard-result"
            ),
            "platform": "windows",
            "suite": suite,
            "modules": list(modules),
            "configured_test_count": count,
            "tests_run": count,
            "duration_seconds": 25.0,
            "successful": True,
            "failures": 0,
            "errors": 0,
            "skipped": 0,
            "expected_failures": 0,
            "unexpected_successes": 0,
            "failed_test_ids": [],
            "error_test_ids": [],
            "backend": backend,
            "workers": 1 if backend == "unittest" else 4,
            "distribution": "sequential" if backend == "unittest" else "loadfile",
            "collection_fingerprint_algorithm": "canonical-unittest-ids-sha256-v1",
            "collection_fingerprint": fingerprint,
            "collection_parity": "authoritative" if backend == "unittest" else "enforced",
            "module_timings": (
                []
                if backend == "unittest"
                else [
                    {"module": module, "worker_elapsed_seconds": 0.1}
                    for module in modules
                ]
            ),
        }

    @staticmethod
    def _python_result(suite: str, *, tests_run: int = 3) -> dict:
        modules, exact_count, fingerprint = suite_expectation(suite)
        return {
            "schema_version": 3,
            "type": "pytest-xdist-shard-result",
            "platform": "ubuntu",
            "suite": suite,
            "modules": list(modules),
            "configured_test_count": exact_count,
            "tests_run": exact_count,
            "duration_seconds": 12.5,
            "successful": True,
            "failures": 0,
            "errors": 0,
            "skipped": 0,
            "expected_failures": 0,
            "unexpected_successes": 0,
            "failed_test_ids": [],
            "error_test_ids": [],
            "backend": "pytest-xdist",
            "workers": 4,
            "distribution": "loadfile",
            "collection_fingerprint_algorithm": "canonical-unittest-ids-sha256-v1",
            "collection_fingerprint": fingerprint,
            "collection_parity": "enforced",
            "module_timings": [
                {
                    "module": module,
                    "worker_elapsed_seconds": 10.0 / len(modules),
                }
                for module in modules
            ],
        }

    def test_browser_matrix_uses_one_smoke_or_three_isolated_measured_groups(self):
        smoke = browser_matrix(False)["include"]
        full = browser_matrix(True)["include"]
        self.assertEqual(1, len(smoke))
        self.assertEqual("smoke", smoke[0]["group"])
        self.assertEqual(3, len(full))
        self.assertEqual(
            {"lifecycle", "rules", "soak"},
            {row["group"] for row in full},
        )
        self.assertEqual(3, len({row["server_port"] for row in full}))
        self.assertEqual(3, len({row["web_port"] for row in full}))
        self.assertEqual(3, len({row["grep"] for row in full}))

    def test_pr_matrix_preserves_public_recovery_headroom(self):
        expected = {
            False: (12, 1, 1, 15, 5),
            True: (12, 1, 3, 17, 3),
        }
        for browser_full, values in expected.items():
            budget = ci_concurrency_budget(browser_full=browser_full)
            observed = (
                budget["python_max_parallel"],
                budget["windows_max_parallel"],
                budget["browser_max_parallel"],
                budget["peak_jobs"],
                budget["headroom"],
            )
            self.assertEqual(values, observed)
            self.assertEqual(20, budget["public_job_limit"])
            self.assertEqual(1, budget["target_headroom"])
        no_windows_package = ci_concurrency_budget(
            browser_full=True, python_job_count=13, windows_package_required=False,
        )
        self.assertEqual(13, no_windows_package["python_max_parallel"])
        self.assertEqual(3, no_windows_package["fixed_parallel_jobs"])
        self.assertEqual(18, no_windows_package["peak_jobs"])
        self.assertEqual(
            [
                shard
                for shard in load_manifest()["execution_order"]
                if shard != "generated-validation"
            ],
            [row["shard"] for row in python_matrix()["include"]],
        )
        self.assertIn("python", workflow_job_ids())
        with TemporaryDirectory() as raw:
            changed = Path(raw) / "ci.yml"
            changed.write_text("jobs:\n  unbudgeted_job:\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "budget review"):
                workflow_job_ids(changed)

    def test_nightly_and_main_broad_derive_budgets_from_yaml_and_fail_closed(self):
        from scripts.main_broad_ci import main_broad_concurrency_budget
        from scripts.nightly_ci import nightly_concurrency_budget

        nightly_budget = nightly_concurrency_budget()
        self.assertEqual(20, nightly_budget["public_job_limit"])
        self.assertGreaterEqual(nightly_budget["headroom"], 2)
        self.assertEqual(
            nightly_budget["peak_jobs"],
            nightly_budget["python_max_parallel"] + nightly_budget["other_parallel_jobs"],
        )
        broad_budget = main_broad_concurrency_budget()
        self.assertGreaterEqual(broad_budget["headroom"], 2)
        self.assertEqual(
            broad_budget["peak_jobs"],
            broad_budget["python_max_parallel"] + broad_budget["fixed_parallel_jobs"],
        )
        with TemporaryDirectory() as raw:
            overflow_nightly = Path(raw) / "nightly.yml"
            overflow_nightly.write_text(
                "name: Overflow\njobs:\n  plan:\n    runs-on: ubuntu-latest\n"
                + "".join(f"  extra_{i}:\n    runs-on: ubuntu-latest\n" for i in range(11)),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "concurrency budget"):
                nightly_concurrency_budget(workflow_path=overflow_nightly)
            overflow_broad = Path(raw) / "main-broad.yml"
            overflow_broad.write_text(
                "name: Overflow\njobs:\n  plan:\n    runs-on: ubuntu-latest\n"
                + "".join(f"  extra_{i}:\n    runs-on: ubuntu-latest\n" for i in range(8)),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "public runner budget"):
                main_broad_concurrency_budget(workflow_path=overflow_broad)

    def test_risk_plan_selects_owned_modules_and_fails_closed(self):
        ordinary = selected_test_plan(
            classify_changes(["quorune/compiler/prevention_templates.py"])
        )
        high = selected_test_plan(
            classify_changes([".github/workflows/ci.yml"])
        )
        governance = selected_test_plan(
            classify_changes(["docs/development/ci-pipeline.md"])
        )
        manifest = load_manifest()
        all_modules = {
            module
            for modules in manifest["primary_shards"].values()
            for module in modules
        }
        policy, _ = load_impact_policy()
        all_suites = set(manifest["primary_shards"]) | set(manifest["overlay_suites"])
        for group in ("path_rules", "symbol_rules"):
            for rule in policy[group]:
                with self.subTest(group=group, rule=rule["id"]):
                    self.assertEqual([], sorted(set(rule.get("test_modules", ())) - all_modules))
                    self.assertEqual([], sorted(set(rule.get("test_suites", ())) - all_suites))
        self.assertLess(set(ordinary["selected_test_modules"]), all_modules)
        self.assertIn(
            "test_card_program_trust", ordinary["selected_test_modules"]
        )
        self.assertEqual(all_modules, set(high["selected_test_modules"]))
        for path in (
            "quorune/semantic_runtime/values.py",
            "quorune/semantic_runtime/direct_target_fields.py",
            "quorune/selection/target_query.py",
        ):
            with self.subTest(resolution_authority=path):
                plan = selected_test_plan(classify_changes([path]))
                self.assertEqual(all_modules, set(plan["selected_test_modules"]))
        self.assertEqual([], governance["python_matrix"]["include"])
        self.assertEqual(
            ("test_documentation_policy", "test_worktree_bootstrap"),
            governance["generated_test_modules"],
        )

    def test_verified_recovery_runs_only_the_exact_failed_test_module(self):
        path = "tests/test_rules_primitives.py"
        recovery = recovery_impact_plan(
            classify_changes((path,)),
            {
                "schema_version": 2,
                "main_run_id": 42,
                "main_head_sha": "a" * 40,
                "failed_jobs": [
                    {
                        "id": 700,
                        "kind": "python",
                        "name": "Main / Broad / Python / ubuntu / functional-04",
                        "suite": "functional-04",
                    }
                ],
                "failed_test_ids": [
                    "tests.test_rules_primitives.Case.test_fixture"
                ],
                "test_modules": ["test_rules_primitives"],
                "browser_test_files": [],
                "browser_focus_patterns": [],
                "changed_files": [path],
                "generated_owners": [],
                "generated_outputs": [],
            },
        )
        plan = selected_test_plan(recovery)
        self.assertEqual("recovery_source", recovery.risk_class)
        self.assertEqual(
            ("test_rules_primitives",), plan["selected_test_modules"]
        )

    def test_verified_browser_recovery_selects_only_the_failed_title(self):
        path = "web/tests/four-player.spec.ts"
        pattern = "^@browser-soak exact failed journey$"
        recovery = recovery_impact_plan(
            classify_changes((path,)),
            {
                "schema_version": 2,
                "main_run_id": 42,
                "main_head_sha": "a" * 40,
                "failed_jobs": [
                    {
                        "id": 800,
                        "kind": "browser",
                        "name": "Main / Broad / Browser / soak",
                        "group": "soak",
                    }
                ],
                "failed_test_ids": [f"{path}::exact failed journey"],
                "test_modules": [],
                "browser_test_files": [path],
                "browser_focus_patterns": [pattern],
                "changed_files": [path],
                "generated_owners": [],
                "generated_outputs": [],
            },
        )
        plan = selected_test_plan(recovery)
        self.assertEqual("recovery_source", recovery.risk_class)
        self.assertEqual((), plan["selected_test_modules"])
        self.assertEqual((pattern,), recovery.browser_focus_patterns)
        output_plan = recovery.to_dict()
        output_plan.update(plan)
        with TemporaryDirectory() as raw:
            output = Path(raw) / "github-output.txt"
            _write_github_output(output, output_plan)
            values = dict(
                line.split("=", 1)
                for line in output.read_text(encoding="utf-8").splitlines()
            )
        self.assertEqual("true", values["browser_required"])
        self.assertEqual("false", values["python_required"])
        self.assertEqual(
            ["browser", "generated", "plan"],
            json.loads(values["required_jobs"]),
        )
        self.assertEqual(pattern, values["browser_focus_grep"])

    def test_independent_sentinel_and_main_red_gate_fail_closed(self):
        self.assertTrue(
            requires_high_risk_gate(("scripts/ci_plan.py",))
        )
        self.assertTrue(
            requires_high_risk_gate(
                ("tests/test_removed.py",),
                removed_paths=("tests/test_removed.py",),
            )
        )
        red = {
            "workflow_runs": [
                {
                    "id": 42,
                    "path": ".github/workflows/main-broad.yml",
                    "event": "push",
                    "status": "completed",
                    "conclusion": "failure",
                }
            ]
        }
        with self.assertRaises(MainHealthError):
            verify_main_health(red, allow_recovery=False)
        self.assertEqual(
            "red-recovery-requested",
            verify_main_health(red, allow_recovery=True)["state"],
        )
        self.assertEqual(2, main_broad_concurrency_budget()["headroom"])

    def test_generated_owner_restore_action_alone_selects_high_risk_and_cloud_evidence(self):
        action = ".github/actions/restore-generated-owner/action.yml"
        plan = classify_changes((action,))
        self.assertEqual("high_risk_source", plan.risk_class)
        self.assertEqual((f"path:{action}:merge-authority-sources",), plan.risk_reasons)
        self.assertEqual(
            (f"selection-authority:{action}",), requires_high_risk_gate((action,))
        )
        self.assertIn("cloud-generated-owner-schedule-completeness", plan.matched_rule_ids)
        self.assertLessEqual(
            {"test_ci_pipeline", "test_generated_artifacts", "test_generated_owner_cache"},
            set(plan.test_modules),
        )

    def test_main_red_workflow_proves_browser_artifacts_or_forces_high_risk(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'main-broad-browser-*-${MTG_MAIN_RUN_ID}',
            workflow,
        )
        self.assertIn(
            "steps.main_state.outputs.force_high_risk == 'true'",
            workflow,
        )
        self.assertIn(
            "steps.main_state.outputs.main_state == 'red-recovery-requested'",
            workflow,
        )

    def test_main_broad_certification_rejects_any_missing_or_failed_family(self):
        valid = {
            name: {"result": "success"}
            for name in ("browser", "governance", "package", "plan", "python")
        }
        validate_main_broad_dependencies(valid)
        for name in tuple(valid):
            changed = {key: dict(value) for key, value in valid.items()}
            changed[name]["result"] = "skipped"
            with self.subTest(name=name):
                with self.assertRaises(NightlyCertificationError):
                    validate_main_broad_dependencies(changed)
        reused = {
            "plan": {"result": "success"},
            **{
                name: {"result": "skipped"}
                for name in ("browser", "governance", "package", "python")
            },
        }
        validate_main_broad_reused_dependencies(reused)
        reused["browser"]["result"] = "success"
        with self.assertRaisesRegex(
            NightlyCertificationError, "unexpectedly executed"
        ):
            validate_main_broad_reused_dependencies(reused)

    def test_nightly_matrix_is_slow_first_cross_platform_and_budgeted(self):
        manifest = load_manifest()
        rows = nightly_python_matrix()["include"]
        self.assertEqual(2 * len(manifest["execution_order"]), len(rows))
        self.assertEqual(
            [
                (platform, shard)
                for shard in manifest["execution_order"]
                for platform in ("ubuntu", "windows")
            ],
            [(row["platform"], row["shard"]) for row in rows],
        )
        budget = nightly_concurrency_budget()
        self.assertEqual(9, budget["python_max_parallel"])
        self.assertEqual(18, budget["peak_jobs"])
        self.assertEqual(2, budget["headroom"])

    def test_certification_fails_for_any_non_success_dependency(self):
        self.assertEqual(
            ("browser", "windows"),
            failed_dependencies(
                {
                    "python": {"result": "success"},
                    "browser": {"result": "failure"},
                    "windows": {"result": "cancelled"},
                }
            ),
        )
        self.assertEqual((), failed_dependencies({"python": {"result": "success"}}))

    @staticmethod
    def _ci_job(job_id, name, step, *, attempt=2, head="a" * 40, conclusion="failure"):
        return {
            "id": job_id, "name": name, "run_id": 456, "run_attempt": attempt,
            "head_sha": head, "status": "completed", "conclusion": conclusion,
            "steps": [step],
        }

    def test_certification_summary_links_leaf_jobs_and_explains_window_rollup(self):
        run = verify_ci_needs.RunAttempt("example/repo", 456, 2, "a" * 40)
        fail = {"name": "Run unit tests", "conclusion": "failure"}
        jobs = [
            self._ci_job(1, "PR / Python / functional-02", fail),
            self._ci_job(2, "PR / Windows / functional-03", fail),
            self._ci_job(3, "PR / Windows Certification", {
                "name": "Certify Windows mode, partition, results, and package", "conclusion": "failure",
            }),
            self._ci_job(4, "PR / Certification", fail),
            self._ci_job(5, "PR / Browser / previous attempt", fail, attempt=1),
            self._ci_job(6, "PR / Browser / different head", fail, head="b" * 40),
            self._ci_job(7, "PR / Browser / rules", {
                "name": "Run | browser\njourneys", "status": "in_progress", "conclusion": None,
            }, conclusion="cancelled"),
            self._ci_job(8, "PR / Package", fail),
        ]
        expected = ("browser", "python", "windows_certification")
        summary, count = verify_ci_needs._summary(
            {gate: {"result": "failure"} for gate in expected}, expected, run, jobs, None,
        )
        self.assertEqual(3, count)
        self.assertIn("[PR / Python / functional-02](https://github.com/example/repo/actions/runs/456/job/1)", summary)
        self.assertIn("[PR / Windows / functional-03](https://github.com/example/repo/actions/runs/456/job/2)", summary)
        self.assertIn("Run &#124; browser journeys (interrupted)", summary)
        self.assertIn("Windows Certification also reported an unsuccessful roll-up", summary)
        self.assertNotIn("/job/3", summary)
        self.assertNotIn("[PR / Certification]", summary)
        self.assertNotIn("previous attempt", summary)
        self.assertNotIn("different head", summary)
        self.assertNotIn("[PR / Package]", summary)

    def test_certification_summary_keeps_an_independent_windows_failure(self):
        run = verify_ci_needs.RunAttempt("example/repo", 456, 2, "a" * 40)
        jobs = [
            self._ci_job(1, "PR / Windows / functional-01", {"name": "Run Windows shard", "conclusion": "failure"}),
            self._ci_job(2, "PR / Windows Certification", {"name": "Download results", "conclusion": "failure"}),
        ]
        for candidate_jobs in (jobs, jobs[1:]):
            with self.subTest(upstream_count=len(candidate_jobs)):
                summary, count = verify_ci_needs._summary(
                    {"windows_certification": {"result": "failure"}},
                    ("windows_certification",), run, candidate_jobs, None,
                )
                self.assertEqual(len(candidate_jobs), count)
                self.assertIn("[PR / Windows Certification](https://github.com/example/repo/actions/runs/456/job/2)", summary)
                self.assertIn("Download results", summary)
                self.assertNotIn("unsuccessful roll-up", summary)

    def test_certification_gate_keeps_verdict_when_diagnostic_lookup_fails(self):
        with TemporaryDirectory() as folder:
            summary_path = Path(folder) / "summary.md"
            env = {
                "CI_REQUIRED_JOBS_JSON": '["plan", "python"]',
                "CI_NEEDS_JSON": '{"plan":{"result":"success"},"python":{"result":"failure"}}',
                "CI_CERTIFICATION_REPORT_TOKEN": "permission-test-marker",
                "GITHUB_REPOSITORY": "example/repo", "GITHUB_RUN_ID": "456", "GITHUB_RUN_ATTEMPT": "2",
                "CI_CERTIFICATION_HEAD_SHA": "a" * 40, "GITHUB_STEP_SUMMARY": str(summary_path),
            }
            with patch.object(verify_ci_needs.os, "environ", env), patch.object(
                verify_ci_needs, "_attempt_jobs", side_effect=OSError("lookup unavailable"),
            ) as fetch, redirect_stdout(StringIO()) as output:
                self.assertEqual(1, verify_ci_needs.main())
                fetch.assert_called_once()
            self.assertNotIn("permission-test-marker", output.getvalue())
            self.assertIn("PR certification blocked", output.getvalue())
            summary = summary_path.read_text(encoding="utf-8")
            self.assertIn("python · failure", summary)
            self.assertIn("Individual job details were unavailable", summary)
            self.assertIn("/actions/runs/456/attempts/2", summary)

            env["CI_NEEDS_JSON"] = '{"plan":{"result":"success"},"python":{"result":"success"}}'
            with patch.object(verify_ci_needs.os, "environ", env), patch.object(
                verify_ci_needs, "_attempt_jobs",
            ) as fetch, redirect_stdout(StringIO()):
                self.assertEqual(0, verify_ci_needs.main())
                fetch.assert_not_called()
            self.assertEqual(summary, summary_path.read_text(encoding="utf-8"))

    def test_failed_plan_gets_a_job_link_without_required_job_output(self):
        with TemporaryDirectory() as folder:
            summary_path = Path(folder) / "summary.md"
            env = {
                "CI_NEEDS_JSON": '{"plan":{"result":"failure"},"python":{"result":"skipped"}}',
                "CI_CERTIFICATION_REPORT_TOKEN": "permission-test-marker",
                "GITHUB_REPOSITORY": "example/repo", "GITHUB_RUN_ID": "456", "GITHUB_RUN_ATTEMPT": "2",
                "CI_CERTIFICATION_HEAD_SHA": "a" * 40, "GITHUB_STEP_SUMMARY": str(summary_path),
            }
            job = self._ci_job(5, "PR / Plan", {"name": "Require current compiler corpus", "conclusion": "failure"})
            with patch.object(verify_ci_needs.os, "environ", env), patch.object(
                verify_ci_needs, "_attempt_jobs", return_value=[job],
            ), redirect_stdout(StringIO()):
                self.assertEqual(1, verify_ci_needs.main())
            summary = summary_path.read_text(encoding="utf-8")
            self.assertIn("The plan did not supply CI_REQUIRED_JOBS_JSON.", summary)
            self.assertIn("[PR / Plan](https://github.com/example/repo/actions/runs/456/job/5)", summary)
            self.assertIn("Require current compiler corpus", summary)
            self.assertNotIn("python · skipped", summary)

    def test_certification_metadata_fetch_is_bounded_to_the_exact_attempt(self):
        run = verify_ci_needs.RunAttempt("example/repo", 456, 2, "a" * 40)
        payload = {"total_count": 1, "jobs": [{"id": 5}]}
        with patch.object(verify_ci_needs, "HTTPSConnection") as https:
            connection = https.return_value
            connection.getresponse.return_value.status = 200
            connection.getresponse.return_value.read.return_value = json.dumps(payload).encode()
            self.assertEqual(payload["jobs"], verify_ci_needs._attempt_jobs(run, "permission-test-marker"))
            https.assert_called_once_with("api.github.com", timeout=4)
            request = connection.request.call_args
            self.assertEqual(("GET", "/repos/example/repo/actions/runs/456/attempts/2/jobs?per_page=100&page=1"), request.args)
            self.assertEqual("Bearer permission-test-marker", request.kwargs["headers"]["Authorization"])
            connection.close.assert_called_once()

        with patch.object(verify_ci_needs, "HTTPSConnection") as https:
            connection = https.return_value
            connection.getresponse.return_value.status = 302
            with self.assertRaisesRegex(ValueError, "unavailable"):
                verify_ci_needs._attempt_jobs(run, "permission-test-marker")
            connection.request.assert_called_once()
            connection.close.assert_called_once()

    def test_pr_certification_diagnostic_token_stays_on_the_required_gate_step(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        step = workflow.split("- name: Require every PR gate", 1)[1].split("- name: Create exact-head certification receipt", 1)[0]
        token_setting = "CI_CERTIFICATION_REPORT_TOKEN: " + "$" + "{{ github.token }}"
        self.assertEqual(1, workflow.count(token_setting))
        self.assertIn(token_setting, step)
        results = {
            "generated" if name == "artifact_verification" else name
            for name in re.findall(r'needs\.([a-z_]+)\.result', step)
        }
        self.assertEqual(verify_ci_needs.KNOWN_DEPENDENCIES, results)

    def test_windows_certification_requires_exact_mode_dependencies(self):
        focused = {
            "plan": {"result": "success"},
            "windows_compatibility": {"result": "success"},
            "windows_package": {"result": "success"},
        }
        validate_dependencies(focused, full=False, package_required=True)
        with self.assertRaises(WindowsCertificationError):
            validate_dependencies(focused, full=False, package_required=False)
        validate_dependencies(
            {
                "plan": {"result": "success"},
                "windows_compatibility": {"result": "success"},
                "windows_full": {"result": "skipped"},
                "windows_package": {"result": "skipped"},
            },
            full=False,
        )
        validate_dependencies(
            {
                "plan": {"result": "success"},
                "windows_compatibility": {"result": "skipped"},
                "windows_full": {"result": "success"},
                "windows_package": {"result": "success"},
            },
            full=True,
        )
        with self.assertRaises(WindowsCertificationError):
            validate_dependencies(
                {
                    "plan": {"result": "success"},
                    "windows_compatibility": {"result": "skipped"},
                    "windows_full": {"result": "skipped"},
                    "windows_package": {"result": "success"},
                },
                full=True,
            )

    def test_windows_full_results_cover_every_primary_shard_and_are_nonempty(self):
        self.assertEqual(
            tuple(load_manifest()["execution_order"]),
            expected_suites(full=True),
        )
        with TemporaryDirectory() as raw:
            root = Path(raw)
            for suite in expected_suites(full=True):
                path = root / suite / "result.json"
                path.parent.mkdir(parents=True)
                path.write_text(
                    json.dumps(self._windows_result(suite)), encoding="utf-8"
                )
            summary = validate_results(root, full=True)
            self.assertEqual(len(primary_matrix(load_manifest())["include"]), summary["suites"])
            self.assertGreater(summary["tests_run"], 0)

    def test_windows_results_fail_closed_for_missing_or_zero_test_shard(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            result = self._windows_result("windows-compat", tests_run=0)
            (root / "result.json").write_text(json.dumps(result), encoding="utf-8")
            with self.assertRaisesRegex(WindowsCertificationError, "zero tests"):
                validate_results(root, full=False)
        with TemporaryDirectory() as raw:
            with self.assertRaisesRegex(WindowsCertificationError, "missing_results"):
                validate_results(Path(raw), full=False)

    def test_metrics_loaders_consume_only_their_artifact_owners(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            windows = self._windows_result("windows-compat")
            python = self._windows_result("core-domain")
            python["platform"] = "ubuntu"
            generated = self._windows_result("generated-validation")
            generated["platform"] = "ubuntu"
            documents = {
                "windows-results-42/local/windows.json": windows,
                "main-broad-python-ubuntu-42/local/python.json": python,
                "main-broad-python-ubuntu-generated-validation-42/local/"
                "generated.json": generated,
                "main-broad-browser-lifecycle-42/local/"
                "main-broad-lifecycle.json": {
                    "type": "playwright-report",
                },
            }
            for relative, document in documents.items():
                path = root / relative
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(document), encoding="utf-8")

            self.assertEqual([windows], load_windows_reports(root))
            self.assertEqual([python, generated], load_python_reports(root))

            malformed = (
                root / "windows-results-malformed" / "local" / "bad.json"
            )
            malformed.parent.mkdir(parents=True)
            malformed.write_text(
                json.dumps({"type": "playwright-report"}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "unknown type"):
                load_windows_reports(root)

            malformed_python = (
                root
                / "main-broad-python-ubuntu-malformed"
                / "local"
                / "bad.json"
            )
            malformed_python.parent.mkdir(parents=True)
            malformed_python.write_text(
                json.dumps({"type": "playwright-report"}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "unknown type"):
                load_python_reports(root)

    def test_shard_results_bind_exact_collection_backend_and_platform(self):
        valid = self._windows_result("windows-compat")
        validated = validate_result_document(
            valid,
            expected_suite="windows-compat",
            expected_platform="windows",
            expected_backend="pytest-xdist",
        )
        self.assertEqual("windows", validated["platform"])
        for field, value, message in (
            ("tests_run", True, "exact nonnegative integer"),
            ("workers", True, "backend contract"),
            ("duration_seconds", float("nan"), "nonnegative number"),
            ("collection_fingerprint", "0" * 64, "fingerprint"),
            ("platform", "ubuntu", "platform"),
        ):
            malformed = dict(valid)
            malformed[field] = value
            with self.subTest(field=field):
                with self.assertRaisesRegex(ShardResultError, message):
                    validate_result_document(
                        malformed,
                        expected_suite="windows-compat",
                        expected_platform="windows",
                        expected_backend="pytest-xdist",
                    )
        missing_timing = dict(valid)
        missing_timing["module_timings"] = valid["module_timings"][:-1]
        with self.assertRaisesRegex(ShardResultError, "exact module set"):
            validate_result_document(
                missing_timing,
                expected_suite="windows-compat",
                expected_platform="windows",
                expected_backend="pytest-xdist",
            )

    def test_nightly_certification_requires_every_os_shard_and_dependency(self):
        dependency_names = {
            "plan",
            "python",
            "browser",
            "properties",
            "mutation-and-soak",
            "loop-performance",
            "rules-analysis",
            "corpus",
            "security",
        }
        validate_nightly_dependencies(
            {name: {"result": "success"} for name in dependency_names}
        )
        with self.assertRaisesRegex(NightlyCertificationError, "did not all pass"):
            validate_nightly_dependencies(
                {
                    name: {
                        "result": "failure" if name == "browser" else "success"
                    }
                    for name in dependency_names
                }
            )
        with TemporaryDirectory() as raw:
            root = Path(raw)
            for suite in load_manifest()["execution_order"]:
                for platform in ("ubuntu", "windows"):
                    document = self._windows_result(suite)
                    document["platform"] = platform
                    path = root / platform / suite / "result.json"
                    path.parent.mkdir(parents=True)
                    path.write_text(json.dumps(document), encoding="utf-8")
            summary = validate_nightly_results(root)
            self.assertEqual(2 * len(load_manifest()["execution_order"]), summary["assignments"])
            first_functional = functional_shards(load_manifest())[0]
            (root / "ubuntu" / first_functional / "result.json").unlink()
            with self.assertRaisesRegex(NightlyCertificationError, "incomplete"):
                validate_nightly_results(root)

    def test_generated_path_separates_dispatch_and_tail_from_prerequisites(self):
        prefix = "PR / Generated and architecture / Generated / "

        def observed(name, created, start, end):
            def time(value):
                return "2026-01-01T" + value + "Z" if value else None

            return {"name": name, "created_at": time(created), "started_at": time(start),
                    "completed_at": time(end), "conclusion": "success", "steps": [
                        {"name": "work", "conclusion": "success",
                         "started_at": time(start), "completed_at": time(end)}]}

        jobs = [
            observed(prefix + "Resolve source", "11:02:30", "11:07:09", "11:24:05"),
            observed(prefix + "Foundations and dungeon", "11:24:06", "12:11:25", "12:20:26"),
            observed(prefix + "Pinned card database", None, "11:55:41", "11:57:06"),
            observed("PR / Python / functional-08", "11:02:30", "11:13:24", "13:06:13"),
            observed(prefix + "Scheduler, verify, and bundle", "13:39:22", "13:39:27", "14:26:22"),
            observed("PR / Certification", "14:26:22", "14:26:29", "14:26:32"),
        ]
        report = build_metrics({"created_at": "2026-01-01T10:57:56Z"}, {"jobs": jobs})
        timings = report["generated_path"]
        by_name = {row["job"]: row for row in timings["jobs"]}
        foundation = by_name["Foundations and dungeon"]
        self.assertEqual(1, foundation["after_resolve_to_creation_seconds"])
        self.assertEqual(2839, foundation["created_to_started_seconds"])
        self.assertEqual(541, foundation["execution_seconds"])
        self.assertEqual(541, foundation["longest_step"]["duration_seconds"])
        self.assertIsNone(by_name["Pinned card database"]["created_to_started_seconds"])
        self.assertEqual(4809, timings["after_last_standalone_test_seconds"])
        self.assertEqual(2, timings["observed_step_concurrency_peak"])
        self.assertIn("2839", markdown(report))
        jobs[3]["completed_at"] = None
        incomplete = build_metrics({}, {"jobs": jobs})["generated_path"]
        self.assertIsNone(incomplete["after_last_standalone_test_seconds"])
        self.assertIsNone(build_metrics({}, {"jobs": [jobs[-1]]})["generated_path"])

    def test_metrics_report_observed_values_without_estimates(self):
        metrics = build_metrics(
            {
                "id": 42,
                "head_sha": "abc",
                "status": "completed",
                "conclusion": "success",
                "created_at": "2026-08-03T12:00:00Z",
            },
            {
                "jobs": [
                    {
                        "name": "PR / Python / core-domain",
                        "conclusion": "success",
                        "started_at": "2026-08-03T12:00:05Z",
                        "completed_at": "2026-08-03T12:02:05Z",
                        "steps": [
                            {
                                "name": "Run shard",
                                "conclusion": "success",
                                "started_at": "2026-08-03T12:00:20Z",
                                "completed_at": "2026-08-03T12:02:00Z",
                            }
                        ],
                    },
                    {
                        "name": "PR / Windows / core-domain",
                        "conclusion": "success",
                        "started_at": "2026-08-03T12:00:10Z",
                        "completed_at": "2026-08-03T12:01:10Z",
                        "steps": [
                            {
                                "name": "Install package and test dependencies",
                                "conclusion": "success",
                                "started_at": "2026-08-03T12:00:10Z",
                                "completed_at": "2026-08-03T12:00:20Z",
                            },
                            {
                                "name": "Run full Windows shard",
                                "conclusion": "success",
                                "started_at": "2026-08-03T12:00:20Z",
                                "completed_at": "2026-08-03T12:01:00Z",
                            },
                        ],
                    },
                    {
                        "name": "PR / Windows / package",
                        "conclusion": "success",
                        "started_at": "2026-08-03T12:00:08Z",
                        "completed_at": "2026-08-03T12:00:48Z",
                        "steps": [
                            {
                                "name": "Build and verify Windows wheel",
                                "conclusion": "success",
                                "started_at": "2026-08-03T12:00:20Z",
                                "completed_at": "2026-08-03T12:00:45Z",
                            }
                        ],
                    },
                    {
                        "name": "PR / Windows / casting-costs-mana",
                        "conclusion": "success",
                        # GitHub may mark a matrix job started while it is still
                        # waiting for the strategy's runner slot.
                        "started_at": "2026-08-03T12:00:11Z",
                        "completed_at": "2026-08-03T12:02:00Z",
                        "steps": [
                            {
                                "name": "Install package and test dependencies",
                                "conclusion": "success",
                                "started_at": "2026-08-03T12:01:00Z",
                                "completed_at": "2026-08-03T12:01:10Z",
                            },
                            {
                                "name": "Run full Windows shard",
                                "conclusion": "success",
                                "started_at": "2026-08-03T12:01:10Z",
                                "completed_at": "2026-08-03T12:01:40Z",
                            },
                        ],
                    },
                ]
            },
            [
                (
                    "rules",
                    {
                        "suites": [
                            {
                                "title": "four-player.spec.ts",
                                "specs": [
                                    {
                                        "title": "rules journey",
                                        "file": "four-player.spec.ts",
                                        "tests": [
                                            {
                                                "annotations": [
                                                    {
                                                        "type": "commander-journey-metrics",
                                                        "description": json.dumps(
                                                            {
                                                                "browser_contexts": 2,
                                                                "accepted_commands": 12,
                                                                "authoritative_revisions": 18,
                                                                "derived_review_seconds": 0.0,
                                                            }
                                                        ),
                                                    }
                                                ],
                                                "results": [
                                                    {
                                                        "status": "failed",
                                                        "duration": 1500,
                                                        "errors": [
                                                            {
                                                                "message": "expect timeout"
                                                            }
                                                        ],
                                                    },
                                                    {
                                                        "status": "passed",
                                                        "duration": 1250,
                                                        "errors": [],
                                                    },
                                                ],
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    },
                )
            ],
            [
                self._windows_result("core-domain"),
                self._windows_result("casting-costs-mana"),
            ],
            [self._python_result("core-domain")],
        )
        self.assertEqual(5.0, metrics["queue_seconds"])
        self.assertEqual(125.0, metrics["critical_path_seconds_observed"])
        self.assertIsNone(metrics["cache_hit_rate"])
        self.assertEqual(100.0, metrics["jobs"][0]["steps"][0]["duration_seconds"])
        journey = metrics["browser_journeys"][0]
        self.assertEqual("rules", journey["group"])
        self.assertEqual(1, journey["retry_count"])
        self.assertEqual("none", journey["failure_classification"])
        self.assertEqual(12, journey["game_metrics"]["accepted_commands"])
        windows = metrics["windows"]
        self.assertEqual(100.0, windows["critical_path_seconds_observed"])
        self.assertEqual(1, windows["max_runner_concurrency_observed"])
        self.assertEqual(25.0, windows["package_duration_seconds"])
        self.assertEqual(
            suite_expectation("casting-costs-mana")[1],
            windows["shards"][0]["test_count"],
        )
        self.assertEqual(10.0, windows["shards"][0]["setup_duration_seconds"])
        python = metrics["python"]
        self.assertEqual(4, python["shards"][0]["workers"])
        self.assertEqual("pytest-xdist", python["shards"][0]["backend"])
        self.assertEqual(12.5, python["shards"][0]["test_duration_seconds"])
        self.assertIn("unavailable", markdown(metrics))
        self.assertIn("rules journey", markdown(metrics))
        self.assertIn("core-domain", markdown(metrics))

    def test_metrics_bind_exact_main_cross_platform_job_names(self):
        run = {
            "id": 43,
            "name": "Main broad regression",
            "head_sha": "def",
            "status": "completed",
            "conclusion": "success",
            "created_at": "2026-08-03T12:00:00Z",
        }
        jobs = {
            "jobs": [
                {
                    "name": "Main / Broad / Python / ubuntu / core-domain",
                    "conclusion": "success",
                    "started_at": "2026-08-03T12:00:05Z",
                    "completed_at": "2026-08-03T12:00:25Z",
                    "steps": [],
                },
                {
                    "name": "Main / Broad / Python / windows / core-domain",
                    "conclusion": "success",
                    "started_at": "2026-08-03T12:00:06Z",
                    "completed_at": "2026-08-03T12:00:30Z",
                    "steps": [],
                },
                {
                    "name": "Main / Broad / Package / windows",
                    "conclusion": "success",
                    "started_at": "2026-08-03T12:00:07Z",
                    "completed_at": "2026-08-03T12:00:27Z",
                    "steps": [
                        {
                            "name": "Build and verify clean wheel",
                            "conclusion": "success",
                            "started_at": "2026-08-03T12:00:10Z",
                            "completed_at": "2026-08-03T12:00:20Z",
                        }
                    ],
                },
            ]
        }
        windows = self._windows_result("core-domain")
        python = self._python_result("core-domain")
        observed = build_metrics(run, jobs, [], [windows], [python])
        self.assertEqual("success", observed["windows"]["shards"][0]["conclusion"])
        self.assertEqual(10.0, observed["windows"]["package_duration_seconds"])
        self.assertEqual("success", observed["python"]["shards"][0]["conclusion"])

    def test_metrics_separate_browser_driver_behavior_and_publication_failures(self):
        run = {
            "id": 44,
            "head_sha": "def",
            "status": "completed",
            "conclusion": "failure",
            "created_at": "2026-08-03T12:00:00Z",
        }
        jobs = {
            "jobs": [
                {
                    "name": "PR / Browser / rules",
                    "conclusion": "failure",
                    "steps": [
                        {
                            "name": "Install headless Chromium",
                            "conclusion": "failure",
                        }
                    ],
                },
                {
                    "name": "PR / Browser / lifecycle",
                    "conclusion": "failure",
                    "steps": [
                        {
                            "name": "Run complete browser journeys",
                            "conclusion": "failure",
                        }
                    ],
                },
                {
                    "name": "PR / Python / functional-01",
                    "conclusion": "failure",
                    "steps": [
                        {
                            "name": "Upload Linux shard result",
                            "conclusion": "failure",
                        }
                    ],
                },
            ]
        }
        metrics = build_metrics(run, jobs)
        classes = {
            row["name"]: row["failure_classification"]
            for row in metrics["jobs"]
        }
        self.assertEqual("browser_driver", classes["PR / Browser / rules"])
        self.assertEqual(
            "browser_behavior", classes["PR / Browser / lifecycle"]
        )
        self.assertEqual(
            "artifact_publication", classes["PR / Python / functional-01"]
        )

    def test_workflows_separate_pr_main_and_nightly_responsibilities(self):
        pr = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        main = (ROOT / ".github/workflows/main-smoke.yml").read_text(
            encoding="utf-8"
        )
        nightly = (ROOT / ".github/workflows/nightly.yml").read_text(
            encoding="utf-8"
        )
        broad = (ROOT / ".github/workflows/main-broad.yml").read_text(
            encoding="utf-8"
        )
        metrics = (ROOT / ".github/workflows/ci-metrics.yml").read_text(
            encoding="utf-8"
        )
        metadata = (ROOT / ".github/workflows/pr-metadata.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "cancel-in-progress: true",
            pr,
        )
        self.assertIn("PR / Certification", pr)
        self.assertIn("opened, synchronize, reopened", pr)
        self.assertNotIn("edited", pr.split("jobs:", 1)[0])
        self.assertNotIn("ready_for_review", pr)
        self.assertIn("python scripts/validate_pr_body.py", pr)
        sentinel = pr.split("\n      - id: risk_sentinel\n", 1)[1].split("\n      - ", 1)[0]
        self.assertIn(
            "MTG_BASE_SHA: ${{ github.event.pull_request.base.sha || 'origin/main' }}", sentinel
        )
        self.assertIn(
            'git show "${MTG_BASE_SHA}:scripts/ci_risk_sentinel.py" > scripts/.ci-risk-sentinel-base.py',
            sentinel,
        )
        self.assertIn('python scripts/.ci-risk-sentinel-base.py --base "${MTG_BASE_SHA}"', sentinel)
        self.assertIn("scripts/main_health.py", pr)
        self.assertNotIn("certification_receipt.py can-reuse-pr", pr)
        self.assertIn("types: [edited]", metadata)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", metadata)
        self.assertIn("fetch-depth: 1", metadata)
        self.assertIn('git fetch --no-tags --depth=1 origin "$PR_BASE_SHA"', metadata)
        self.assertIn("certification_receipt.py can-reuse-pr", metadata)
        self.assertIn('--event-action "edited"', metadata)
        self.assertIn('--wait-seconds "0"', metadata)
        self.assertNotIn("PR / Certification", metadata)
        self.assertNotIn("ci_plan.py", metadata)
        self.assertNotIn("test_shards.py", metadata)
        self.assertIn("python scripts/validate_pr_body.py", metadata)
        self.assertNotIn("pip install", metadata)
        self.assertLess(
            pr.index("python -m pip install -e . -r requirements-dev.txt"),
            pr.index("python scripts/validate_pr_body.py"),
        )
        self.assertLess(
            pr.index("python scripts/validate_pr_body.py"),
            pr.index("python scripts/ci_plan.py"),
        )
        self.assertIn(
            "python scripts/build_test_database.py validate-ci", pr
        )
        self.assertLess(
            pr.index("python scripts/build_test_database.py validate-ci"),
            pr.index("\n  python:"),
        )
        self.assertIn("fromJSON(needs.plan.outputs.browser_matrix)", pr)
        self.assertNotIn("outputs.windows_matrix", pr)
        self.assertNotIn("\n  windows_full:", pr)
        self.assertIn("--package-required", pr)
        self.assertIn("needs.plan.outputs.browser_focus_grep", pr)
        self.assertIn("Run focused browser journeys for affected rules", pr)
        self.assertIn('npx playwright test --grep "$MTG_BROWSER_GROUP_GREP"', pr)
        self.assertNotIn("--shard=", pr)
        self.assertNotIn("PR / Metrics", pr)
        self.assertIn("workflow_run:", metrics)
        self.assertIn('workflows: ["PR", "Main broad regression"]', metrics)
        self.assertIn("scripts/ci_metrics.py", metrics)
        self.assertIn("scripts/test_shards.py run-modules", pr)
        self.assertIn("--backend pytest-xdist", pr)
        self.assertIn("--workers 4", pr)
        self.assertIn("python-results-${{ matrix.shard }}", pr)
        self.assertIn(
            "max-parallel: ${{ fromJSON(needs.plan.outputs.python_max_parallel) }}",
            pr,
        )
        plan_section = pr.split("\n  plan:\n", 1)[1].split("\n  python:\n", 1)[0]
        package = pr.split("\n  package:", 1)[1].split("\n  windows_compatibility:", 1)[0]
        windows_compat = pr.split("\n  windows_compatibility:", 1)[1].split("\n  windows_package:", 1)[0]
        artifact_verification = pr.split("\n  artifact_verification:", 1)[1].split("\n  certification:", 1)[0]
        self.assertIn("scripts/build_test_database.py build-ci", plan_section)
        self.assertIn("scripts/build_test_database.py validate-ci", plan_section)
        self.assertIn("uses: ./.github/workflows/generated-artifacts.yml", artifact_verification)
        self.assertIn("needs: plan", artifact_verification)
        self.assertNotIn("\n  generated:\n", pr)
        self.assertIn("python -m pip install -e .", package)
        self.assertIn("needs.plan.outputs.package_full", package)
        self.assertIn(
            "artifact-ids: ${{ needs.plan.outputs.compact_db_artifact_id }}",
            windows_compat,
        )
        self.assertIn("python scripts/test_shards.py run windows-compat", windows_compat)
        self.assertIn("--platform windows", windows_compat)
        self.assertNotIn("matrix:", windows_compat)
        self.assertIn('python scripts/test_shards.py run "${{ matrix.shard }}"', nightly)
        self.assertIn("PR / Windows Certification", pr)
        self.assertIn("windows_certification", pr)
        self.assertIn("branches: [\"main\"]", main)
        self.assertIn("actions: read", main)
        self.assertIn("pull-requests: read", main)
        self.assertIn("certification_receipt.py verify-main", main)
        self.assertIn("validate-ci-dependencies", main)
        self.assertIn("main-integration-smoke", main)
        self.assertNotIn("verify_wheel.py", main)
        self.assertNotIn("npm run build", main)
        self.assertIn("name: Main broad regression", broad)
        self.assertIn("cancel-in-progress: false", broad)
        self.assertIn("python scripts/main_broad_ci.py", broad)
        self.assertIn("can-reuse-main-broad", broad)
        self.assertIn("reuse_main_broad", broad)
        self.assertIn("--reuse-complete", broad)
        self.assertIn("python scripts/verify_main_broad_ci.py", broad)
        self.assertIn("main-broad-${{ github.sha }}", broad)
        self.assertIn("disablePullRequestAutoMerge", broad)
        self.assertIn("pull-requests: write", broad)
        self.assertIn("--backend pytest-xdist", broad)
        self.assertIn("python scripts/verify_wheel.py", broad)
        self.assertIn('npx playwright test --grep "$MTG_BROWSER_GROUP_GREP"', broad)
        self.assertNotIn("test_*.py", main)
        self.assertIn("schedule:", nightly)
        rules = nightly.split("  rules-analysis:", 1)[1].split("  certification:", 1)[0]
        self.assertIn("python -m scripts.nightly_rules", rules)
        non_download_rules = re.sub(
            r"(?s)- id: native_download\n(?:        .*\n)*",
            "",
            rules,
        )
        self.assertNotIn("continue-on-error", non_download_rules)
        self.assertIn("actions/upload-artifact@v4", rules)
        self.assertIn("if: always()", rules)
        self.assertIn("rules-analysis]", nightly.split("  certification:", 1)[1])
        self.assertIn("python scripts/nightly_ci.py", nightly)
        self.assertIn("python scripts/verify_nightly_ci.py", nightly)
        self.assertIn("needs.plan.outputs.python_max_parallel", nightly)
        self.assertIn("--backend pytest-xdist", nightly)
        self.assertIn("MTG_PROPERTY_TRANSITIONS: \"33334\"", nightly)
        self.assertIn("scripts/test_shards.py run", nightly)
        self.assertIn("scripts/build_test_database.py build-ci", nightly)
        self.assertNotIn("unittest discover", nightly)
        combined = "\n".join((pr, main, broad, nightly))
        self.assertNotIn("--fixture tests/fixtures/", combined)
        for line in combined.splitlines():
            if (
                "scripts/build_test_database.py" in line
                and "validate-ci" not in line
            ):
                self.assertIn("build-ci", line)

    def test_optional_reports_cannot_fail_authority_but_required_receipts_do(self):
        pr = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        broad = (ROOT / ".github/workflows/main-broad.yml").read_text(
            encoding="utf-8"
        )
        python_upload = pr.split("- name: Upload Linux shard result", 1)[1].split(
            "\n\n", 1
        )[0]
        browser_upload = pr.split("- name: Upload browser journey report", 1)[
            1
        ].split("\n\n", 1)[0]
        windows_upload = pr.split("- name: Upload Windows compatibility result", 1)[1].split(
            "\n\n", 1
        )[0]
        receipt_upload = pr.split(
            "- name: Publish exact-head certification receipt", 1
        )[1]
        broad_python = broad.split("- name: Upload exact-SHA shard result", 1)[
            1
        ].split("\n\n", 1)[0]
        broad_browser = broad.split("- name: Upload browser result", 1)[1].split(
            "\n\n", 1
        )[0]
        self.assertIn("continue-on-error: true", python_upload)
        self.assertIn("continue-on-error: true", browser_upload)
        self.assertIn("if-no-files-found: error", windows_upload)
        self.assertNotIn("continue-on-error", windows_upload)
        self.assertIn("if-no-files-found: error", receipt_upload)
        self.assertIn("if-no-files-found: error", broad_python)
        self.assertNotIn("continue-on-error", broad_python)
        self.assertIn("continue-on-error: true", broad_browser)

    def test_pr_windows_keeps_compact_compatibility_and_full_nightly_coverage(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        nightly = (ROOT / ".github/workflows/nightly.yml").read_text(encoding="utf-8")
        plan = workflow.split("\n  plan:\n", 1)[1].split("\n  python:\n", 1)[0]
        windows = workflow.split("\n  windows_compatibility:\n", 1)[1].split("\n  windows_package:\n", 1)[0]
        artifact_verification = workflow.split("\n  artifact_verification:\n", 1)[1].split("\n  certification:", 1)[0]
        self.assertIn("build-ci --output local/pr-compact-db/test-ci.sqlite3", plan)
        self.assertIn("${{ steps.compact_db_artifact.outputs.artifact-id }}", plan)
        self.assertNotIn("\n  windows_full:", workflow)
        certification = workflow.split("\n  windows_certification:\n", 1)[1].split("\n  browser:\n", 1)[0]
        needs = certification.split("needs: [", 1)[1].split("]", 1)[0].split(", ")
        payload = certification.split("CI_WINDOWS_NEEDS_JSON: >-", 1)[1].split("\n        run:", 1)[0]
        self.assertEqual(
            {job: {"result": "${{ needs." + job + ".result }}"} for job in needs},
            json.loads(payload),
        )
        for consumer in (windows, artifact_verification):
            self.assertIn("needs: plan", consumer)
        self.assertIn(
            "artifact-ids: ${{ needs.plan.outputs.compact_db_artifact_id }}",
            windows,
        )
        self.assertNotIn("build-ci", windows)
        self.assertIn("scripts/test_shards.py run windows-compat", windows)
        self.assertIn("17 7 * * *", nightly)
        actual = {row["shard"] for row in nightly_python_matrix()["include"] if row["platform"] == "windows"}
        self.assertEqual(set(load_manifest()["execution_order"]), actual)

    def test_main_broad_covers_ubuntu_and_nightly_covers_full_windows(self):
        suites = set(load_manifest()["execution_order"])
        rows = main_broad_python_matrix()["include"]
        self.assertEqual(suites, {row["shard"] for row in rows})
        self.assertEqual({"ubuntu"}, {row["platform"] for row in rows})
        self.assertEqual({"ubuntu", "windows"}, {row["platform"] for row in nightly_python_matrix()["include"]})
        with TemporaryDirectory() as raw:
            result = Path(raw)
            for suite in suites:
                document = self._windows_result(suite)
                document["platform"] = "ubuntu"
                result.joinpath(suite + ".json").write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(len(suites), validate_nightly_results(result, platforms=MAIN_BROAD_PLATFORMS)["assignments"])
            with self.assertRaises(NightlyCertificationError):
                validate_nightly_results(result)

    def test_main_broad_certifier_installs_collection_dependencies(self):
        workflow = (ROOT / ".github/workflows/main-broad.yml").read_text(
            encoding="utf-8"
        )
        certification = workflow.split("\n  certification:", 1)[1].split(
            "\n  halt_auto_merge:", 1
        )[0]
        install = 'python scripts/ci_native.py install "$RUNNER_TEMP/plan-native"'
        verify = "python scripts/verify_main_broad_ci.py"

        self.assertIn("cache: pip", certification)
        self.assertIn(install, certification)
        self.assertLess(certification.index(install), certification.index(verify))

    def test_production_root_is_required_in_each_complete_browser_lifecycle_job(self):
        for filename in ("ci.yml", "main-broad.yml", "nightly.yml"):
            with self.subTest(workflow=filename):
                workflow = (ROOT / ".github/workflows" / filename).read_text(
                    encoding="utf-8"
                )
                browser = workflow.split("\n  browser:\n", 1)[1]
                browser = re.split(r"\n  [a-z_]+:\n", browser, maxsplit=1)[0]
                first, journey = browser.split("- name: Run production-root browser journey\n")
                journey, last = journey.split("      - name: ", 1)
                condition = "matrix.group == 'lifecycle'"
                if filename == "ci.yml":
                    condition = f"needs.plan.outputs.browser_full == 'true' && {condition}"
                self.assertIn(f"        if: {condition}\n", journey)
                self.assertIn(
                    "        run: npm run e2e:production-root --prefix web\n", journey
                )
                self.assertNotIn("continue-on-error", journey)
                self.assertIn("npm run build --prefix web\n", first)
                if filename == "nightly.yml":
                    self.assertIn(
                        "if: matrix.group == 'lifecycle'\n"
                        "        run: npm run build --prefix web\n", first
                    )
                self.assertIn('npx playwright test --grep "$MTG_BROWSER_GROUP_GREP"', last)
                self.assertIn("local/playwright-production-root-results", last)
                if filename == "ci.yml":
                    self.assertIn("local/playwright-*.json", last)
                else:
                    self.assertIn("local/playwright-production-root.json", last)

    def test_browser_smoke_is_headless_and_never_opens_report(self):
        package = json.loads((ROOT / "web/package.json").read_text(encoding="utf-8"))
        self.assertIn("--grep @smoke", package["scripts"]["e2e:smoke"])
        config = (ROOT / "web/playwright.config.ts").read_text(encoding="utf-8")
        self.assertIn("headless: true", config)
        self.assertIn('open: "never"', config)

    def test_cloud_workflow_produces_every_reusable_owner_in_dependency_order(self):
        from scripts.generated_artifacts import load_manifest
        from scripts.validate_cloud_generation import CLOUD_RUNNER_BUDGET, validate_cloud_schedule

        result = validate_cloud_schedule()
        expected = {spec.id for spec in load_manifest() if spec.reuse_policy == "safe"}
        self.assertTrue(expected <= set(result["owners"]))
        self.assertLessEqual(result["peak_parallel_runners"], CLOUD_RUNNER_BUDGET)

    def test_cloud_workflow_rejects_missing_duplicate_and_unordered_owner_producers(self):
        from scripts.validate_cloud_generation import validate_cloud_schedule

        text = (ROOT / ".github/workflows/generated-artifacts.yml").read_text(encoding="utf-8")
        missing = text.replace(" dungeon-room-programs; do", "; do", 1)
        self.assertNotEqual(text, missing)
        with self.assertRaisesRegex(ValueError, "missing=.*dungeon-room-programs"):
            validate_cloud_schedule(workflow_text=missing)
        mutations = (
            text.replace("capability-evidence rules-derived", "capability-evidence capability-evidence rules-derived", 1),
            text.replace("needs: [plan, database, foundations, corpus]", "needs: [plan, database, foundations]", 1),
            text.replace("dungeon-room-programs; do", "unknown-owner; do", 1),
            text.replace("needs: [plan, foundations, corpus]", "needs: [plan, foundations, corpus, frontier]", 1).replace("needs: [plan, database, foundations, corpus]", "needs: [plan, database, foundations, corpus, platform_status]", 1),
            text.replace("needs: [plan, database, foundations, corpus, frontier]", "needs: [plan, database, foundations, corpus]", 1),
        )
        for changed in mutations:
            self.assertNotEqual(text, changed)
            with self.subTest(workflow=changed), self.assertRaises(ValueError):
                validate_cloud_schedule(workflow_text=changed)

    def test_cloud_owner_schedule_guard_precedes_the_expensive_work(self):
        from scripts.quick_gate import build_plan

        text = (ROOT / ".github/workflows/generated-artifacts.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("--phase pre-corpus"), text.index("\n  database:\n"))
        self.assertLess(text.index("--phase pre-corpus"), text.index("\n  corpus:\n"))
        plan = build_plan([".github/workflows/generated-artifacts.yml"], phase="pre-corpus")
        names = [step.name for step in plan["steps"]]
        self.assertLess(names.index("cloud-owner-schedule"), names.index("generated-owner-plan"))

    def test_cloud_generated_owner_restore_consumers_preserve_producers_and_uploads(self):
        workflow = (ROOT / ".github/workflows/generated-artifacts.yml").read_text(encoding="utf-8")
        job = workflow.split("\n  architecture_and_compact:\n", 1)[1].split("\n  bundle:\n", 1)[0]
        steps = re.split(r"(?m)^      - ", job)[1:]
        action = "uses: ./.github/actions/restore-generated-owner"
        self.assertEqual(2, len(re.findall(rf"(?m)^        {re.escape(action)}$", workflow)))
        restore_indices = [index for index, step in enumerate(steps) if action in step]
        self.assertEqual(2, len(restore_indices))

        owners = (
            ("arch", "architecture-audit"),
            ("compact", "compact-ci-card-dependencies"),
        )
        for (prefix, owner), index in zip(owners, restore_indices, strict=True):
            with self.subTest(owner=owner):
                key, cache = steps[index - 2:index]
                restore, producer, upload = steps[index:index + 3]
                key_outputs = f"steps.{prefix}-key.outputs"
                self.assertTrue(key.startswith(f"id: {prefix}-key\n"))
                self.assertEqual(
                    f"python scripts/cloud_generated_artifacts.py owner-key --owner {owner}",
                    " ".join(key.split("run: >-\n", 1)[1].split()),
                )
                self.assertTrue(cache.startswith(f"id: {prefix}-cache\n"))
                self.assertIn("uses: actions/cache@v4", cache)
                self.assertIn(f"path: ${{{{ {key_outputs}.cache_path }}}}", cache)
                fingerprint = f"{owner}-${{{{ {key_outputs}.owner_fingerprint }}}}"
                self.assertIn(f"key: generated-owner-v2-{fingerprint}", cache)
                self.assertNotIn("restore-keys:", cache)
                self.assertTrue(restore.startswith(f"id: {prefix}-restore\n"))
                for marker in (
                    f"artifact-name: generated-owner-cache-v2-{fingerprint}",
                    f"cache-path: ${{{{ {key_outputs}.cache_path }}}}",
                    f"cache-hit: ${{{{ steps.{prefix}-cache.outputs.cache-hit }}}}",
                    "github-token: ${{ github.token }}",
                ):
                    self.assertIn(marker, restore)
                self.assertNotIn("continue-on-error:", restore + producer)
                self.assertNotIn("\n        if:", restore + producer)
                stage = f"local/cloud-stage/{owner}"
                command = " ".join(producer.replace("\\\n", " ").split())
                self.assertIn(
                    f"python scripts/cloud_generated_artifacts.py run-owner --owner {owner} "
                    f"--stage-dir {stage} "
                    "--affected-owners-json '${{ needs.plan.outputs.affected_owners }}'",
                    command,
                )
                outputs = f"steps.{prefix}-restore.outputs"
                self.assertTrue(upload.startswith(
                    f"if: {outputs}.cache_hit != 'true' && {outputs}.remote_run_id == ''\n"
                ))
                for marker in (
                    "uses: actions/upload-artifact@v4",
                    f"name: ${{{{ {outputs}.artifact_name }}}}",
                    f"path: ${{{{ {outputs}.cache_path }}}}",
                    "if-no-files-found: error",
                    "retention-days: 30",
                ):
                    self.assertIn(marker, upload)

        architecture_producer_index = restore_indices[0] + 1
        architecture_producer = steps[architecture_producer_index]
        self.assertLess(architecture_producer_index, restore_indices[1] - 2)
        self.assertLess(
            architecture_producer.index("--owner architecture-audit"),
            architecture_producer.index("cp -a local/cloud-stage/architecture-audit/. ."),
        )
        bundle_step = steps[restore_indices[1] + 3]
        self.assertTrue(bundle_step.startswith("uses: actions/upload-artifact@v4\n"))
        for marker in (
            "name: cloud-owner-arch-compact-${{ github.run_id }}",
            "local/cloud-stage/architecture-audit",
            "local/cloud-stage/compact-ci-card-dependencies",
            "if-no-files-found: error",
            "retention-days: 7",
        ):
            self.assertIn(marker, bundle_step)

    def test_cloud_generated_owner_restore_action_preserves_remote_transport(self):
        action = (ROOT / ".github/actions/restore-generated-owner/action.yml").read_text(encoding="utf-8")
        outputs, runs = action.split("\noutputs:\n", 1)[1].split("\nruns:\n", 1)
        composite, lookup, download = re.split(r"(?m)^    - ", runs)
        self.assertIn("using: composite", composite)
        for name, value in (
            ("cache_path", "inputs.cache-path"),
            ("artifact_name", "inputs.artifact-name"),
            ("cache_hit", "inputs.cache-hit"),
            ("remote_run_id", "steps.owner-remote.outputs.run_id"),
        ):
            expression = re.escape(f"${{{{ {value} }}}}")
            self.assertRegex(outputs, rf"(?m)^  {name}:\n(?:    [^\n]*\n)*    value: {expression}$")
        lookup_lines = {line.strip() for line in lookup.splitlines()}
        for marker in (
            "id: owner-remote",
            "if: inputs.cache-hit != 'true'",
            "shell: bash",
            "GH_TOKEN: ${{ inputs.github-token }}",
            "ARTIFACT_NAME: ${{ inputs.artifact-name }}",
        ):
            self.assertIn(marker, lookup_lines)
        self.assertEqual(
            [
                'run_id=$(python scripts/find_reusable_workflow_artifact.py --name "$ARTIFACT_NAME")',
                'echo "run_id=$run_id" >> "$GITHUB_OUTPUT"',
            ],
            [line.strip() for line in lookup.split("run: |\n", 1)[1].splitlines() if line.strip()],
        )
        download_lines = {line.strip() for line in download.splitlines()}
        for marker in (
            "if: steps.owner-remote.outputs.run_id != ''",
            "uses: actions/download-artifact@v4",
            "name: ${{ inputs.artifact-name }}",
            "path: ${{ inputs.cache-path }}",
            "github-token: ${{ inputs.github-token }}",
            "run-id: ${{ steps.owner-remote.outputs.run_id }}",
        ):
            self.assertIn(marker, download_lines)
        self.assertNotIn("continue-on-error:", runs)

    def test_cloud_generated_workflow_is_read_only_parallel_and_downloadable(self):
        cloud = (
            ROOT / ".github/workflows/generated-artifacts.yml"
        ).read_text(encoding="utf-8")
        jobs_text = cloud.split("\njobs:\n", 1)[1]
        jobs = set(
            re.findall(
                r"^  ([a-z][a-z0-9_]*):$",
                jobs_text,
                flags=re.MULTILINE,
            )
        )

        self.assertEqual(
            {
                "plan",
                "database",
                "foundations",
                "corpus",
                "frontier",
                "platform_status",
                "measurements",
                "reusable",
                "architecture_and_compact",
                "bundle",
            },
            jobs,
        )
        self.assertIn('branches: ["main"]', cloud)
        self.assertNotIn("  pull_request:", cloud)
        self.assertIn("  workflow_call:", cloud)
        pr = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        child = pr.split("  artifact_verification:", 1)[1].split("  certification:", 1)[0]
        self.assertIn("needs: plan", child)
        self.assertIn("uses: ./.github/workflows/generated-artifacts.yml", child)
        self.assertIn("compact_db_artifact_id: ${{ needs.plan.outputs.compact_db_artifact_id }}", child)
        self.assertIn("generated_test_modules: ${{ needs.plan.outputs.generated_test_modules }}", child)
        bundle = cloud.split("\n  bundle:\n", 1)[1]
        self.assertLess(
            bundle.index("python scripts/finalize_generated.py --assemble"),
            bundle.index("Run generated-validation shard with assembled artifacts"),
        )
        tracked_check = bundle.split(
            "- name: Require committed tracked runtime outputs to stay byte-identical",
            1,
        )[1]
        self.assertNotIn("if: github.event_name == 'push'", tracked_check)
        self.assertIn("tracked_outputs(load_manifest())", tracked_check)
        self.assertIn('git diff --exit-code -- "${tracked[@]}"', tracked_check)
        for workflow_name in ("main-broad.yml", "nightly.yml"):
            text = (ROOT / ".github/workflows" / workflow_name).read_text(encoding="utf-8")
            self.assertIn("actions: read", text.split("\nconcurrency:\n", 1)[0])
            self.assertIn(
                "python scripts/cloud_generated_artifacts.py download-bundle",
                text,
            )
            self.assertIn('--expected-commit "${{ github.sha }}"', text)
            marker = (
                "Run complete generated and governance shard"
                if workflow_name == "main-broad.yml"
                else "Run sequential generated and governance shard"
            )
            self.assertLess(
                text.index("cloud_generated_artifacts.py download-bundle"),
                text.index(marker),
            )
        corpus = cloud.split("\n  corpus:\n", 1)[1].split("\n  frontier:\n", 1)[0]
        self.assertIn("validate_commander_zero_failures", corpus)
        self.assertLess(
            bundle.index("Run generated-validation shard with assembled artifacts"),
            bundle.index("Stage immutable generated-reports bundle"),
        )
        final = pr.split("  certification:", 1)[1]
        self.assertIn("needs.plan.result != 'success'", final)
        self.assertIn("needs.artifact_verification.result != 'success'", final)
        self.assertLess(final.index("Stop certification"), final.index("actions/checkout"))
        self.assertNotIn("ready_for_review", cloud)
        self.assertIn("github.event.pull_request.head.sha", cloud)
        self.assertIn("workflow_dispatch:", cloud)
        self.assertIn("contents: read", cloud)
        self.assertNotIn("contents: write", cloud)
        self.assertNotIn("pull-requests: write", cloud)
        self.assertIn("--from-rules-manifest", cloud)
        self.assertIn("for owner in capability-evidence rules-derived module-classifications ci-escape-report protocol-reference dungeon-room-programs; do", cloud)
        self.assertIn("--owner compiler-corpus-coverage", cloud)
        self.assertIn("--owner work-selection-cohort-measurements", cloud)
        self.assertIn("--owner reusable-pieces", cloud)
        self.assertIn("--owner architecture-audit", cloud)
        self.assertIn("--owner compact-ci-card-dependencies", cloud)
        self.assertIn("--owner rules-scheduler", cloud)
        self.assertIn("actions/download-artifact@v4", cloud)
        self.assertIn("merge-multiple: true", cloud)
        self.assertIn("scripts/finalize_generated.py --assemble", cloud)
        self.assertIn("--phase pre-corpus", cloud)
        self.assertIn("generated-owner-v2-", cloud)
        self.assertIn("find_reusable_workflow_artifact.py", cloud)
        self.assertIn("generated-owner-cache-v2-", cloud)
        self.assertIn("pinned-card-database-v2-", cloud)
        self.assertIn("--affected-owners-json", cloud)
        self.assertIn("--require-owner-receipts", cloud)
        self.assertIn("generated-reports-${{ needs.plan.outputs.source_sha }}", cloud)
        self.assertIn("git diff --exit-code --", cloud)

        def job(name: str, following: str | None) -> str:
            tail = cloud.split(f"\n  {name}:\n", 1)[1]
            if following is None:
                return tail
            return tail.split(f"\n  {following}:\n", 1)[0]

        jobs_in_order = [
            "plan",
            "database",
            "foundations",
            "corpus",
            "frontier",
            "platform_status",
            "measurements",
            "reusable",
            "architecture_and_compact",
            "bundle",
        ]
        sections = {
            name: job(
                name,
                jobs_in_order[index + 1]
                if index + 1 < len(jobs_in_order)
                else None,
            )
            for index, name in enumerate(jobs_in_order)
        }
        for name in (
            "database",
            "foundations",
            "corpus",
            "frontier",
            "platform_status",
            "measurements",
            "reusable",
            "architecture_and_compact",
        ):
            self.assertIn("fetch-depth: 1", sections[name])
            self.assertNotIn("fetch-depth: 0", sections[name])
        for name in ("plan", "bundle"):
            self.assertIn("fetch-depth: 0", sections[name])
            self.assertNotIn("filter:", sections[name])
        self.assertNotIn("cloud-database-", sections["platform_status"])
        self.assertNotIn("platform_status", sections["measurements"].split("runs-on:", 1)[0])
        reusable = sections["measurements"]
        for marker in (
            "id: cohort-key",
            "id: cohort-cache",
            "id: cohort-remote-cache",
            "generated-owner-v2-work-selection-cohort-measurements-",
            "generated-owner-cache-v2-work-selection-cohort-measurements-",
            "steps.cohort-cache.outputs.cache-hit",
            "steps.cohort-remote-cache.outputs.run_id",
        ):
            self.assertIn(marker, reusable)
        self.assertLess(
            reusable.index("id: cohort-key"),
            reusable.index("Generate cohort measurements"),
        )


class NativeReuseTests(unittest.TestCase):
    def test_plan_artifact_binds_exact_binary_and_runner(self):
        from scripts import ci_native as native

        with TemporaryDirectory() as raw, patch.object(native, "identity") as identity:
            folder = Path(raw)
            identity.return_value = {"tree": "source", "soabi": "cp312", "attempt": 1}
            binary = folder / native.EXTENSION
            binary.write_bytes(b"native")
            manifest = folder / "manifest.json"
            manifest.write_text(json.dumps({
                "identity": identity.return_value, "sha256": native.digest(binary)
            }), encoding="utf-8")
            checksum = native.digest(manifest)
            self.assertEqual(native.validate(folder, checksum), native.digest(binary))
            for key in identity.return_value:
                with patch.dict(identity.return_value, {key: "different"}):
                    self.assertIsNone(native.validate(folder, checksum))
            binary.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "binary hash mismatch"):
                native.validate(folder, checksum)
            manifest.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest hash mismatch"):
                native.validate(folder, checksum)

    def test_native_publish_locates_top_level_extension_from_scripts(self):
        from scripts import ci_native as native

        with TemporaryDirectory() as raw:
            root = Path(raw)
            (root / native.EXTENSION).write_bytes(b"fixture")
            original = list(native.sys.path)
            with patch.object(native, "ROOT", root), patch.object(native, "identity", return_value={}), patch.object(
                native, "verify_loaded", side_effect=lambda digest: self.assertEqual(native.sys.path[0], str(root))
            ) as probe, patch.object(os, "environ", {"GITHUB_OUTPUT": str(root / "outputs")}):
                native.publish(root / "artifact")
            probe.assert_called_once()
            self.assertEqual(original, native.sys.path)

    def test_missing_download_rebuilds_and_probes_in_isolation(self):
        from scripts import ci_native as native

        with TemporaryDirectory() as raw, patch.object(os, "environ", {**os.environ,
            "NATIVE_MANIFEST_SHA256": "", "RUNNER_TEMP": raw,
            "GITHUB_ENV": str(Path(raw) / "env"),
        }), patch.object(native.sysconfig, "get_path", return_value=raw), patch.object(
            native, "digest", return_value="local"
        ), patch.object(
            native.subprocess, "run"
        ) as run:
            native.install(Path(raw))
            self.assertEqual((Path(raw) / "quorune-ci.pth").read_text(encoding="utf-8").strip(), str(native.ROOT))
            install, probe, cli = run.call_args_list
            self.assertEqual(cli.args[0][-3:], ["-m", "quorune", "--help"])
            self.assertEqual(install.args[0][-2:], ["-e", "."])
            self.assertIn("-I", probe.args[0])
            self.assertEqual(probe.kwargs["cwd"], raw)
            self.assertIn("QUORUNE_CI_NATIVE_SHA256=local",
                          (Path(raw) / "env").read_text(encoding="utf-8"))

    def test_generation_shares_one_verified_native_build_per_source(self):
        cloud = (ROOT / ".github/workflows/generated-artifacts.yml").read_text(encoding="utf-8")
        plan, others = cloud.split("\n  database:", 1)
        self.assertIn("ci_native.py publish", plan)
        self.assertNotIn("pip install -e", others)
        for job in re.split(r"(?m)^  [a-z_]+:$", "  database:\n" + others)[1:]:
            self.assertIn("uses: ./.github/actions/install-generation", job)
            self.assertIn("needs.plan.outputs.native_artifact_id", job)
            self.assertIn("needs.plan.outputs.native_manifest_sha256", job)

    def test_plan_native_reuse_is_high_risk_only_and_bound_to_plan(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        plan, shards = workflow.split("\n  python:\n", 1)
        shards = shards.split("\n  package:\n", 1)[0]
        producer = plan.split("- id: native_publish", 1)[1]
        self.assertIn("if: steps.impact.outputs.risk_class == 'high_risk_source'", producer)
        self.assertIn("build-ci --output local/pr-compact-db/test-ci.sqlite3", plan)
        self.assertIn("artifact-ids: ${{ needs.plan.outputs.native_artifact_id }}", shards)
        self.assertIn("needs.plan.outputs.native_manifest_sha256", shards)
        self.assertIn("artifact-ids: ${{ needs.plan.outputs.compact_db_artifact_id }}", shards)
        self.assertLess(shards.index("ci_native.py install"), shards.index("Download shared compact card database"))


if __name__ == "__main__":
    unittest.main()
