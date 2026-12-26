"""Real shard reader with synthetic discovery and private controller records."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_campaign_guard import Fixture
import report_adapter as adapter
from scripts import shard_result_validation as reader


class AdapterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        f = self.f = Fixture(Path(directory.name))
        base = f.seal()
        for field in ("runtime", "review", "tests"):
            del base[field]
        self.dispatch = dict(base, jobs={}, agent_id="reviewer",
                             invocation_id=f.review["invocation_id"])
        self.capture = dict(base, jobs=[], selected_attempts=f.plan["selected_attempts"], review=f.ref("review.json", f.review))
        self.runtime = dict(f.runtime, candidate=f.target, completed=True)
        self.runtime.pop("raw_observation")
        self.runtime["rollout"] = f.ref("rollout.jsonl", rollout(self.dispatch))
        self.semantic = dict(base, cards=copy.deepcopy(f.tests["cards"]))
        self.collections = {}
        for job in f.tests["jobs"]:
            key = job["job_id"]
            ids = job["collected"]
            self.collections[key] = ids
            fingerprint = adapter.test_collection_fingerprint(ids)
            raw = dict(schema_version=3, type="unittest-shard-result", platform="windows",
                       suite=key, modules=[key], configured_test_count=len(ids),
                       tests_run=len(ids), duration_seconds=1, successful=True,
                       failures=0, errors=0, skipped=0, expected_failures=0,
                       unexpected_successes=0, failed_test_ids=[], error_test_ids=[],
                       backend="unittest", workers=1, distribution="sequential",
                       collection_fingerprint_algorithm=reader.TEST_COLLECTION_FINGERPRINT_ALGORITHM,
                       collection_fingerprint=fingerprint, collection_parity="authoritative",
                       module_timings=[])
            ref = f.ref(key + ".json", raw)
            config = dict(suite=key, backend="unittest", platform="windows",
                          execution_id=job["execution_id"], command=job["command"])
            self.dispatch["jobs"][key] = dict(config, required_selectors=ids)
            self.capture["jobs"].append(dict(config, job_id=key, collected=ids,
                started_ns=1, ended_ns=2, observed_before=f.target, observed_after=f.target,
                finished=True, exit_code=0, log=job["log"], raw_report=ref))
            if key == "shared":
                for gate in self.semantic["cards"][0]["gates"].values():
                    del gate["outcome"]
                    del gate["report"]
                    gate["selector"] = ids[0]

    def result(self):
        f = self.f
        self.capture.update(runtime=f.ref("runtime.json", self.runtime),
                            semantic_receipts=f.ref("semantic.json", self.semantic))
        self.dispatch["semantic_sha256"] = self.capture["semantic_receipts"]["sha256"]
        def expected(key):
            ids = self.collections[key]
            return (key,), len(ids), adapter.test_collection_fingerprint(ids)
        with patch.object(reader, "suite_expectation", expected), \
             patch.object(reader, "load_suite", lambda modules: self.collections[modules[0]]), \
             patch.object(reader, "canonical_test_ids", lambda ids: ids):
            obs = adapter.normalize(f.root, f.plan_ref, f.ref("capture.json", self.capture),
                                    f.ref("dispatch.json", self.dispatch))
        return f.reconcile(obs, f.target)

    def test_positive(self):
        self.assertTrue(self.result()["cohort_complete_current_target"])

    def test_raw_contradictions(self):
        job = self.capture["jobs"][0]
        raw = adapter.artifact(self.f.root, job["raw_report"], True)
        for change in (dict(tests_run=0), dict(skipped=1), dict(failures=1),
                       dict(successful=False), dict(collection_fingerprint="bad")):
            job["raw_report"] = self.f.ref("broken.json", {**raw, **change})
            with self.assertRaises(ValueError):
                self.result()

    def test_review(self):
        for key in ("model_id", "effort", "invocation_id"):
            with patch.dict(self.runtime, {key: "wrong"}), self.assertRaises(ValueError):
                self.result()

    def test_process(self):
        for change in (dict(exit_code=1), dict(finished=False), dict(observed_after={}),
                       dict(outcomes={"game::life": "passed"})):
            with patch.dict(self.capture["jobs"][0], change), self.assertRaises(ValueError):
                self.result()

    def test_claims(self):
        for path in ("registry.py", "owners/b.py", "../outside"):
            with self.assertRaises(ValueError):
                adapter.check_writes(self.f.root, self.f.assignment, "batch-a", [path], ["registry.py"])

    def test_reserved_batch(self):
        self.f.assignment["batches"][0]["batch_id"] = "hub"
        with self.assertRaises(ValueError):
            adapter.check_writes(self.f.root, self.f.assignment, "hub", ["registry.py"], ["registry.py"])

    def test_wrong_runtime_candidate(self):
        self.f.runtime["candidate"] = {}
        self.assertFalse(self.f.run()["accepted_at_candidate"])

    def test_stale_attempt(self):
        self.capture["selected_attempts"] = {}
        with self.assertRaises(ValueError):
            self.result()

    def test_monitor_and_rollout(self):
        import json
        from unittest.mock import Mock
        proc = Mock(args=["python", "fixture"])
        proc.poll.return_value = 2
        spec = self.capture["jobs"][0]
        receipt = adapter.collect_process(proc, spec, self.f.target, lambda: self.f.target,
                                          1, spec["log"], spec["raw_report"], spec["collected"])
        self.assertEqual(receipt["exit_code"], 2)
        turn = self.dispatch["invocation_id"]
        context = dict(model="gpt-6.3-astra", effort="medium", turn_id=turn)
        rows = [dict(type="turn_context", payload=context),
                dict(type="token_usage_record", payload=dict(context, thread_id="reviewer")),
                dict(type="event_msg", payload=dict(type="task_complete", turn_id=turn))]
        actual = adapter.observe_codex(map(json.dumps, rows), self.dispatch)
        self.assertEqual(actual["model_id"], context["model"])
        with self.assertRaises(ValueError):
            adapter.observe_codex(map(json.dumps, rows[:-1]), self.dispatch)


def rollout(dispatch):
    import json
    context = dict(model="gpt-6.3-astra", effort="medium", turn_id=dispatch["invocation_id"])
    rows = [dict(type="session_meta", payload={"id": dispatch["agent_id"]}),
            dict(type="turn_context", payload=context),
            dict(type="token_usage_record", payload=dict(context, thread_id=dispatch["agent_id"])),
            dict(type="event_msg", payload=dict(type="task_complete", turn_id=context["turn_id"]))]
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)
