"""Exercise the actual focused producer and its isolated child interpreters."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import focused_pool
from hub_jobs import case_token, reservation_key


SCRIPT = Path(__file__).with_name("hub_evidence.py").resolve()
FIXTURE = """\
import os, sys, time, unittest
from pathlib import Path

class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert os.environ['FOCUS_FIXTURE'] == sys.executable
        assert sys.flags.isolated and sys.dont_write_bytecode
        if Path('part-0').exists() and __name__ in ('alpha', 'beta'):
            assert Path('exclusive.done').is_file()
        Path(__name__).with_suffix('.once').touch(exist_ok=False)
        print('evidence-' + __name__, flush=True)

    @classmethod
    def tearDownClass(cls):
        if __name__ == 'local.gates':
            Path('exclusive.done').touch(exist_ok=False)

    def test_a(self):
        for i in (1, 2):
            with self.subTest(i=i): self.assertGreater(i, 0)
    def test_b(self): pass
    def test_skip(self): self.skipTest('skip')
    def test_fail(self): self.fail('fail')
    @unittest.expectedFailure
    def test_expected(self): self.fail('expected')
    def test_exit(self): os._exit(9)
"""


class FocusedPoolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.spec = dict(required_selectors=["alpha.Cases.test_a", "alpha.Cases.test_b",
                                            "beta.Cases.test_b", "local.gates.Cases.test_b"],
                         required_subcases={"alpha.Cases.test_a": [case_token({"i": i}) for i in (1, 2)]},
                         candidate={"commit": "a" * 40}, suite="pinned", backend="focused-unittest",
                         execution_id="focused", platform=sys.platform)

    def execute(self, scope, spec, success=True):
        folder = self.root / scope
        (folder / "local").mkdir(parents=True)
        (folder / "local/__init__.py").touch()
        for module in ("alpha", "beta", "local/gates"):
            (folder / (module + ".py")).write_text(FIXTURE, encoding="utf8")
        (folder / "request.json").write_text(json.dumps(spec), encoding="utf8")
        result = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), "produce",
                                 str(folder), "request.json"], cwd=folder, timeout=30,
                                env=dict(os.environ, FOCUS_FIXTURE=sys.executable),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, success, result.stdout)
        self.assertEqual((folder / "result.json").exists(), success)
        if success:
            for module in ("alpha", "beta", "local.gates"):
                self.assertEqual(result.stdout.count(("evidence-" + module).encode()), 1)
        return folder

    def parallel(self):
        cfg = focused_pool.settings(self.spec["required_selectors"], 2, ["alpha", "beta"])
        return dict(self.spec, runtime={"focused": cfg})

    def test_serial_and_pool_serialize_identical_discovery_subcases_and_result(self):
        first = self.execute("serial", self.spec)
        spec = self.parallel()
        self.assertNotEqual(reservation_key(spec), reservation_key(self.spec))
        second = self.execute("parallel", spec)
        report = json.loads((first / "result.json").read_bytes())
        for path in ("result.json", report["sidecar"]["path"]):
            self.assertEqual((first / path).read_bytes(), (second / path).read_bytes())
        stats = json.loads((second / "execution-stats.json").read_bytes())
        self.assertEqual(stats["work"], reservation_key(spec))
        self.assertEqual(stats["subcase_counts"], {"alpha.Cases.test_a": 2})
        self.assertEqual(sorted(stats["methods_seconds"]), spec["required_selectors"])
        self.assertEqual(len(stats["processes"]), 3)
        for row in stats["processes"]:
            path = second / row["folder"]
            self.assertEqual(row["code"], 0)
            self.assertEqual(row["command"][0], sys.executable)
            self.assertEqual(json.loads((path / "request.json").read_bytes())["command"], row["command"])
            self.assertTrue((path / "execution-stats.json").is_file())
            self.assertEqual(json.loads((path / "terminal.json").read_bytes())["code"], 0)
        self.assertEqual(json.loads((second / "part-0/request.json").read_bytes())["required_selectors"],
                         ["local.gates.Cases.test_b"])
        self.assertFalse(list(second.glob("reservation-*")))

    def test_fail_closed_and_drain_siblings(self):
        for bad in ("fail", "skip", "expected", "exit", "missing", "wrong_case"):
            with self.subTest(bad=bad):
                spec = self.parallel()
                if bad == "wrong_case":
                    spec["required_subcases"] = {"alpha.Cases.test_a": [case_token({"i": 1})]}
                else:
                    spec["required_selectors"] = [*spec["required_selectors"], "beta.Cases.test_" + bad]
                folder = self.execute(bad, spec, False)
                codes = [json.loads(p.read_bytes())["code"] for p in folder.glob("part-*/terminal.json")]
                self.assertEqual(len(codes), 3)
                self.assertEqual(codes.count(0), 2)

    def test_closed_timing_sources_and_unsafe_configuration(self):
        a, b, *_ = self.spec["required_selectors"]
        events = self.root / "events.jsonl"
        events.write_text("\n".join(json.dumps(dict(kind=k, id=a, time=t))
                                    for k, t in [("started", 1), ("passed", 2000000001)]))
        stats = self.root / "execution-stats.json"
        stats.write_text(json.dumps({"methods_seconds": {b: 1, "unrelated": 8}}))
        cfg = focused_pool.settings(self.spec["required_selectors"], 2, ["alpha", "beta"],
                                    stats=[stats], events=[events], setup_seconds={"beta": 9})
        self.assertEqual(cfg["methods_seconds"], {a: 2, b: 1})
        self.assertEqual(cfg["setup_seconds"], {"beta": 9})
        self.assertEqual(focused_pool._groups(dict(self.spec, runtime={"focused": dict(cfg, slots=1)})), [])
        for override in ({"slots": True}, {"slots": 9}, {"isolated_modules": ["local.gates"]},
                         {"isolated_modules": ["other"]}, {"methods_seconds": {a: -1}}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                focused_pool._groups(dict(self.spec, runtime={"focused": dict(cfg, **override)}))
