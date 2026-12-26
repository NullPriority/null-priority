"""Operator-level controller paths. No credential, application or live host writes."""
from contextlib import nullcontext
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import active_target
import hub_control as ctl
import hub_evidence as hub
import hub_jobs
from test_campaign_planner import family


class ControllerPaths(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.artifacts = self.home / "artifacts"
        self.artifacts.mkdir()
        self.ledger = self.home / "phase.jsonl"
        self.ledger.write_bytes(b'{"phase":"initial","run_id":"unit"}\n')
        self.target = active_target.Snapshot(
            "test/repo", str(Path.cwd()), "delivery", str(self.home), "a" * 32, 1, "main", "b" * 40, "c" * 40)
        self.settings = {"identity": {"campaign_id": "campaign", "run_id": "unit", "role": "bounded_author"},
                         "run": {"runtime": {"model_id": "gpt-6.3-astra", "effort": "high"}}}
        self.context = {"authority": {"author_cap": 6}, "capacity": {"author_cap": 4},
                        "capabilities": {"profile": "openai-codex", "models": {
                            "gpt-6.3-astra": {"efforts": ["medium", "high"]}}}}
        self.state = {"source": "b" * 40, "cards": family("deck", 20), "proven_routes": ["known"]}
        self.enterContext(patch.object(active_target, "writer_lease", return_value=nullcontext()))
        self.current = self.enterContext(patch.object(active_target, "require_current", return_value=self.target))
        self.commit = self.enterContext(patch.object(active_target, "checkout_commit", return_value="b" * 40))

    def decision(self):
        return ctl.record_plan(self.target, self.settings, self.context, self.state, 1000)

    def test_resume_does_not_duplicate_work_or_rewrite_original_seal(self):
        first = self.decision()
        self.assertTrue(first["changed"])
        self.assertEqual(["PROPOSE_HANDOFF"], [a["kind"] for a in first["actions"]])
        before = self.ledger.read_bytes()
        self.assertFalse(self.decision()["changed"])
        self.assertEqual(before, self.ledger.read_bytes())
        key = first["actions"][0]["key"]
        packet = ctl.authorize_action(self.target, first["decision"], key, "PROPOSE_HANDOFF", source="b" * 40)
        self.assertEqual(10, len(packet["handoff"]["oracle_ids"]))
        self.settings["run"]["proven_batch_target"] = 8
        second = self.decision()
        self.assertNotEqual(first["configuration"], second["configuration"])
        self.assertTrue(self.ledger.read_bytes().startswith(before))
        with self.assertRaisesRegex(ValueError, "superseded"):
            ctl.authorize_action(self.target, first["decision"], key, "PROPOSE_HANDOFF", source="b" * 40)

    def test_stale_source_refuses_new_handoffs_but_preserves_historical_status(self):
        first = self.decision()
        self.commit.return_value = "e" * 40
        with self.assertRaisesRegex(ValueError, "stale source"):
            self.decision()
        self.current.side_effect = active_target.TargetError("reconcile")
        with self.assertRaisesRegex(active_target.TargetError, "reconcile"):
            self.decision()
        self.assertIn("cursor", ctl.monitor(self.ledger))
        self.assertTrue((self.artifacts / first["decision"]["sha256"]).is_file())

    def test_measured_pressure_stops_new_work(self):
        self.context["governor"] = {"state": "red", "max_add": 10}
        result = ctl.plan_for_hub(self.settings, self.context, self.state, 1000)
        self.assertFalse(result["decision"]["actions"])
        self.assertEqual(0, result["configuration"]["effective"]["available_authors"])

    def test_packet_requires_the_exact_proposed_scope(self):
        row = self.decision()
        key = row["actions"][0]["key"]
        with self.assertRaisesRegex(ValueError, "scope"):
            ctl.handoff_packet(self.target, row["decision"], key,
                               {"source": "b" * 40, "owner": "other", "claims": [], "assigned_ids": []},
                               [], evidence=[row["decision"]])

    def test_reservation_ignores_attempt_and_binds_every_obligation(self):
        spec = self.spec()
        identity = hub.reservation_key(spec)
        self.assertEqual(identity, hub.reservation_key(dict(spec, execution_id="second")))
        for change in ({"required_selectors": ["module.C.test_new"]},
                       {"required_subcases": {"module.C.test_a": ["a" * 64]}},
                       {"env": {"catalog": "other"}}, {"runtime": {"native": "changed"}}):
            self.assertNotEqual(identity, hub.reservation_key(dict(spec, **change)))
        with self.assertRaisesRegex(ValueError, "foreign"):
            hub.reservation_key(dict(spec, required_subcases={"different": ["a" * 64]}))

    @staticmethod
    def spec():
        return dict(execution_id="first", candidate={"source": "s"}, suite="pinned",
                    platform="test", backend="focused-unittest", required_selectors=["module.C.test_a"])

    def test_retry_requires_failed_terminal_and_reason_and_cannot_double_book(self):
        spec = self.spec()
        prior = self.artifacts / hub.guard.digest(b"first")
        prior.mkdir()
        (prior / "request.json").write_text(json.dumps(spec), encoding="utf8")
        hub_jobs.reserve(self.artifacts, spec, {})
        retry = dict(spec, execution_id="second", retry={"previous": "first", "reason": "test runner stopped"})
        with self.assertRaises((FileNotFoundError, ValueError)):
            hub_jobs.reserve(self.artifacts, retry, {})
        hub_jobs.terminal(prior, spec, 1)
        with self.assertRaises(ValueError):
            hub_jobs.reserve(self.artifacts, dict(retry, retry={"previous": "first", "reason": ""}), {})
        hub_jobs.reserve(self.artifacts, retry, {})
        with self.assertRaises(FileExistsError):
            hub_jobs.reserve(self.artifacts, dict(retry, execution_id="third"), {})
        self.assertEqual(1, json.loads((prior / "terminal.json").read_bytes())["code"])

    def test_partition_keeps_fixture_groups_and_includes_setup(self):
        items = ["a.C.test_x", "a.C.test_y", "b.C.test_x", "c.C.test_z"]
        parts = hub.partition(items, {items[0]: 20, items[1]: 20, items[2]: 7}, {"a": 5}, 2)
        self.assertEqual([items[-1]], parts["unknown"])
        self.assertEqual(items[:2], parts["shards"][0]["selectors"])
        self.assertEqual(45, parts["shards"][0]["estimate_seconds"])
        self.assertCountEqual(items, [i for shard in parts["shards"] for i in shard["selectors"]])

    def test_parameterized_success_requires_exact_subtests(self):
        class Cases(unittest.TestCase):
            def test_pairs(self):
                for i in (1, 2):
                    with self.subTest(i=i):
                        self.assertGreater(i, 0)
        spec = self.spec()
        spec.update(required_selectors=["control_module.Cases.test_pairs"],
                    required_subcases={"control_module.Cases.test_pairs": [hub_jobs.case_token({"i": 1})]})
        import sys
        from types import ModuleType
        module = ModuleType("control_module")
        Cases.__module__ = module.__name__
        Cases.__qualname__ = "Cases"
        module.Cases = Cases
        with patch.dict(sys.modules, control_module=module), patch.object(sys, "path", list(sys.path)):
            with self.assertRaisesRegex(ValueError, "parameter obligations"):
                hub.produce(self.artifacts, spec)
        self.assertFalse((self.artifacts / "result.json").exists())
