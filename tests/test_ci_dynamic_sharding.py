from __future__ import annotations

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
from scripts.change_impact import classify_changes
from scripts.ci_plan import (
    GENERATION_PEAK_JOBS,
    PUBLIC_JOB_CONCURRENCY_LIMIT,
    PUBLIC_JOB_RECOVERY_HEADROOM,
    _write_github_output,
    build_dynamic_python_matrix,
    ci_concurrency_budget,
    load_dynamic_module_timings,
    recommended_python_shard_count,
    selected_test_plan,
)
from scripts.test_shards import (
    GENERATED_VALIDATION_SHARD,
    _predicted_worker_loads,
    load_manifest,
)
from scripts.validate_cloud_generation import validate_cloud_schedule


def _synthetic_manifest() -> dict:
    return {
        "schema_version": 2,
        "execution_order": [
            GENERATED_VALIDATION_SHARD,
            "functional-01",
            "functional-02",
            "functional-03",
        ],
        "primary_shards": {
            GENERATED_VALIDATION_SHARD: ["test_generated_only"],
            "functional-01": ["test_alpha", "test_beta", "test_gamma", "test_delta"],
            "functional-02": ["test_epsilon", "test_zeta", "test_eta", "test_theta"],
            "functional-03": ["test_iota", "test_kappa", "test_lambda", "test_mu"],
        },
        "overlay_suites": {},
    }


def _ubuntu_result(modules_and_times: dict[str, float], *, successful: bool = True) -> dict:
    return {
        "schema_version": 3,
        "type": "pytest-xdist-shard-result",
        "platform": "ubuntu",
        "suite": "fixture",
        "modules": sorted(modules_and_times),
        "successful": successful,
        "backend": "pytest-xdist",
        "workers": 4,
        "distribution": "loadfile",
        "module_timings": [
            {"module": module, "worker_elapsed_seconds": seconds}
            for module, seconds in sorted(modules_and_times.items())
        ],
    }


class CiDynamicShardingTests(unittest.TestCase):
    def test_recommended_shard_count_excludes_transient_jobs(self):
        self.assertEqual(
            14,
            recommended_python_shard_count(
                browser_full=True, browser_required=True, windows_required=True
            ),
        )
        self.assertEqual(
            16,
            recommended_python_shard_count(
                browser_full=False, browser_required=True, windows_required=True
            ),
        )
        self.assertEqual(
            PUBLIC_JOB_CONCURRENCY_LIMIT
            - PUBLIC_JOB_RECOVERY_HEADROOM
            - GENERATION_PEAK_JOBS,
            recommended_python_shard_count(
                browser_full=False, browser_required=False, windows_required=False
            ),
        )

    def test_concurrency_budget_uses_sustained_capacity_and_preserves_headroom(self):
        full_14 = ci_concurrency_budget(
            browser_full=True,
            python_job_count=14,
            browser_required=True,
            windows_required=True,
            package_required=True,
            windows_package_required=True,
        )
        self.assertEqual(14, full_14["python_max_parallel"])
        self.assertEqual(5, full_14["sustained_non_python_jobs"])
        self.assertEqual(3, full_14["transient_jobs"])
        self.assertEqual(19, full_14["peak_jobs"])
        self.assertEqual(1, full_14["headroom"])

        full_12 = ci_concurrency_budget(
            browser_full=True,
            python_job_count=12,
            browser_required=True,
            windows_required=True,
            package_required=True,
            windows_package_required=True,
        )
        # Bug fix: previously capped at 11, stranding shard 12 for a full wave.
        self.assertEqual(12, full_12["python_max_parallel"])
        self.assertEqual(17, full_12["peak_jobs"])
        self.assertGreaterEqual(full_12["headroom"], PUBLIC_JOB_RECOVERY_HEADROOM)

        ordinary_16 = ci_concurrency_budget(
            browser_full=False,
            python_job_count=16,
            browser_required=True,
            windows_required=True,
            package_required=True,
            windows_package_required=False,
        )
        self.assertEqual(16, ordinary_16["python_max_parallel"])
        self.assertEqual(3, ordinary_16["sustained_non_python_jobs"])
        self.assertEqual(2, ordinary_16["transient_jobs"])
        self.assertEqual(19, ordinary_16["peak_jobs"])
        self.assertEqual(1, ordinary_16["headroom"])

    def test_load_dynamic_module_timings_accepts_valid_and_falls_back_safely(self):
        with TemporaryDirectory() as raw:
            missing_dir = Path(raw) / "does-not-exist"
            timings, source = load_dynamic_module_timings(missing_dir)
            self.assertEqual({}, timings)
            self.assertEqual("absent", source)

            valid_dir = Path(raw) / "valid"
            valid_dir.mkdir()
            (valid_dir / "functional-01.json").write_text(
                json.dumps(_ubuntu_result({"test_alpha": 12.5, "test_beta": 3.0})),
                encoding="utf-8",
            )
            timings, source = load_dynamic_module_timings(valid_dir)
            self.assertEqual({"test_alpha": 12.5, "test_beta": 3.0}, timings)
            self.assertTrue(source.startswith("observed:"))

            failed_dir = Path(raw) / "failed"
            failed_dir.mkdir()
            (failed_dir / "functional-01.json").write_text(
                json.dumps(_ubuntu_result({"test_alpha": 12.5}, successful=False)),
                encoding="utf-8",
            )
            timings, source = load_dynamic_module_timings(failed_dir)
            self.assertEqual({}, timings)
            self.assertTrue(source.startswith("fallback:"))

    def test_dynamic_matrix_balances_skewed_timings_and_orders_slowest_first(self):
        manifest = _synthetic_manifest()
        selected = {
            m
            for s in ("functional-01", "functional-02", "functional-03")
            for m in manifest["primary_shards"][s]
        }
        # Deliberately put all heavy modules in functional-01.
        timings = {
            "test_alpha": 500.0,
            "test_beta": 400.0,
            "test_gamma": 300.0,
            "test_delta": 200.0,
            "test_epsilon": 10.0,
            "test_zeta": 10.0,
            "test_eta": 10.0,
            "test_theta": 10.0,
            "test_iota": 10.0,
            "test_kappa": 10.0,
            "test_lambda": 10.0,
            "test_mu": 10.0,
        }
        # Static fallback preserves original skew & order.
        static_rows, static_meta = build_dynamic_python_matrix(
            manifest, selected, high_risk=True, observed_timings=None
        )
        self.assertEqual("static-fallback", static_meta["mode"])
        self.assertEqual(["functional-01", "functional-02", "functional-03"], [r["shard"] for r in static_rows])

        # Dynamic packing balances to exact target_shard_count=4, slowest first,
        # and assigns every selected functional module exactly once.
        dyn_rows, dyn_meta = build_dynamic_python_matrix(
            manifest,
            selected,
            high_risk=True,
            observed_timings=timings,
            timing_source="observed:fixture",
            target_shard_count=4,
        )
        self.assertEqual("dynamic-lpt", dyn_meta["mode"])
        self.assertEqual(4, len(dyn_rows))
        self.assertEqual(12, dyn_meta["observed_modules"])
        self.assertEqual(0, dyn_meta["imputed_modules"])
        assigned = [m for row in dyn_rows for m in row["modules"].split()]
        self.assertEqual(sorted(selected), sorted(assigned))
        makespans = [
            max(_predicted_worker_loads(row["modules"].split(), timings))
            for row in dyn_rows
        ]
        self.assertEqual(sorted(makespans, reverse=True), makespans)
        self.assertLessEqual(max(makespans), 500.0)

    def test_dynamic_matrix_imputes_missing_shard_modules_with_median(self):
        manifest = _synthetic_manifest()
        selected = {
            m
            for s in ("functional-01", "functional-02", "functional-03")
            for m in manifest["primary_shards"][s]
        }
        # Omit functional-03 modules to simulate a timed-out shard like functional-09.
        partial_timings = {
            "test_alpha": 100.0,
            "test_beta": 80.0,
            "test_gamma": 60.0,
            "test_delta": 40.0,
            "test_epsilon": 20.0,
            "test_zeta": 20.0,
            "test_eta": 20.0,
            "test_theta": 20.0,
        }
        rows, meta = build_dynamic_python_matrix(
            manifest,
            selected,
            high_risk=True,
            observed_timings=partial_timings,
            timing_source="observed:partial",
            target_shard_count=3,
        )
        self.assertEqual(8, meta["observed_modules"])
        self.assertEqual(4, meta["imputed_modules"])
        assigned = [m for row in rows for m in row["modules"].split()]
        self.assertEqual(sorted(selected), sorted(assigned))

    def test_affected_matrix_keeps_tied_placement_and_generated_routing(self):
        timings = {
            "test_alpha": 8.0,
            "test_beta": 8.0,
            "test_gamma": 8.0,
            "test_delta": 3.0,
            "test_epsilon": 0.0,
            "test_zeta": 0.0,
        }
        rows, metadata = build_dynamic_python_matrix(
            _synthetic_manifest(),
            {*timings, "test_generated_only"},
            high_risk=False,
            observed_timings=timings,
            target_shard_count=2,
        )
        self.assertEqual(
            [
                {
                    "shard": "functional-01",
                    "suite": "impact-functional-01",
                    "modules": "test_alpha test_gamma",
                    "backend": "pytest-xdist",
                },
                {
                    "shard": "functional-02",
                    "suite": "impact-functional-02",
                    "modules": "test_beta test_delta test_epsilon test_zeta",
                    "backend": "pytest-xdist",
                },
            ],
            rows,
        )
        self.assertEqual("dynamic-lpt", metadata["mode"])
        self.assertEqual(6, metadata["observed_modules"])
        self.assertEqual(8.0, metadata["predicted_max_seconds"])
        self.assertEqual(8.0, metadata["predicted_min_seconds"])

    def test_selected_test_plan_fallback_matches_deterministic_manifest(self):
        impact = classify_changes(["quorune/compiler/prevention_templates.py"])
        with patch("scripts.ci_plan.validate_partition"):
            baseline = selected_test_plan(impact)
            with patch("scripts.ci_plan.load_manifest", return_value=load_manifest()):
                explicit_none = selected_test_plan(impact, observed_timings=None)
        self.assertEqual(baseline["python_matrix"], explicit_none["python_matrix"])
        self.assertEqual("static-fallback", baseline["dynamic_sharding"]["mode"])

    def test_write_github_output_emits_dynamic_sharding_fields(self):
        impact = classify_changes(["quorune/compiler/prevention_templates.py"])
        plan = impact.to_dict()
        with patch("scripts.ci_plan.validate_partition"):
            plan.update(selected_test_plan(impact))
        with TemporaryDirectory() as raw:
            output = Path(raw) / "out.txt"
            with patch("scripts.ci_plan.functional_shards", return_value=tuple(
                n for n in load_manifest()["execution_order"] if n != GENERATED_VALIDATION_SHARD
            )):
                _write_github_output(output, plan)
            values = dict(
                line.split("=", 1)
                for line in output.read_text(encoding="utf-8").splitlines()
            )
        self.assertIn("python_shard_count", values)
        self.assertIn("python_sharding_mode", values)
        self.assertEqual("static-fallback", values["python_sharding_mode"])

    def test_ci_and_generated_workflows_have_safe_timeouts_and_watchdog(self):
        ci_text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        gen_text = (ROOT / ".github/workflows/generated-artifacts.yml").read_text(
            encoding="utf-8"
        )
        # Every job except reusable workflow caller artifact_verification has timeout-minutes.
        ci_jobs = re.split(r"(?m)^  ([a-z][a-z0-9_]*):\n", ci_text.split("\njobs:\n", 1)[1])
        ci_map = dict(zip(ci_jobs[1::2], ci_jobs[2::2]))
        for job_name, body in ci_map.items():
            if job_name == "artifact_verification":
                continue
            with self.subTest(workflow="ci.yml", job=job_name):
                self.assertRegex(body, r"(?m)^    timeout-minutes: [1-9]\d*$")
        self.assertIn("--timings-dir local/ci-timings", ci_text)
        self.assertIn("--python-shards auto", ci_text)
        self.assertIn("PYTHONFAULTHANDLER: \"1\"", ci_text)
        self.assertIn("SHARD_STALL_TIMEOUT_SECONDS", ci_text)
        self.assertIn("SHARD_TIMEOUT_SECONDS", ci_text)
        self.assertIn("[heartbeat]", ci_text)
        self.assertIn("python_shard_count:", ci_text)
        self.assertIn("python_sharding_mode:", ci_text)

        # Verify extracted inline watchdog script compiles and enforces stall timeout.
        marker = "cat > \"$RUNNER_TEMP/ci_shard_watchdog.py\" <<'EOF'\n"
        raw_script = ci_text.split(marker, 1)[1].split("\n          EOF\n", 1)[0]
        script = "\n".join(line.removeprefix("          ") for line in raw_script.splitlines())
        compile(script, "ci_shard_watchdog.py", "exec")

        with TemporaryDirectory() as raw:
            watchdog_path = Path(raw) / "ci_shard_watchdog.py"
            watchdog_path.write_text(script, encoding="utf-8")
            env = {
                **os.environ,
                "SHARD_NAME": "test-stall",
                "SHARD_HEARTBEAT_SECONDS": "0.5",
                "SHARD_STALL_TIMEOUT_SECONDS": "1.2",
                "SHARD_TIMEOUT_SECONDS": "10.0",
            }
            proc = subprocess.run(
                [sys.executable, str(watchdog_path), sys.executable, "-c", "import time; time.sleep(30)"],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(124, proc.returncode, proc.stdout + proc.stderr)
            self.assertIn("[watchdog]", proc.stdout)

        # Every generated-artifacts.yml job has timeout-minutes and schedule remains valid.
        gen_jobs = re.split(r"(?m)^  ([a-z][a-z0-9_]*):\n", gen_text.split("\njobs:\n", 1)[1])
        gen_map = dict(zip(gen_jobs[1::2], gen_jobs[2::2]))
        self.assertIn("timeout-minutes: 120", gen_map["bundle"])
        self.assertIn('QUORUNE_VERIFY_ASSEMBLED_COMPACT: "1"', gen_map["bundle"])
        for job_name, body in gen_map.items():
            with self.subTest(workflow="generated-artifacts.yml", job=job_name):
                self.assertRegex(body, r"(?m)^    timeout-minutes: [1-9]\d*$")
        self.assertTrue(validate_cloud_schedule()["ok"])


if __name__ == "__main__":
    unittest.main()
