"""Synthetic candidate integration through the real subprocess boundary."""
import shutil
import venv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import hub_evidence as hub
from test_campaign_guard import Fixture
from test_report_adapter import rollout


class HubTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.repo).decode().strip()
        git("init", "-q")
        (self.repo / "sample.py").write_text(
            "import unittest\nclass Cases(unittest.TestCase):\n"
            " def test_a(self): pass\n def test_b(self): pass\n"
            " def test_gate(self): pass\n def test_bad(self): self.fail()\n")
        venv.EnvBuilder(with_pip=False).create(self.repo / ".venv")
        (self.repo / ".gitignore").write_text(".venv/\n")
        scripts = Path(hub.__file__).resolve().parent
        source = scripts.parents[3]
        for path in [scripts / name for name in (
                "campaign_guard.py", "provider_adapter.py", "report_adapter.py", "hub_evidence.py", "focused_pool.py",
                "hub_jobs.py", "active_target.py")] + [
                source / "scripts" / name for name in (
                    "test_shards.py", "shard_result_validation.py", "tooling_io.py"
                )]:
            dest = self.repo / path.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
        git("add", ".")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-qm", "Synthetic fixture")
        self.base = git("rev-parse", "HEAD")
        self.inputs = self.root / "inputs"
        self.inputs.write_text("fixture")
        self.target = self.observe()

    @staticmethod
    def fixture_launch(*args):
        # Exercise the original subprocess and reservation controls in a synthetic
        # repo. The public controller boundary has its own no-launch tests.
        return hub._launch_reserved(*args, environment=None)

    def observe(self):
        return hub.snapshot(self.repo, self.base, {"fixture": self.inputs})

    def spec(self, key, selectors):
        spec = dict(job_id=key, execution_id="run-" + key, candidate=self.target,
                    required_selectors=selectors, backend="focused-unittest",
                    suite=key, platform=sys.platform)
        spec["command"] = hub.command(self.repo, self.root, spec)
        return spec

    def test_isolated_child_validates_checkout_native_before_loading_cases(self):
        import hashlib
        import json
        import os

        spec = self.spec("compact", ["sample.Cases.test_a"])
        native = self.repo / "_quorune_rules_native.py"
        native.write_text("raise AssertionError('verification must not import the extension')\n")

        def bind(path):
            source = Path(path).resolve(strict=True)
            return {"path": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}

        spec["env"] = {"MTG_CARD_DB": str(self.inputs.resolve())}
        spec["runtime"] = {"inputs": {
            "python": bind(spec["command"][0]), "abi": sys.implementation.cache_tag,
            "catalog": bind(self.inputs), "native": bind(native), "native_receipt": bind(self.inputs),
        }}
        env = hub.execution_environment(spec, os.environ, spec["command"][0])
        request = Path(spec["command"][-2]) / "request.json"
        request.parent.mkdir()
        request.write_text(json.dumps(spec), encoding="utf8")

        def child():
            return subprocess.run(spec["command"], env=env, cwd=self.repo, capture_output=True, text=True)

        completed = child()
        self.assertEqual(0, completed.returncode, completed.stderr)
        result = request.with_name("result.json")
        self.assertEqual(json.loads(result.read_text(encoding="utf8"))["passed"], spec["required_selectors"])
        result.unlink()
        spec["runtime"]["inputs"]["native"] = bind(self.inputs)
        request.write_text(json.dumps(spec), encoding="utf8")
        wrong = child()
        self.assertNotEqual(0, wrong.returncode)
        self.assertIn("unbound native extension", wrong.stderr)
        self.assertFalse(result.exists())

    def run_candidate(self, full):
        f = Fixture(self.root)
        f.target.update(self.target)
        if full:
            f.assignment["batches"].pop()
            f.plan["cards"].pop()
            f.submissions["cards"].pop()
            del f.submissions["current_attempts"]["batch-b"]
        ids = ["sample.Cases.test_a", "sample.Cases.test_b"]
        f.plan["cards"][0]["required_tests"] = ids
        f.plan["jobs"][0]["required_selectors"] = ids
        f.plan["jobs"][1]["required_selectors"] = ["sample.Cases.test_gate"]
        f.assignment["shared_jobs"] = [f.plan["jobs"][1]]
        f.assignment["cards"] = f.plan["cards"]
        f.dispatch()
        f.review.update(candidate=self.target, full_diff_sha256=self.target["diff_sha256"])
        f.seal()
        base = dict(f.base, cohort_id=f.plan["cohort_id"], plan_sha256=f.plan_ref["sha256"])
        specs = {j["job_id"]: self.spec(j["job_id"], j["required_selectors"]) for j in f.plan["jobs"]}
        card = f.tests["cards"][0]
        for clause, selector in zip(card["clauses"].values(), ids):
            clause["witnesses"] = [selector]
        for name in card["gates"]:
            card["gates"][name] = dict(job_id="shared", selector="sample.Cases.test_gate")
        semantic = hub.save(self.root, dict(base, cards=[card]))
        dispatch = dict(base, jobs=specs, semantic_sha256=semantic["sha256"],
                        agent_id="reviewer", invocation_id=f.review["invocation_id"])
        dispatch_ref = hub.save(self.root, dispatch)
        jobs = []
        for spec in specs.values():
            handle = self.fixture_launch(self.repo, self.root, dispatch_ref, spec["job_id"], self.observe)
            handle[0].wait(timeout=30)
            jobs.append(hub.finish(handle, self.root, spec, self.observe))
            with self.assertRaises(FileExistsError):
                self.fixture_launch(self.repo, self.root, dispatch_ref, spec["job_id"], self.observe)
        raw = rollout(dispatch)
        runtime = hub.adapter.observe_codex(raw.splitlines(), dispatch)
        runtime["rollout"] = hub.save(self.root, raw)
        capture = dict(base, jobs=jobs, selected_attempts=f.plan["selected_attempts"],
                       semantic_receipts=semantic, review=hub.save(self.root, f.review),
                       runtime=hub.save(self.root, runtime))
        swapped = hub.save(self.root, dict(dispatch, invocation_id="replacement"))
        with self.assertRaisesRegex(ValueError, "post-launch dispatch change"):
            hub.reconcile(self.repo, self.root, f.plan_ref, f.assignment_ref, f.submissions,
                          capture, swapped, self.observe())
        result = hub.reconcile(self.repo, self.root, f.plan_ref, f.assignment_ref, f.submissions,
                               capture, dispatch_ref, self.observe())
        self.assertTrue(result["cohort_complete_current_target"])
        self.assertEqual(result["complete"], full)

    def test_full(self):
        self.run_candidate(True)

    def test_partial(self):
        self.run_candidate(False)

    def test_failure(self):
        spec = self.spec("failed", ["sample.Cases.test_bad"])
        dispatch_ref = hub.save(self.root, {"jobs": {"failed": spec}})
        handle = self.fixture_launch(self.repo, self.root, dispatch_ref, spec["job_id"], self.observe)
        handle[0].wait(timeout=30)
        with self.assertRaises(ValueError):
            hub.finish(handle, self.root, spec, self.observe)

    def test_input_drift(self):
        spec = self.spec("drift", ["sample.Cases.test_a"])
        dispatch_ref = hub.save(self.root, {"jobs": {"drift": spec}})
        self.inputs.write_text("changed")
        with self.assertRaises(ValueError):
            self.fixture_launch(self.repo, self.root, dispatch_ref, spec["job_id"], self.observe)

    def test_reserve_candidate_configuration_once_across_execution_ids(self):
        first = self.spec("pinned", ["sample.Cases.test_a"])
        ref = hub.save(self.root, {"jobs": {"pinned": first}})
        handle = self.fixture_launch(self.repo, self.root, ref, "pinned", self.observe)
        handle[0].wait(timeout=30)
        hub.finish(handle, self.root, first, self.observe)
        alias = self.spec("alias", ["sample.Cases.test_b"])
        alias["suite"] = "pinned"
        other = hub.save(self.root, {"jobs": {"alias": alias}})
        with mock.patch.object(hub.subprocess, "Popen") as spawn:
            with self.assertRaises(FileExistsError):
                self.fixture_launch(self.repo, self.root, other, "alias", lambda: self.target)
            spawn.assert_not_called()

    def test_failed_spawn_releases_only_the_unstarted_reservation(self):
        spec = self.spec("isolated", ["sample.Cases.test_a"])
        ref = hub.save(self.root, {"jobs": {"isolated": spec}})
        with mock.patch.object(hub.subprocess, "Popen", side_effect=OSError("no child")):
            with self.assertRaisesRegex(OSError, "no child"):
                self.fixture_launch(self.repo, self.root, ref, "isolated", lambda: self.target)
        self.assertFalse(list(self.root.glob("reservation-*.json")))
        self.assertTrue((self.root / hub.guard.digest(spec["execution_id"].encode()) / "request.json").exists())

    def test_reservation_tracks_sealed_inputs_and_configuration(self):
        spec = self.spec("pinned", ["sample.Cases.test_a"])
        key = hub.reservation_key(spec)
        for field in ("suite", "platform", "backend"):
            self.assertNotEqual(key, hub.reservation_key(dict(spec, **{field: "other"})))
        self.assertNotEqual(key, hub.reservation_key(dict(spec, env={"MTG_CARD_DB": "other"})))
        for field in ("commit", "tree", "diff_sha256", "inputs_sha256"):
            other = dict(self.target, **{field: "a" * len(self.target[field])})
            self.assertNotEqual(key, hub.reservation_key(dict(spec, candidate=other)))

    def test_streamed_inputs_use_new_bytes_even_at_the_same_path_and_size(self):
        inputs = {"catalog": self.inputs, "native": self.inputs, "config": self.inputs}
        with mock.patch.object(hub.hashlib, "file_digest", wraps=hub.hashlib.file_digest) as digest:
            first = hub.snapshot(self.repo, self.base, inputs)
            self.assertEqual(1, digest.call_count)
            self.inputs.write_text("changed")
            again = hub.snapshot(self.repo, self.base, inputs)
            self.assertEqual(2, digest.call_count)
        self.assertNotEqual(first["inputs_sha256"], again["inputs_sha256"])

    def test_accounting(self):
        usage = dict(phase="usage", response_id="one",
                     usage=dict(input_tokens=12, cached_input_tokens=9, output_tokens=4, total_tokens=16))
        job = dict(phase="verification_end", execution_id="one", selectors=["a"], duration_ns=100)
        events = [usage, usage, job, job, dict(phase="accepted", attempt_id="x",
                  oracle_ids=["existing", "new"]), dict(phase="invalidated", oracle_ids=["lost"])]
        result = hub.summarize(events, ["existing", "lost"], 3600)
        self.assertEqual(result["net"], 0)
        self.assertEqual(result["observed_usage"]["uncached_input_tokens"], 3)
        self.assertEqual(result["repeated_selectors"], 0)
        self.assertIsNone(hub.summarize(events, None, 3600)["per_hour"])

    def test_rollout_rejections(self):
        dispatch = dict(invocation_id="turn", agent_id="reviewer")
        raw = rollout(dispatch).splitlines()
        for rows in (raw[:-1], raw + raw[-1:], [line.replace(b"reviewer", b"foreign") for line in raw],
                     [line.replace(b"turn", b"other") for line in raw]):
            with self.assertRaises(ValueError):
                hub.adapter.observe_codex(rows, dispatch)
