"""Synthetic snapshots and owner witnesses. No application, generator or native launches."""
from concurrent.futures import wait
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from verification import Jobs, poll_test, tester_handoff
from scripts import finalize_generated as runner


SOURCE = dict(commit="a" * 40, tree="b" * 40, diff_sha256="c" * 64,
              inputs_sha256="d" * 64, profile="commander_review")
UNIT = dict(cpu=1, ram_mb=256, io=1)
LIMITS = dict(cpu=2, ram_mb=512, io=2)


def owner(name, deps=(), storage="artifact"):
    return runner.GeneratorSpec(name, deps, (name + ".json",), (), None, None, "ordinary",
                                storage=storage, reuse_policy="safe")


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.spec = dict(candidate=SOURCE, platform=sys.platform, suite="pinned",
                         backend="focused-unittest", execution_id="one",
                         required_selectors=["a.C.m", "a.C.n", "b.C.x", "c.C.y", "local.f.C.m"],
                         required_subcases={"b.C.x": ["0" * 64]})
        self.checkpoint = dict(source=SOURCE["commit"], author="alice",
                               ids=["00000000-0000-0000-0000-000000000001"])
        self.jobs = Jobs(LIMITS, SOURCE, lambda: SOURCE)
        self.addCleanup(self.jobs.pool.shutdown)

    def finish_running(self):
        # Waiting is confined to this test harness. Production polls never wait.
        futures = [future for cost, future in self.jobs.running.values()]
        self.assertFalse(wait(futures, timeout=5).not_done)
        return self.jobs.poll(heavy_allowed=True)

    def test_handoff_keeps_fixture_groups_cases_and_exact_configuration(self):
        stats = self.tmp / "stats.json"
        stats.write_text(json.dumps({"methods_seconds": {"a.C.m": 2, "b.C.x": 5, "c.C.y": 4}}))

        def handoff(**changes):
            return tester_handoff(self.checkpoint, dict(self.spec, **changes), "bob", 2,
                                  ["a", "b", "c"], stats=[stats], setup_seconds={"a": 30})

        row = handoff()
        self.assertEqual([[["local.f.C.m"]], [["a.C.m", "a.C.n"], ["b.C.x", "c.C.y"]]], row["stages"])
        self.assertNotIn("runtime", self.spec)
        self.assertNotEqual(row["work"], handoff(suite="compact")["work"])
        self.assertNotEqual(row["work"], handoff(required_subcases={})["work"])
        changed = dict(SOURCE, inputs_sha256="3" * 64)
        self.assertNotEqual(row["work"], handoff(candidate=changed)["work"])
        with self.assertRaises(ValueError):
            handoff(candidate=dict(SOURCE, commit="4" * 40))

    def test_poll_returns_during_execution_and_preserves_failure(self):
        process = Mock(pid=123, returncode=2)
        process.poll.side_effect = [None, 2, 2]
        handle = process, self.tmp, SOURCE, 1
        self.assertEqual("running", poll_test(handle, self.tmp, self.spec, None)["state"])
        self.assertFalse((self.tmp / "terminal.json").exists())
        (self.tmp / "request.json").write_text(json.dumps(self.spec))
        self.assertEqual("failed", poll_test(handle, self.tmp, self.spec, None)["state"])
        self.assertEqual(2, json.loads((self.tmp / "terminal.json").read_bytes())["code"])
        process.wait.assert_not_called()

    def test_parallel_preflight_bypasses_busy_resources(self):
        barrier = Barrier(3, timeout=5)
        release = Event()
        self.addCleanup(release.set)

        def check():
            barrier.wait()
            return {"ok": release.wait(5)}

        self.jobs.preflight("provenance", UNIT, check)
        self.jobs.preflight("patch", LIMITS, lambda: {"ok": True})
        self.jobs.preflight("impact", UNIT, check)
        first = self.jobs.poll(heavy_allowed=False)
        self.assertEqual(["provenance", "impact"], first["running"])
        barrier.wait()
        self.assertEqual(["patch"], self.jobs.poll(heavy_allowed=False)["pending"])
        release.set()
        self.assertEqual(["patch"], self.finish_running()["running"])
        self.assertEqual(LIMITS, self.finish_running()["free"])

    def test_manifest_closure_cache_failure_blocks_only_dependents(self):
        manifest = (owner("base", storage="tracked"), owner("child", ("base",)), owner("independent"))
        barrier = Barrier(2, timeout=5)

        def run(spec, database, transfers, *, validate_only):
            barrier.wait()
            if validate_only:
                raise ValueError("cache payload hash mismatch")
            return dict(owner=spec.id, cache_hit=True, cache_reason="matching_input_fingerprint",
                        execution="cache", duration_seconds=1, input_fingerprint="e" * 64)

        with patch.object(runner, "load_manifest", return_value=manifest), \
                patch.object(runner, "_run_local_owner", side_effect=run) as execute:
            self.jobs.generation(["child", "independent"], None, {s.id: UNIT for s in manifest})
            self.assertFalse(self.jobs.poll(heavy_allowed=False)["running"])
            self.assertFalse(self.jobs.poll(heavy_allowed=True, limits={**LIMITS, "io": 0})["running"])
            self.assertCountEqual(["base", "independent"], self.jobs.poll(heavy_allowed=True)["running"])
            results = self.finish_running()["results"]
            self.assertEqual(2, execute.call_count)
            self.assertIn("hash mismatch", results["base"]["reason"])
            self.assertFalse(results["child"]["ok"])
            self.assertTrue(results["independent"]["cache_hit"])

    def test_changed_source_invalidates_preflight(self):
        self.jobs.observe = Mock(side_effect=[SOURCE, dict(SOURCE, inputs_sha256="f" * 64)])
        self.jobs.preflight("patch", UNIT, lambda: {"ok": True})
        self.jobs.poll(heavy_allowed=True)
        self.assertFalse(self.finish_running()["results"]["patch"]["ok"])
