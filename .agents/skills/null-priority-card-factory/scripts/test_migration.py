"""Crash, fencing and stale evidence tests on a private synthetic ledger."""
from contextlib import nullcontext
from dataclasses import replace
import json
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import migration as m


class MigrationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.target = m.active_target.Snapshot(campaign_root=str(root), workspace=str(root), revision="a" * 32,
                                               head_sha="1" * 40, repo="test", pr=17, branch="topic",
                                               base_branch="main", base_sha="0" * 40)
        self.ledger, self.hold = root / "phase.jsonl", root / "consolidation.json"
        self.claims = root / "claims.json"
        self.claims.write_bytes(b'{"a.py":"existing"}')
        self.write_hold(self.target)
        self.ledger.write_bytes(json.dumps(dict(phase="controller_handover", role="hub", controller_id="old",
                                                 target_revision=self.target.revision)).encode() + b"\n")
        artifacts = root / "artifacts"
        artifacts.mkdir()
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID="new"))
        self.enterContext(patch.object(m.hub_control, "_lineage", return_value=(artifacts, self.ledger, self.hold)))
        self.enterContext(patch.object(m, "_claims_path", return_value=self.claims))
        self.enterContext(patch.object(m.active_target, "writer_lease", side_effect=lambda hold: nullcontext()))
        self.enterContext(patch.object(m.active_target, "require_current"))
        self.enterContext(patch.object(m.active_target, "checkout_commit", return_value="2" * 40))

        def git(args, **kwargs):
            return {"status": b"", "rev-parse": b"3" * 40, "diff": b"patch"}[args[2]]

        self.enterContext(patch.object(m.subprocess, "check_output", side_effect=git))
        self.review = dict(model="gpt-6.3-astra", effort="medium", reviewer="reviewer", authors=["builder"],
                           invocation_id="invocation", decision="approve", tests_passed=True, commit="2" * 40,
                           tests_sha256=m.hub_evidence.save(artifacts, b"tests")["sha256"],
                           native_sha256=m.hub_evidence.save(artifacts, b"review")["sha256"],
                           tree="3" * 40, diff_sha256=m.guard.digest(b"patch"))
        session = datetime.now(UTC) - timedelta(hours=1)
        author_start = (session + timedelta(minutes=1)).isoformat()
        self.history = [dict(kind="hold", ids=["old-id"], at=author_start)]
        self.args = [self.target, self.inventory(), m.resolve({}, {}), self.review,
                     session.isoformat(), author_start, self.history]

    def write_hold(self, target, started="original"):
        self.hold.write_text(json.dumps(dict(base=target.head_sha, startedUtc=started, pr=target.pr)))

    def checkpoint(self, target, *, submitted=True):
        if submitted:
            m.hub_evidence.record(self.ledger, dict(run_id="fixture", wave_id="delivery", cohort_id="one",
                                  batch_id="hub", role="hub", attempt_id="test"), "submitted",
                                  commit=target.head_sha, tree="3" * 40)
        m.active_target._record(self.ledger, "fixture", m.active_target.ADVANCED, target,
                                previous_head=self.target.head_sha)

    def inventory(self):
        data = self.ledger.read_bytes()
        return dict(protected_ids=["old-id"], protected_writes=["a.py"],
                    previous_controller=m.factory_fence.authority(self.ledger)["controller_id"],
                    ledger_bytes=len(data), ledger_sha256=m.guard.digest(data),
                    claims_sha256=m.guard.digest(self.claims.read_bytes()),
                    lease_sha256=m.guard.digest(self.hold.read_bytes()),
                    checks=dict(workers=True, jobs=True, seals=True, handoffs=True, claims=True,
                                frozen=True, previous_stopped=True))

    def test_activate_once_and_preserve_history_and_exclusions(self):
        prefix = self.ledger.read_bytes()
        binding = m.activate(*self.args)
        self.assertEqual(binding, m.activate(*self.args))
        self.assertTrue(self.ledger.read_bytes().startswith(prefix))
        self.assertEqual(3, len(self.ledger.read_bytes().splitlines()))
        state = m.database(self.target).read()
        self.assertEqual(binding, m.current(self.target, state))
        self.assertEqual(["hold", "migration"], [event["kind"] for event in state["events"]])
        self.assertEqual(self.args[4], binding["session_start"])
        self.assertEqual({"ids": ["old-id"], "writes": ["a.py"]}, state["leases"]["inherited"])
        with self.assertRaises(ValueError):
            m.factory_fence.permit(self.target, "old")
        with patch.dict(os.environ, CODEX_THREAD_ID="other"), self.assertRaises(ValueError):
            m.current(self.target, state)
        self.hold.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            m.current(self.target, state)

    def test_crash_before_or_after_journal_write_keeps_both_dispatchers_fenced(self):
        with patch.object(m.Journal, "update", side_effect=OSError), self.assertRaises(OSError):
            m.activate(*self.args)
        for factory in (True, False):
            with self.assertRaises(ValueError):
                m.factory_fence.permit(self.target, "new", factory_author=factory)
        with patch.object(m.hub_evidence, "record", side_effect=OSError), self.assertRaises(OSError):
            m.activate(*self.args)
        with patch.dict(self.review, invocation_id="changed"), self.assertRaises(ValueError):
            m.activate(*self.args)
        m.activate(*self.args)
        self.assertEqual(2, len(m.database(self.target).read()["events"]))

    def test_new_observations_require_fresh_reconciliation_before_rollback(self):
        with patch.object(m.Journal, "update", side_effect=OSError), self.assertRaises(OSError):
            m.activate(*self.args)
        with self.ledger.open("ab") as stream:
            stream.write(b'{"phase":"new_observation"}\n')
        with self.assertRaises(ValueError):
            m.activate(*self.args)
        m.rollback(self.target, self.inventory())
        self.assertEqual("legacy", m.factory_fence.permit(self.target, "new")["factory_mode"])

    def test_invalid_review_clock_and_claims_cannot_fence_legacy(self):
        before = self.ledger.read_bytes()
        for change in (dict(effort="high"), dict(reviewer="builder"), dict(tests_passed=1),
                       dict(diff_sha256="0" * 64), dict(native_sha256=self.review["tests_sha256"])):
            with self.subTest(change=change), patch.dict(self.review, change), self.assertRaises(ValueError):
                m.activate(*self.args)
        for change in (dict(protected_writes=[]), dict(previous_controller="wrong"), dict(checks={}),
                       dict(claims_sha256="0" * 64), dict(ledger_bytes=1), dict(lease_sha256="0" * 64)):
            with self.subTest(change=change), patch.dict(self.args[1], change), self.assertRaises(ValueError):
                m.activate(*self.args)
        self.args[4] = "2999-02-02T00:01:00Z"
        with self.assertRaises(ValueError):
            m.activate(*self.args)
        self.assertEqual(before, self.ledger.read_bytes())

    def test_only_reconciled_quiescent_rollback_and_interrupted_recovery(self):
        m.activate(*self.args)
        db = m.database(self.target)
        db.update(lambda s: s.update(requests={"first": {"runtime": {"kind": "uncertain"}}}))
        with self.assertRaises(ValueError):
            m.rollback(self.target, self.inventory())
        db.update(lambda s: s["requests"]["first"]["runtime"].update(kind="released"))
        with patch.object(m.Journal, "update", side_effect=OSError), self.assertRaises(OSError):
            m.rollback(self.target, self.inventory())
        with self.assertRaises(ValueError):
            m.current(self.target, db.read())
        m.rollback(self.target, self.inventory())
        self.assertTrue(db.read()["rolled_back"])
        self.assertIn("first", db.read()["requests"])
        self.assertEqual("legacy", m.factory_fence.permit(self.target, "new")["factory_mode"])

    def test_normal_push_rebinds_only_the_hold_and_head_preserving_running_workers(self):
        binding = m.activate(*self.args)
        db = m.database(self.target)
        db.update(lambda s: s.update(requests={"worker": {"source": self.target.head_sha,
                  "runtime": {"kind": "working", "receipts": ["receipt"]}}}))
        before = db.read()
        for sha in ("4" * 40, "5" * 40):
            target = replace(self.target, head_sha=sha)
            self.write_hold(target)
            with self.assertRaises(ValueError):
                m.current(target, db.read())
            self.checkpoint(target)
            with patch.object(m.active_target, "_run", return_value="3" * 40):
                updated = m.advance(target)
            self.assertEqual(dict(binding, head_sha=sha, lease_sha256=m.guard.digest(self.hold.read_bytes())), updated)
            self.assertEqual(dict(before, binding=updated), db.read())
            receipt = self.ledger.read_bytes()
            self.assertEqual(updated, m.advance(target))
            self.assertEqual(receipt, self.ledger.read_bytes())
            self.target = target

    def test_rebind_requires_exact_authority_submission_and_target_checkpoint(self):
        m.activate(*self.args)
        target = replace(self.target, head_sha="4" * 40)
        self.write_hold(target)
        with self.assertRaisesRegex(ValueError, "missing same-PR"):
            m.advance(target)
        self.checkpoint(target, submitted=False)
        with patch.object(m.active_target, "_run", return_value="3" * 40), self.assertRaisesRegex(
                ValueError, "matching hub"):
            m.advance(target)
        with patch.dict(os.environ, CODEX_THREAD_ID="other"), self.assertRaises(ValueError):
            m.advance(target)
        for changed in (replace(target, pr=18), replace(target, base_sha="e" * 40)):
            with self.assertRaisesRegex(ValueError, "replacement"):
                m.advance(changed)
        self.write_hold(target, started="replacement")
        with self.assertRaisesRegex(ValueError, "replacement"):
            m.advance(target)

    def test_interrupted_advance_remains_fenced_until_durable_handover(self):
        m.activate(*self.args)
        target = replace(self.target, head_sha="4" * 40)
        self.write_hold(target)
        self.checkpoint(target)
        with patch.object(m.active_target, "_run", return_value="3" * 40):
            with patch.object(m.Journal, "update", side_effect=OSError), self.assertRaises(OSError):
                m.advance(target)
            with self.assertRaises(ValueError):
                m.factory_fence.permit(target, "new", factory_author=True)
            with patch.object(m.hub_evidence, "record", side_effect=OSError), self.assertRaises(OSError):
                m.advance(target)
            with self.assertRaises(ValueError):
                m.current(target, m.database(target).read())
            self.assertEqual(target.head_sha, m.advance(target)["head_sha"])
