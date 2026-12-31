"""Exercise the real plan, packet and apply gates against a temporary campaign."""
import json
import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch
from uuid import UUID

import bridge
import governor
import hub_evidence as hub
import migration
import test_hub_control
from dispatch import Dispatcher
from journal import Journal
from test_campaign_planner import seal


class BridgeTests(unittest.TestCase):
    def setUp(self):
        f = self.f = test_hub_control.ControllerPaths()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID="trusted"))
        self.enterContext(patch.object(bridge.ctl.active_target, "launch_env", return_value={
            "NULLPRIORITY_TARGET_REVISION": f.target.revision}))
        claims = f.home / "claims.json"
        self.enterContext(patch.object(bridge, "_claims_path", return_value=claims))
        f.context["governor"] = dict(governor.evaluate(25, 20, 80, 0, 2, 10, 1), model_max_add=4)
        f.settings["identity"]["campaign_id"] = f.home.name
        f.settings["run"]["runtime"]["effort"] = "medium"
        f.settings["run"].update(proven_batch_target=2, proven_batch_max=2)
        f.state["cards"] = f.state["cards"][:2]
        prior = seal("deck", status="accepted")
        f.state["handoffs"] = [prior]
        source = f.state["source"]
        ids = [str(UUID(int=i)) for i in (1, 2)]
        writes = ["rules/deck.py"]
        assignment = dict(controller_id="trusted", run_id="unit", cards=[], batches=[
            dict(batch_id="w", worker_id="w", oracle_ids=ids, write_paths=writes)])
        spec = dict(key="assignment", target_revision=f.target.revision, base=source, tree="e" * 40,
                    hub=[], expected={},
                    workers=dict(w=dict(worktree="tree", owner="deck", route="known", paths=writes)),
                    sources={})
        for row, oid in zip(f.state["cards"], ids):
            row["oracle_id"] = oid
            card = dict(oracle_id=oid, faces=[dict(name=oid)])
            data = hub.save(f.artifacts, dict(card=card, rulings=[]))
            diag = hub.save(f.artifacts, dict(oid=oid))
            spec["sources"][oid] = dict(source=str(f.artifacts / data["path"]), source_sha256=data["sha256"],
                                        diagnostic=str(f.artifacts / diag["path"]), diagnostic_head=source,
                                        diagnostic_sha256=diag["sha256"])
            spec["expected"][oid] = {"required": True}
            assignment["cards"].append(dict(oracle_id=oid, worker_id="w", source_sha256=data["sha256"],
                                             material_clauses=["all"], required_tests=["test"]))
        wave = f.home / "assignment"
        wave.mkdir()
        f.context["control"]["wave"] = wave.name
        sealed = dict(claims={writes[0]: "tree"})
        claims.write_text(json.dumps(sealed["claims"]), encoding="utf8")
        for name, obj in (("assignment", assignment), ("contract", spec)):
            sealed[name] = hub.save(f.artifacts, obj)
            (wave / (name + ".json")).write_bytes((f.artifacts / sealed[name]["path"]).read_bytes())
        (wave / "seal.json").write_text(json.dumps(sealed), encoding="utf8")
        f.context["control"]["assignment_ref"] = sealed["assignment"]
        with f.ledger.open("a") as stream:
            stream.write(json.dumps(dict(phase="sealed", wave_id=wave.name, role="hub", run_id="unit",
                batch_id="w", oracle_ids=ids,
                controller_id="trusted", assignment_sha256=sealed["assignment"]["sha256"],
                assignment=sealed["assignment"], contract=sealed["contract"], source=source,
                target_revision=f.target.revision)) + "\n")
            stream.write(json.dumps(dict(phase="factory_transition", factory_mode="active", recorded_ns=1,
                controller_id="trusted", previous="trusted", target_revision=f.target.revision)) + "\n")
        self.evidence = dict(request=f.settings, context=f.context, snapshot=f.state, worker_id="w",
                             observed=1000, predecessor_refs={prior["batch_id"]: hub.save(f.artifacts, prior)})
        self.step = dict(ids=ids, writes=writes)
        self.action = dict(role="author", key="k", lane="lane", kind="spawn", source=source, lease_key="k",
                           requested_model="gpt-6.3-astra", requested_effort="medium",
                           index=0, portfolio=dict(owner="deck", route="known", source=source,
                                                   checkpoints=[self.step]))
        self.journal = Journal(f.home / "journal")
        self.reserve()

    def reserve(self):
        def add(state):
            requests = state.setdefault("requests", {})
            action = self.action
            runtime = {k: action[k] for k in ("key", "role", "lane", "requested_model", "requested_effort")}
            operation = "spawn_requested" if action["kind"] == "spawn" else "continued"
            runtime.update(kind=operation, operation=operation, at="2026-01-01T00:00:00Z",
                           requested_at="2026-01-01T00:00:00Z")
            requests[action["key"]] = dict(action, number=len(requests.keys() | {action["key"]}), runtime=runtime)
            leases = state.setdefault("leases", dict(claims={}, rejected={}))
            claim = {k: action[k] for k in ("lane", "portfolio", "index", "source")}
            leases["claims"][action["lease_key"]] = dict(claim, unresolved=[], seals=[])
        self.journal.update(add)

    def admit(self):
        return bridge.admit(self.f.target, self.action, self.evidence, journal=self.journal)

    def upgrade(self):
        f = self.f
        old, new = self.action["source"], "d" * 40
        self.action["source"] = self.action["portfolio"]["source"] = f.state["source"] = new
        f.commit.return_value = new
        self.reserve()
        tree = f.home / "tree"
        tree.mkdir()
        self.evidence["worktree"] = str(tree)
        self.worker = {"HEAD": new, "--git-common-dir": str(f.home), "--show-toplevel": str(tree),
                       "--untracked-files=all": ""}
        self.delta = {"ls-tree": b"", "log": b":100644 100644 abcdef0 abcdef1 M\0.agents/skills/null-priority-card-throughput/scripts/bridge.py\0",
                      "merge-base": b"", "rev-parse": b"e" * 40, "status": b"",
                      "--name-only": b"", "--binary": b"skill changes"}

        def git(target, *args):
            result = self.delta[args[1] if args[0] == "diff" else args[0]]
            if result is None:
                raise ValueError("unverified ancestry")
            return result

        def probe(path, *args):
            return str(f.home) if path == f.target.workspace else self.worker[args[-1]]

        @contextmanager
        def exclusive(_hold):
            self.assertFalse(self.locked)
            self.locked = True
            try:
                yield
            finally:
                self.locked = False

        self.locked = False
        self.enterContext(patch.object(bridge.ctl.active_target, "writer_lease", exclusive))
        self.enterContext(patch.object(bridge.ctl.active_target, "_run", probe))
        self.enterContext(patch.object(migration, "_git", git))
        self.enterContext(patch.object(migration, "database", return_value=self.journal))
        (f.home / "consolidation.json").write_bytes(b"hold")
        review = dict(commit=new, diff_sha256=bridge.guard.digest(self.delta["--binary"]))
        binding = dict(controller="trusted", revision=f.target.revision, source=new, previous_source=old,
                       head_sha=f.target.head_sha, lease_sha256=bridge.guard.digest(b"hold"),
                       review_sha256=migration._digest(review))
        self.journal.update(lambda state: state.update(binding=binding, review=review))
        with f.ledger.open("a") as stream:
            stream.write(json.dumps(dict(phase="controller_handover", factory_mode="active",
                controller_id="trusted", previous="trusted", target_revision=f.target.revision,
                lease_sha256=binding["lease_sha256"], binding_sha256=migration._digest(binding),
                recorded_ns=2)) + "\n")

    def test_new_worktree_uses_reviewed_source_without_relabeling_original_diagnostics(self):
        self.upgrade()
        receipt = self.admit()
        self.assertEqual(receipt["source"], "d" * 40)
        self.assertEqual(receipt["upgrade"]["sealed_source"], "b" * 40)
        self.assertEqual(receipt["upgrade"]["diagnostic_head"], "b" * 40)
        packet = bridge.guard.artifact(self.f.artifacts, receipt["packet"], True)
        self.assertEqual(packet["contract"]["reservation"]["upgrade"], receipt["upgrade"])
        self.assertEqual(receipt, bridge.recover(self.f.target, self.journal.read()["requests"]["k"]))

    def test_upgrade_rejects_unverified_changes_and_dirty_or_unrelated_worker(self):
        self.upgrade()
        for fields, changes in [
            (self.delta, {"log": self.delta["log"] + b":100644 100644 abcdef0 abcdef1 M\0quorune/card.py\0"}),
            (self.delta, {"merge-base": None}), (self.delta, {"--binary": b"unreviewed"}),
            (self.delta, {"status": b"dirty"}), (self.delta, {"--name-only": b"rules/deck.py"}),
            (self.worker, {"HEAD": "b" * 40}), (self.worker, {"--untracked-files=all": "dirty"}),
            (self.worker, {"--git-common-dir": "different"}),
        ]:
            with self.subTest(changes), patch.dict(fields, changes), self.assertRaises(ValueError):
                self.admit()
        self.journal.update(lambda state: state["binding"].pop("review_sha256"))
        with self.assertRaises(ValueError):
            self.admit()
        self.assertNotIn("action_started", self.f.ledger.read_text(encoding="utf8"))

    def test_upgrade_never_rebases_a_started_assignment(self):
        self.upgrade()
        with self.f.ledger.open("a") as stream:
            stream.write(json.dumps(dict(phase="author_started", wave_id="assignment", run_id="unit")) + "\n")
        with self.assertRaisesRegex(ValueError, "already used"):
            self.admit()

    def test_upgrade_requires_original_diagnostics_before_planning(self):
        self.upgrade()
        spec = bridge.guard.decode((self.f.home / "assignment" / "contract.json").read_bytes())
        info = spec["sources"][self.step["ids"][0]]
        (self.f.artifacts / info["diagnostic_sha256"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed card evidence"):
            self.admit()
        self.assertNotIn("planning", self.f.ledger.read_text(encoding="utf8"))

    def reject(self, receipt, *, release=True, refusal_key=None):
        key = self.action["key"]
        self.journal.update(lambda s: s["requests"][key].update(authorization=receipt))
        operator = Dispatcher(self.journal, {})
        source = "spawn_agent" if self.action["kind"] == "spawn" else "followup_task"
        event = dict(key=key, lane="lane", role="author", at="2026-01-01T00:00:05Z")
        operator.observe(dict(event, kind="rejected", reason="native limit", observation_source=source))
        if release:
            ref = hub.save(self.f.artifacts, dict(kind="rejected", key=refusal_key or key, controller="trusted"))
            operator.observe(dict(event, kind="released", receipt=dict(key=key, rejected=ref["sha256"])))
        self.action.update(key=key + "r", kind="spawn")
        if not self.action["index"]:
            self.action["lease_key"] = self.action["key"]
        self.reserve()

    def test_retry_requires_verified_release_and_each_rejection_creates_one_episode(self):
        first = self.admit()
        self.reject(first)
        second = self.admit()
        self.assertNotEqual(first["approved_action"], second["approved_action"])
        with self.assertRaises(ValueError):
            self.admit()
        self.reject(second)
        third = self.admit()
        self.assertNotEqual(second["approved_action"], third["approved_action"])

    def test_continuation_rejection_retains_original_lease(self):
        self.action.update(index=1, kind="continue", lease_key="original")
        self.action["portfolio"]["checkpoints"].insert(0, dict(ids=["prior"], writes=["prior.py"]))
        self.reserve()
        first = self.admit()
        self.reject(first)
        retry = self.admit()
        self.assertEqual(retry["lease_key"], "original")
        self.assertNotEqual(first["approved_action"], retry["approved_action"])

    def test_no_retry_on_unreleased_or_uncertain_approval(self):
        self.reject(self.admit(), release=False)
        with self.assertRaisesRegex(ValueError, "rejection and release"):
            self.admit()
        self.journal.update(lambda s: s["requests"]["k"]["runtime"].update(kind="uncertain"))
        with self.assertRaisesRegex(ValueError, "rejection and release"):
            self.admit()

    def test_different_native_refusal_never_reopens_approval(self):
        self.reject(self.admit(), refusal_key="other")
        with self.assertRaisesRegex(ValueError, "wrong factory rejection"):
            self.admit()

    def test_recover_unpinned_approval_only_while_current(self):
        row = self.journal.read()["requests"]["k"]
        self.assertIsNone(bridge.recover(self.f.target, row))
        receipt = self.admit()
        with self.assertRaisesRegex(ValueError, "recover or reconcile"):
            self.admit()
        self.assertEqual(receipt, bridge.recover(self.f.target, row))
        self.f.commit.return_value = "a" * 40
        with self.assertRaisesRegex(ValueError, "stale"):
            bridge.recover(self.f.target, row)

    def test_wrong_author_runtime_never_consumes_approval(self):
        self.f.settings["run"]["runtime"]["effort"] = "high"
        with self.assertRaisesRegex(ValueError, "author runtime"):
            self.admit()
        self.assertNotIn("action_started", self.f.ledger.read_text(encoding="utf8"))

    def test_matching_high_request_cannot_start_new_approval(self):
        self.action["requested_effort"] = "high"
        self.reserve()
        self.f.settings["run"]["runtime"]["effort"] = "high"
        with self.assertRaisesRegex(ValueError, "author runtime"):
            self.admit()
        self.assertNotIn("action_started", self.f.ledger.read_text(encoding="utf8"))

    def test_real_hub_records_exact_author_packet_once(self):
        receipt = self.admit()
        packet = bridge.guard.artifact(self.f.artifacts, receipt["packet"], True)
        self.assertEqual([c["oracle_id"] for c in packet["cards"]], self.step["ids"])
        self.assertEqual(packet["contract"]["claims"], self.step["writes"])
        self.assertEqual(receipt["predecessor_refs"], self.evidence["predecessor_refs"])
        with self.assertRaises(ValueError):
            self.admit()
        self.assertEqual([r["phase"] for r in bridge.ctl._rows(self.f.ledger)
                          if r["phase"].startswith("action_")], ["action_started", "action_done"])

    def test_wrong_worker_scope_source_or_predecessor_never_applied(self):
        for obj, changes in [(self.evidence, dict(worker_id="other")), (self.action, dict(source="a" * 40)),
                             (self.step, dict(ids=self.step["ids"][:1])), (self.step, dict(writes=["x"])),
                             (self.evidence, dict(predecessor_refs={}))]:
            with self.subTest(changes), patch.dict(obj, changes), self.assertRaises(ValueError):
                self.admit()
        self.assertNotIn("action_started", self.f.ledger.read_text(encoding="utf8"))

    def test_rejects_changed_packet_and_incorrectly_bound_predecessor(self):
        with patch.dict(self.evidence, predecessor_refs={"batch-deck": hub.save(self.f.artifacts, {})}):
            with self.assertRaisesRegex(ValueError, "predecessor"):
                self.admit()
        make_packet = bridge.ctl.handoff_packet

        def truncate(*args, **kwargs):
            packet = make_packet(*args, **kwargs)
            packet["cards"].pop()
            return packet

        with patch.object(bridge.ctl, "handoff_packet", truncate), self.assertRaisesRegex(ValueError, "packet"):
            self.admit()
        self.assertNotIn("action_started", self.f.ledger.read_text(encoding="utf8"))

    def test_claim_transfer_before_apply_requires_reconciliation(self):
        make_packet = bridge.ctl.handoff_packet

        def transfer(*args, **kwargs):
            packet = make_packet(*args, **kwargs)
            (self.f.home / "claims.json").write_text("{}", encoding="utf8")
            return packet

        with patch.object(bridge.ctl, "handoff_packet", transfer), self.assertRaisesRegex(ValueError, "claims"):
            self.admit()
        self.assertEqual(list(bridge.ctl._rows(self.f.ledger))[-1]["phase"], "action_started")
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            bridge.recover(self.f.target, self.journal.read()["requests"]["k"])
