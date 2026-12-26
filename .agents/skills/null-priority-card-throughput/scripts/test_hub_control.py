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
        self.state = {"source": "b" * 40, "cards": family("deck", 20, classification="new",
                                                           eligible=True, source_qualified=True),
                      "proven_routes": ["known"], "metrics": dict(observation_id="first",
                      native_available=True, review_available=True, stable_inputs=True,
                      review_capacity=60, verification_capacity=60)}
        self.context["governor"] = {"state": "green", "max_add": 3}
        self.context["capacity"].update(active_authors=0, max_heavy_producers=1)
        self.context["control"] = {"wave": "unit", "controller_id": "trusted", "assignment_ref": self.seal()}
        self.enterContext(patch.object(ctl, "_lineage", return_value=(
            self.artifacts, self.ledger, self.home / "consolidation.json")))
        self.enterContext(patch.object(active_target, "writer_lease", return_value=nullcontext()))
        self.current = self.enterContext(patch.object(active_target, "require_current", return_value=self.target))
        self.commit = self.enterContext(patch.object(active_target, "checkout_commit", return_value="b" * 40))

    def seal(self):
        wave = self.home / "unit"
        wave.mkdir()
        assignment = {"controller_id": "trusted", "run_id": "unit", "batches": [{"batch_id": "legacy"}]}
        seal = {}
        for name, value in (("assignment", assignment), ("contract", {"key": "unit", "base": "b" * 40})):
            seal[name] = hub.save(self.artifacts, value)
            (wave / (name + ".json")).write_bytes((self.artifacts / seal[name]["path"]).read_bytes())
        (wave / "seal.json").write_text(json.dumps(seal), encoding="utf8")
        with self.ledger.open("a") as stream:
            stream.write(json.dumps(dict(run_id="unit", wave_id="unit", role="hub", phase="reconciled_submission",
                                         assignment_sha256=seal["assignment"]["sha256"])) + "\n")
        return seal["assignment"]

    def test_pending_survives_refresh_until_acknowledged(self):
        from unittest.mock import Mock

        first = self.decision()
        key = first["actions"][0]["key"]
        self.state["metrics"]["observation_id"] = "next"
        latest = self.decision()
        self.assertEqual(first["actions"], latest["actions"])
        operation = Mock(return_value={"pending": "observed"})
        args = dict(source="b" * 40, operation=operation, controller_id="trusted")
        with self.assertRaises(ValueError):
            ctl.apply_action(self.target, first["decision"], key, "PROPOSE_HANDOFF", **args)
        with self.assertRaises(ValueError):
            ctl.apply_action(self.target, latest["decision"], key, "PROPOSE_HANDOFF",
                             **{**args, "controller_id": "other"})
        with patch.object(active_target, "launch_env", return_value={}):
            for _ in range(2):
                self.assertEqual(operation.return_value, ctl.apply_action(
                    self.target, latest["decision"], key, "PROPOSE_HANDOFF", **args))
        operation.assert_called_once()
        self.assertFalse(self.decision()["actions"])

    def test_lack_of_proof_never_authorizes_mutation(self):
        for key in ("review_available", "native_available", "stable_inputs", "verification_capacity"):
            with self.subTest(key=key), patch.dict(self.state["metrics"]):
                self.state["metrics"].pop(key)
                with self.assertRaises(ValueError):
                    self.decision()
        self.state["cards"][0]["eligible"] = False
        with self.assertRaisesRegex(ValueError, "unqualified"):
            self.decision()
        self.state["cards"][0]["eligible"] = True
        with patch.dict(self.context["governor"], state="red"):
            with self.assertRaisesRegex(ValueError, "pressure"):
                self.decision()
        with patch.dict(self.settings["identity"], role="bookkeeping"):
            with self.assertRaises(ValueError):
                self.decision()
        self.state["generation"] = dict(source="e"*40, owners=[
            dict(owner="reports", key="a", status="missing", evidence_ref="proof")])
        with self.assertRaisesRegex(ValueError, "stale generation"):
            self.decision()

    def test_legacy_gate_requires_real_seal_and_live_hold(self):
        from unittest.mock import Mock

        operation = Mock(return_value={"receipt": "sealed"})
        target = active_target.HeldSnapshot(**{**vars(self.target), "revision": ""}, lease_sha256="a" * 64)
        opts = dict(self.context["control"], source="b" * 40, work_id="same", operation=operation)
        with patch.object(active_target, "require_held", return_value={}), patch.object(active_target, "_run"):
            with self.assertRaises(ValueError):
                ctl.apply_legacy(target, **{**opts, "source": "e" * 40})
            with self.assertRaises(ValueError):
                ctl.apply_legacy(target, **{**opts, "controller_id": "worker"})
            for _ in range(2):
                self.assertEqual(operation.return_value, ctl.apply_legacy(target, **opts))
            operation.assert_called_once()
            (self.home / "unit/assignment.json").write_text("{}", encoding="utf8")
            with self.assertRaises(ValueError):
                ctl.apply_legacy(target, **opts)

    def test_public_launch_denies_anonymous_downgrade_and_wrong_root(self):
        with self.assertRaisesRegex(ValueError, "missing current launch authority"):
            hub.launch(self.home, self.artifacts, {}, "pinned", lambda: self.fail("unexpected probe"))
        with self.assertRaisesRegex(ValueError, "location"):
            hub.launch(self.home, self.artifacts, {}, "pinned", lambda: self.fail("unexpected probe"),
                       target=self.target, reference={"placeholder": True}, key="x", controller_id="trusted")

    def test_managed_partition_identity_and_input_proofs(self):
        import hashlib

        spec = self.spec()
        path = self.home / "input"
        path.write_bytes(b"stable")
        row = {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        inputs = {k: row for k in ("native", "native_receipt", "python", "catalog")}
        spec.update(runtime={"inputs": dict(inputs, abi="fixture")}, env={"MTG_CARD_DB": str(path)})
        env = hub_jobs.execution_environment(spec, {"QUORUNE_PINNED_CARD_DB": "stale"}, path)
        self.assertEqual(str(path), env["QUORUNE_PINNED_CARD_DB"])
        compact = hub_jobs.execution_environment(dict(spec, suite="compact"), env, path)
        self.assertNotIn("QUORUNE_PINNED_CARD_DB", compact)
        with self.assertRaises(ValueError):
            hub_jobs.execution_environment(dict(spec, env={"UNTRUSTED": "other"}), env, path)
        path.write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "changed"):
            hub_jobs.execution_environment(spec, env, path)
        hub_jobs.reserve(self.artifacts, spec, {}, managed=True)
        other = dict(spec, execution_id="another", required_selectors=["m.C.other"])
        hub_jobs.reserve(self.artifacts, other, {}, managed=True)
        with self.assertRaises(FileExistsError):
            hub_jobs.reserve(self.artifacts, dict(other, execution_id="again"), {}, managed=True)

    def test_unavailable_authority_supersedes_a_pending_action(self):
        first = self.decision()
        key = first["actions"][0]["key"]
        self.state["metrics"]["review_available"] = False
        with self.assertRaisesRegex(ValueError, "review_available"):
            self.decision()
        with self.assertRaisesRegex(ValueError, "superseded"):
            ctl.authorize_action(self.target, first["decision"], key, "PROPOSE_HANDOFF", source=self.state["source"])

    def test_interruption_recovery_requires_separate_proof(self):
        from unittest.mock import Mock

        planned = self.decision()
        key = planned["actions"][0]["key"]
        op = Mock(side_effect=[OSError("not submitted"), {"id": "observed"}])
        def apply():
            return ctl.apply_action(self.target, planned["decision"], key, "PROPOSE_HANDOFF",
                                    source=self.state["source"], operation=op, controller_id="trusted")
        with patch.object(active_target, "launch_env", return_value={}):
            with self.assertRaises(OSError):
                apply()
            with self.assertRaisesRegex(ValueError, "already started"):
                apply()
            attempt = ctl._execution_id(self.target, key)
            evidence = hub.save(self.artifacts, dict(attempt_id=attempt, reason="provider confirmed no launch",
                                                     outcome="never_started"))
            with self.assertRaisesRegex(ValueError, "unverified"):
                ctl.reconcile_interruption(self.target, attempt_id=attempt, controller_id="trusted",
                                           evidence_ref=evidence, verify=lambda *_: False)
            ctl.reconcile_interruption(self.target, attempt_id=attempt, controller_id="trusted",
                                       evidence_ref=evidence, verify=lambda *_: True)
            self.assertEqual({"id": "observed"}, apply())
            self.assertEqual(2, op.call_count)

    def test_incomplete_zero_exit_allows_an_explicit_terminated_retry(self):
        from unittest.mock import Mock

        spec = self.spec()
        folder = self.artifacts / hub.guard.digest(spec["execution_id"].encode())
        folder.mkdir()
        (folder / "request.json").write_text(json.dumps(spec), encoding="utf8")
        process = Mock()
        process.poll.return_value = 0
        with self.assertRaises(FileNotFoundError):
            hub.finish((process, folder, spec["candidate"], 0), self.artifacts, spec, lambda: self.fail())
        self.assertTrue(json.loads((folder / "terminal.json").read_bytes())["incomplete"])
        retry = dict(spec, execution_id="new", retry=dict(previous=spec["execution_id"], reason="missing sidecar"))
        hub_jobs.reserve(self.artifacts, retry, {}, managed=True)
        with self.assertRaises(FileExistsError):
            hub_jobs.reserve(self.artifacts, dict(retry, execution_id="new-again"), {}, managed=True)

    def test_invalid_observation_and_unavailable_reviewer(self):
        with patch.dict(self.context, observed=dict(provider="openai", model_id="gpt-6.3-astra", effort="low")):
            with self.assertRaisesRegex(ValueError, "mismatched"):
                self.decision()
        self.context["capabilities"]["models"]["gpt-6.3-astra"]["efforts"] = ["high"]
        with self.assertRaisesRegex(ValueError, "review lane"):
            self.decision()

    def test_generation_cannot_cross_source_or_exceed_running_limit(self):
        from campaign_planner import plan_next
        from test_campaign_planner import POLICY

        generation = {"source": "different", "owners": [
            dict(owner="r", key="digest", status="missing", evidence_ref="receipt")]}
        snapshot = dict(cards=[], source="source", generation=generation)
        self.assertEqual([], plan_next(snapshot, POLICY, 1000)["actions"])
        generation["source"] = "source"
        snapshot["metrics"] = {"active_heavy_producers": 1}
        self.assertIn("producer_capacity", plan_next(snapshot, POLICY, 1000)["reasons"])
        generation["owners"][0]["status"] = "running"
        self.assertEqual("WAIT_FOR_EXISTING_OWNER", plan_next(snapshot, POLICY, 1000)["actions"][0]["kind"])

    def test_dispatch_requires_frozen_plan_and_independent_agent(self):
        from test_campaign_guard import Fixture

        f = Fixture(self.artifacts)
        assignment = hub.save(self.artifacts, f.assignment)
        f.plan["assignment_sha256"] = assignment["sha256"]
        plan = hub.save(self.artifacts, f.plan)
        dispatch = dict(f.base, target_revision=self.target.revision, agent_id="reviewer",
                        plan_sha256=plan["sha256"], cohort_id=f.plan["cohort_id"], jobs={
                            row["job_id"]: dict(self.spec(), **row, candidate=f.target)
                            for row in f.plan["jobs"]})
        scope = dict(controller_id="hub", assignment_ref=assignment)
        policy = {"effective": {"reviewer_route": f.plan["reviewer_route"]}}
        def propose():
            state = dict(verification_dispatch=hub.save(self.artifacts, dispatch),
                         frozen_cohort=f.plan["cohort_id"], source=f.target["commit"])
            return ctl._test_actions(self.target, self.artifacts, state, scope, policy)
        jobs = propose()
        self.assertEqual(["RUN_FOCUSED_TEST"] * 2, [row["kind"] for row in jobs])
        with patch.dict(dispatch, agent_id="worker-a"), self.assertRaisesRegex(ValueError, "independent"):
            propose()
        with patch.dict(dispatch, target_revision="wrong"), self.assertRaisesRegex(ValueError, "target"):
            propose()
        with patch.dict(dispatch["jobs"]["focused"], required_selectors=["game::life"]):
            with self.assertRaisesRegex(ValueError, "selection"):
                propose()

    def test_stale_observation_requires_new_measurement(self):
        row = self.decision()
        with patch.object(ctl.time, "time_ns", return_value=10**22):
            with self.assertRaisesRegex(ValueError, "observation expired"):
                ctl.authorize_action(self.target, row["decision"], row["actions"][0]["key"],
                                     "PROPOSE_HANDOFF", source=self.state["source"])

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
