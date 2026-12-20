from __future__ import annotations

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.common import ROOT
from scripts.ci_flamegraph import (
    build_pyspy_command,
    build_top_frames_summary,
    is_flamegraph_enabled,
    parse_folded_file,
    parse_speedscope_file,
    resolve_sample_rate,
    run_wrapped,
    select_backend,
)


class CiFlamegraphTests(unittest.TestCase):
    def test_flamegraph_env_gate_and_rate_resolution(self):
        self.assertFalse(is_flamegraph_enabled({}))
        self.assertFalse(is_flamegraph_enabled({"QUORUNE_CI_FLAMEGRAPH": "0"}))
        self.assertFalse(is_flamegraph_enabled({"QUORUNE_CI_FLAMEGRAPH": "false"}))
        self.assertTrue(is_flamegraph_enabled({"QUORUNE_CI_FLAMEGRAPH": "1"}))
        self.assertTrue(is_flamegraph_enabled({"QUORUNE_CI_FLAMEGRAPH": "true"}))

        self.assertEqual(20, resolve_sample_rate(env={}))
        self.assertEqual(50, resolve_sample_rate(env={"QUORUNE_CI_FLAMEGRAPH_RATE": "50"}))
        self.assertEqual(20, resolve_sample_rate(env={"QUORUNE_CI_FLAMEGRAPH_RATE": "bad"}))
        self.assertEqual(10, resolve_sample_rate(explicit=10, env={"QUORUNE_CI_FLAMEGRAPH_RATE": "50"}))

    def test_flamegraph_disabled_passthrough_preserves_exit_code_without_artifacts(self):
        with TemporaryDirectory() as raw:
            out_dir = Path(raw) / "flamegraph"
            rc = run_wrapped(
                [sys.executable, "-c", "raise SystemExit(7)"],
                shard="functional-01",
                output_dir=out_dir,
                env={"QUORUNE_CI_FLAMEGRAPH": "0"},
            )
            self.assertEqual(7, rc)
            self.assertFalse(out_dir.exists())

    def test_flamegraph_missing_pyspy_falls_back_gracefully_and_captures_nonzero_exit(self):
        with TemporaryDirectory() as raw:
            out_dir = Path(raw) / "flamegraph"
            result_json = Path(raw) / "functional-02.json"
            result_json.write_text(
                json.dumps(
                    {
                        "schema_version": 3,
                        "type": "pytest-xdist-shard-result",
                        "module_timings": [
                            {"module": "test_slow", "worker_elapsed_seconds": 12.5},
                            {"module": "test_fast", "worker_elapsed_seconds": 0.4},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            busy_script = (
                "import time; end = time.monotonic() + 0.35; "
                "x = 0\n"
                "while time.monotonic() < end:\n"
                "    x += sum(range(200))\n"
                "raise SystemExit(3)"
            )
            with patch("scripts.ci_flamegraph.shutil.which", return_value=None):
                rc = run_wrapped(
                    [sys.executable, "-c", busy_script],
                    shard="functional-02",
                    output_dir=out_dir,
                    result_json=result_json,
                    sample_rate_hz=100,
                    backend_request="auto",
                    env={
                        "QUORUNE_CI_FLAMEGRAPH": "1",
                        "QUORUNE_CI_FLAMEGRAPH_RATE": "100",
                    },
                )
            self.assertEqual(3, rc)
            summary_path = out_dir / "top-frames.json"
            self.assertTrue(summary_path.is_file())
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual("functional-02", summary["shard"])
            self.assertEqual("sampler", summary["backend"])
            self.assertEqual(3, summary["exit_code"])
            self.assertEqual(
                [
                    {"module": "test_slow", "worker_elapsed_seconds": 12.5},
                    {"module": "test_fast", "worker_elapsed_seconds": 0.4},
                ],
                summary["slowest_modules"],
            )
            self.assertTrue(any("py-spy not found" in w for w in summary["warnings"]))
            self.assertGreater(summary["total_samples"], 0)
            self.assertTrue((out_dir / "profile.folded").is_file())
            self.assertTrue((out_dir / "profile.svg").is_file())

    def test_flamegraph_select_backend_respects_linux_ptrace_scope(self):
        with patch("scripts.ci_flamegraph._read_ptrace_scope", return_value=1), patch(
            "scripts.ci_flamegraph._can_passwordless_sudo", return_value=True
        ), patch("os.geteuid", return_value=1000, create=True):
            backend, use_sudo, warnings = select_backend(
                "auto", pyspy_bin="/usr/local/bin/py-spy", platform="linux"
            )
            self.assertEqual("pyspy", backend)
            self.assertTrue(use_sudo)
            self.assertEqual([], warnings)

        with patch("scripts.ci_flamegraph._read_ptrace_scope", return_value=1), patch(
            "scripts.ci_flamegraph._can_passwordless_sudo", return_value=False
        ), patch("os.geteuid", return_value=1000, create=True):
            backend, use_sudo, warnings = select_backend(
                "auto", pyspy_bin="/usr/local/bin/py-spy", platform="linux"
            )
            self.assertEqual("sampler", backend)
            self.assertFalse(use_sudo)
            self.assertTrue(any("ptrace_scope=1" in w for w in warnings))

        with patch("scripts.ci_flamegraph.shutil.which", return_value="/usr/bin/sudo"):
            cmd = build_pyspy_command(
                pid=4242,
                output_path=Path("/tmp/profile.speedscope.json"),
                rate_hz=20,
                pyspy_bin="/opt/venv/bin/py-spy",
                use_sudo=True,
            )
        self.assertEqual(
            [
                "/usr/bin/sudo",
                "-n",
                "/opt/venv/bin/py-spy",
                "record",
                "--pid",
                "4242",
                "--subprocesses",
                "--rate",
                "20",
                "--format",
                "speedscope",
                "--output",
                str(Path("/tmp/profile.speedscope.json")),
            ],
            cmd,
        )

    def test_flamegraph_parses_speedscope_and_merges_slowest_modules(self):
        with TemporaryDirectory() as raw:
            out_dir = Path(raw) / "flamegraph"
            out_dir.mkdir(parents=True)
            speedscope = out_dir / "profile.speedscope.json"
            speedscope.write_text(
                json.dumps(
                    {
                        "$schema": "https://www.speedscope.app/file-format-schema.json",
                        "shared": {
                            "frames": [
                                {"name": "main", "file": "runner.py", "line": 10},
                                {"name": "solve", "file": "engine.py", "line": 88},
                                {"name": "hash_state", "file": "engine.py", "line": 120},
                            ]
                        },
                        "profiles": [
                            {
                                "type": "sampled",
                                "name": "worker-1",
                                "unit": "none",
                                "startValue": 0,
                                "endValue": 10,
                                "samples": [[0, 1, 2], [0, 1]],
                                "weights": [7, 3],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            result_json = Path(raw) / "functional-03.json"
            result_json.write_text(
                json.dumps(
                    {
                        "module_timings": [
                            {"module": "test_beta", "worker_elapsed_seconds": 4.2},
                            {"module": "test_alpha", "worker_elapsed_seconds": 9.8},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            self_counts, cum_counts, total = parse_speedscope_file(speedscope)
            self.assertEqual(10.0, total)
            self.assertEqual(7.0, self_counts["hash_state (engine.py:120)"])
            self.assertEqual(3.0, self_counts["solve (engine.py:88)"])
            self.assertEqual(10.0, cum_counts["solve (engine.py:88)"])

            summary = build_top_frames_summary(
                output_dir=out_dir,
                shard="functional-03",
                backend="pyspy",
                sample_rate_hz=20,
                exit_code=0,
                result_json=result_json,
            )
            self.assertEqual("profile.speedscope.json", summary["source_file"])
            self.assertEqual(10, summary["total_samples"])
            self.assertEqual("hash_state (engine.py:120)", summary["top_self"][0]["frame"])
            self.assertEqual(70.0, summary["top_self"][0]["pct"])
            self.assertEqual("test_alpha", summary["slowest_modules"][0]["module"])

    def test_flamegraph_merges_worker_folded_files_and_writes_svg(self):
        with TemporaryDirectory() as raw:
            out_dir = Path(raw) / "flamegraph"
            out_dir.mkdir(parents=True)
            (out_dir / "worker-101.folded").write_text(
                "main (a.py:1);eval (b.py:2);leaf (c.py:3) 6\n",
                encoding="utf-8",
            )
            (out_dir / "worker-102.folded").write_text(
                "main (a.py:1);eval (b.py:2);leaf (c.py:3) 4\n"
                "main (a.py:1);other (d.py:4) 5\n",
                encoding="utf-8",
            )
            summary = build_top_frames_summary(
                output_dir=out_dir,
                shard="functional-04",
                backend="sampler",
                sample_rate_hz=20,
                exit_code=0,
            )
            merged = out_dir / "profile.folded"
            svg = out_dir / "profile.svg"
            self.assertTrue(merged.is_file())
            self.assertTrue(svg.is_file())
            self.assertFalse((out_dir / "worker-101.folded").exists())
            self.assertFalse((out_dir / "worker-102.folded").exists())

            self_counts, cum_counts, total = parse_folded_file(merged)
            self.assertEqual(15.0, total)
            self.assertEqual(10.0, self_counts["leaf (c.py:3)"])
            self.assertEqual(15.0, cum_counts["main (a.py:1)"])
            self.assertEqual("profile.folded", summary["source_file"])
            self.assertEqual("<svg", svg.read_text(encoding="utf-8")[:4])

    def test_ci_workflow_flamegraph_contract_and_yaml_syntax(self):
        ci_yml = ROOT / ".github" / "workflows" / "ci.yml"
        text = ci_yml.read_text(encoding="utf-8")
        try:
            import yaml
        except ImportError:
            yaml = None
        if yaml is not None:
            parsed = yaml.safe_load(text)
            self.assertIsInstance(parsed, dict)
            python_job = parsed["jobs"]["python"]
            self.assertEqual(180, python_job["timeout-minutes"])
            steps = python_job["steps"]
            run_step = next(s for s in steps if s.get("name") == "Run functional shard")
            self.assertEqual("1", run_step["env"]["QUORUNE_CI_FLAMEGRAPH"])
            self.assertIn("ci_shard_watchdog.py", run_step["run"])
            self.assertIn("scripts/ci_flamegraph.py run", run_step["run"])

            upload_step = next(s for s in steps if s.get("name") == "Upload shard flamegraph")
            self.assertEqual("always()", upload_step["if"])
            self.assertTrue(upload_step["continue-on-error"])
            self.assertEqual(7, upload_step["with"]["retention-days"])
            self.assertEqual("ignore", upload_step["with"]["if-no-files-found"])
            self.assertEqual(
                "local/flamegraphs/${{ matrix.shard }}",
                upload_step["with"]["path"],
            )
            finalize_step = next(
                s for s in steps if s.get("name") == "Finalize shard flamegraph summary"
            )
            self.assertEqual("always()", finalize_step["if"])
            self.assertTrue(finalize_step["continue-on-error"])
        else:
            self.assertIn('QUORUNE_CI_FLAMEGRAPH: "1"', text)
            self.assertIn("scripts/ci_flamegraph.py run", text)
            self.assertIn("retention-days: 7", text)
            self.assertIn("if-no-files-found: ignore", text)
            self.assertIn("timeout-minutes: 180", text)
