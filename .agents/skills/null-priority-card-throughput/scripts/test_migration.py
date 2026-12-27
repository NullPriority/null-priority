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


def raw_change(path, modes=b":100644 100644", status=b"M"):
    return modes + b" abcdef0 abcdef1 " + status + b"\0" + path + b"\0"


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

    def test_pause_blocks_new_requests_but_keeps_receipts_and_clocks(self):
        import factory
        bound = m.activate(*self.args)
        db = m.database(self.target)
        with patch.object(factory, "_lineage", m.hub_control._lineage):
            factory.set_intake(self.target, True)
            mark = self.ledger.read_bytes()
            factory.set_intake(self.target, True)
            self.assertEqual(mark, self.ledger.read_bytes())
            self.assertEqual(m.current(self.target, db.read()), bound)
            with self.assertRaisesRegex(ValueError, "intake paused"):
                factory.admission(self.target, db.read())
            with self.assertRaisesRegex(ValueError, "fenced"):
                m.factory_fence.permit(self.target, "old")
            factory.set_intake(self.target, False)
            factory.admission(self.target, db.read())
            self.assertEqual(db.read()["binding"], bound)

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

    def upgrade_fixture(self):
        m.activate(*self.args)
        artifacts = self.ledger.parent / "artifacts"
        self.next_review = dict(self.review, invocation_id="new-review", commit="6" * 40,
                                native_sha256=m.hub_evidence.save(artifacts, b"new approval")["sha256"],
                                tests_sha256=m.hub_evidence.save(artifacts, b"new tests")["sha256"])
        self.names = (raw_change(b".agents/skills/null-priority-card-factory/scripts/migration.py")
                      + raw_change(b".agents/skills/null-priority-card-throughput/SKILL.md"))
        self.enterContext(patch.object(m.active_target, "checkout_commit", return_value="6" * 40))

        def git(args, **kwargs):
            if args[2] == "log":
                for flag in ("--full-history", "--root", "--diff-merges=separate", "--no-renames", "--raw", "-z"):
                    self.assertIn(flag, args)
                self.assertEqual("2" * 40 + ".." + "6" * 40, args[-2])
            if args[2] == "diff":
                self.assertEqual(["2" * 40, "6" * 40], args[-2:])
            return {"merge-base": b"", "ls-tree": getattr(self, "retired", b""), "log": self.names, "status": b"", "rev-parse": b"3" * 40,
                    "diff": b"patch"}[args[2]]

        self.enterContext(patch.object(m.subprocess, "check_output", side_effect=git))
        return m.database(self.target)

    def test_upgrade_preserves_authority_claims_and_live_workers(self):
        db = self.upgrade_fixture()

        def running(state):
            state["leases"]["claims"] = {"key": {"ids": ["live-id"]}}
            state["requests"] = {"key": {"source": state["binding"]["source"],
                                         "runtime": {"kind": "working", "receipts": ["r"]}}}

        db.update(running)
        old = db.read()
        new = m.upgrade(self.target, self.next_review)
        receipt = self.ledger.read_bytes()
        self.assertEqual(new, m.upgrade(self.target, self.next_review))
        self.assertEqual(receipt, self.ledger.read_bytes())
        self.assertEqual(new, dict(old["binding"], previous_source="2" * 40, source="6" * 40,
                                   review_sha256=m._digest(self.next_review)))
        self.assertEqual(db.read(), dict(old, binding=new, review=self.next_review,
                                         upgrades=[dict(binding=old["binding"], review=self.review)]))
        db.update(lambda s: s["review"].update(decision="reject"))
        with self.assertRaises(ValueError):
            m.current(self.target, db.read())

    def test_upgrade_restart_after_each_interrupted_write(self):
        db = self.upgrade_fixture()
        with patch.object(m.Journal, "update", side_effect=OSError), self.assertRaises(OSError):
            m.upgrade(self.target, self.next_review)
        with self.assertRaises(ValueError):
            m.current(self.target, db.read())
        with self.assertRaises(ValueError):
            m.upgrade(self.target, dict(self.next_review, invocation_id="different"))
        with patch.object(m.hub_evidence, "record", side_effect=OSError), self.assertRaises(OSError):
            m.upgrade(self.target, self.next_review)
        with self.assertRaises(ValueError):
            m.factory_fence.permit(self.target, "new", factory_author=True)
        self.assertEqual("6" * 40, m.upgrade(self.target, self.next_review)["source"])
        self.assertEqual(1, len(db.read()["upgrades"]))

    def test_upgrade_rejects_scope_drift_unrelated_history_and_stale_proofs(self):
        self.upgrade_fixture()
        before = self.ledger.read_bytes()
        for changed in (dict(effort="high"), dict(reviewer="builder"), dict(invocation_id="invocation"),
                        dict(tests_sha256=self.review["tests_sha256"]),
                        dict(diff_sha256="0" * 64), dict(tests_passed=False), dict(tree="f" * 40)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                m.upgrade(self.target, dict(self.next_review, **changed))
        with patch.dict(os.environ, CODEX_THREAD_ID="other"), self.assertRaises(ValueError):
            m.upgrade(self.target, self.next_review)
        for outside in (b"quorune/game.py", b".agents/skills/null-priority-card-factory-forged/patch.py"):
            with patch.object(self, "names", self.names + raw_change(outside)), self.assertRaises(ValueError):
                m.upgrade(self.target, self.next_review)
        with patch.object(m.subprocess, "check_output", side_effect=m.subprocess.CalledProcessError(1, "git")):
            with self.assertRaises(ValueError):
                m.skill_delta(self.target, "2" * 40, "6" * 40)
        self.write_hold(self.target, started="other")
        with self.assertRaises(ValueError):
            m.upgrade(self.target, self.next_review)
        self.assertEqual(before, self.ledger.read_bytes())

    def test_upgrade_rejects_retired_skill_at_destination(self):
        self.upgrade_fixture()
        self.retired = b"040000 tree abcdef0\t.agents/skills/null-priority-card-factory\0"
        with self.assertRaisesRegex(ValueError, "retired factory tree"):
            m.upgrade(self.target, self.next_review)

    def test_upgrade_includes_reviewed_guides_and_both_sides_of_move(self):
        self.upgrade_fixture()
        family = b".agents/skills/null-priority-card-family-consolidation/"
        for path in (b"AGENTS.md", b"docs/development/agent-workflow.md", b"docs/development/code-health.md",
                     b"docs/extension/card-implementation.md", b"docs/index.md", family + b"SKILL.md",
                     family + b"references/goal-loop.md", family + b"references/mapping.md"):
            self.names += raw_change(path)
        self.names += raw_change(b".agents/skills/null-priority-card-factory/SKILL.md", b":100644 000000", b"D")
        self.names += raw_change(family + b"references/spannercg.md", b":100644 000000", b"D")
        self.names += raw_change(family + b"references/ownership.md", b":000000 100644", b"A")
        m.upgrade(self.target, self.next_review)

    def test_upgrade_blocks_unlisted_guides_modes_and_reverted_drift(self):
        self.upgrade_fixture()
        bad = b"docs/other.md"
        guide = b"docs/index.md"
        family = b".agents/skills/null-priority-card-family-consolidation/"
        for change in (raw_change(b"AGENTS.md.py"), raw_change(family + b"references/other.md"),
                       raw_change(bad, b":100644 000000", b"D") + raw_change(guide, b":000000 100644", b"A"),
                       raw_change(guide, b":100644 000000", b"D") + raw_change(bad, b":000000 100644", b"A"),
                       raw_change(guide, b":100644 100755"), raw_change(guide, b":120000 000000", b"D"),
                       raw_change(guide, b":000000 120000", b"A"),
                       raw_change(b"game.py", b":000000 100644", b"A")
                       + raw_change(b"game.py", b":100644 000000", b"D")):
            with self.subTest(change=change), patch.object(self, "names", change + self.names):
                with self.assertRaisesRegex(ValueError, "outside factory upgrade scope"):
                    m.upgrade(self.target, self.next_review)
