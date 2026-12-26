"""Private fixture storage only. No Git, GitHub, registry or campaign commands."""
import contextlib
from dataclasses import FrozenInstanceError
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import active_target as target


HEAD = "a" * 40
BASE = "b" * 40
REPO = "Example/project"
BRANCH = "delivery/next"


class Memory:
    def __init__(self):
        self.values = dict.fromkeys(target.KEYS.values())
        self.local = {"User": {}, "Process": {}}
        self.writes = []
        self.denied = None

    def read(self, scope):
        return (self.values if scope == "Machine" else self.local[scope]).copy()

    def write(self, name, value):
        if len(self.writes) == self.denied:
            raise PermissionError("simulated registry denial")
        self.writes.append(name)
        self.values[name] = value


def observe(fields, hold):
    return dict(pr=hold["pr"], base_branch=hold["default"], head_sha=hold["base"], base_sha=BASE)


def read_child():
    data = json.load(sys.stdin)
    store = Memory()
    store.values = data["machine"]
    current = target.resolve(store=store, probe=observe)
    print(json.dumps([current.branch, current.revision, os.environ[target.KEYS["branch"]]]))


class ActiveTargetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / "controller"
        self.campaign = self.root / "campaign"
        self.workspace.mkdir()
        self.campaign.mkdir()
        self.lease = self.root / "consolidation.json"
        self.lock = self.root / "refresh.lock"
        self.lock.touch()
        self.ledger = self.campaign / "phase.jsonl"
        self.original = b'{"run_id":"fixture","phase":"sealed","source":"old","obligations":["test"]}\n'
        self.ledger.write_bytes(self.original)
        self.hold = dict(branch=BRANCH, pr=14, base=HEAD, default="stable",
                         startedUtc="2026-01-01T01:02:03Z", localBranch="private/consolidate-14-session")
        (self.root / "Integration.ps1").touch()
        (self.root / "source.json").write_text(json.dumps(dict(
            pr=14, branch=BRANCH, source=HEAD, default="stable")), encoding="utf8")
        self.save_hold()
        self.fields = dict(repo=REPO, branch=BRANCH, workspace=str(self.workspace), campaign_root=str(self.campaign))
        self.store = Memory()
        self.opts = dict(store=self.store, probe=observe)
        self.enterContext(contextlib.chdir(self.workspace))
        self.enterContext(patch.dict(os.environ, {"CI": "", "GITHUB_ACTIONS": "", "GITHUB_EVENT_PATH": ""}))
        self.enterContext(patch.object(target, "WindowsStore", return_value=self.store))

    def save_hold(self):
        self.lease.write_text(json.dumps(self.hold), encoding="utf8")

    def test_explicit_hold_follows_verified_hub_push_without_retargeting_a_seal(self):
        previous = target.resolve_held(self.fields, **self.opts)
        self.store.denied = 0
        with self.assertRaises(PermissionError):
            self.set_target()
        pending = self.events()[-1]
        new, tree = "c" * 40, "d" * 40
        self.hold["base"] = new
        self.save_hold()
        event = dict(phase="submitted", role="hub", batch_id="hub", commit=new,
                     tree=tree, recorded_ns=pending["recorded_ns"] + 1)

        def add(**changes):
            with self.ledger.open("a", encoding="utf8") as rows:
                rows.write(json.dumps({**event, **changes}) + "\n")

        with patch.object(target, "_run", return_value=tree) as git:
            for mismatch in ({"role": "author"}, {"tree": HEAD}, {"recorded_ns": 0}):
                add(**mismatch)
                with self.assertRaisesRegex(target.TargetError, "matching hub"):
                    target.resolve_held(self.fields, **self.opts)
            add()
            original = self.ledger.read_bytes()
            updated = target.resolve_held(self.fields, **self.opts)
            self.assertEqual((new, ""), (updated.head_sha, updated.revision))
            self.assertEqual(HEAD, previous.head_sha)
            git.assert_any_call(str(self.workspace), "git", "--no-optional-locks",
                                "merge-base", "--is-ancestor", HEAD, new)
            git.assert_any_call(str(self.workspace), "git", "--no-optional-locks",
                                "merge-base", "--is-ancestor", new, "HEAD")
            with patch.object(target, "live_probe", side_effect=observe):
                with self.assertRaises(target.TargetError):
                    target.require_held(previous)
            with self.assertRaises(target.TargetError):
                target.resolve(**self.opts)
            git.side_effect = target.TargetError("not a descendant")
            with self.assertRaisesRegex(target.TargetError, "descendant"):
                target.resolve_held(self.fields, **self.opts)
        self.assertEqual(original, self.ledger.read_bytes())
        self.assertFalse(self.store.writes)

    def test_held_legacy_scope_has_no_machine_revision_and_never_uses_pending_as_authority(self):
        held = target.resolve_held(self.fields, **self.opts)
        self.assertFalse(held.revision)
        with self.assertRaises(target.TargetError):
            held.child_env()
        self.store.denied = 0
        with self.assertRaises(PermissionError):
            self.set_target()
        saved = self.ledger.read_bytes()
        self.assertEqual(held, target.resolve_held(self.fields, **self.opts))
        with self.assertRaises(target.TargetError):
            target.resolve(**self.opts)
        with self.assertRaises(target.TargetError):
            target.resolve_held({"workspace": str(self.workspace)}, **self.opts)
        with patch.object(target, "live_probe", side_effect=observe):
            env = target.require_held(held)
            self.assertNotIn(target.KEYS["revision"], env)
            self.assertEqual(BRANCH, env[target.KEYS["branch"]])
        self.store.values[target.KEYS["branch"]] = BRANCH
        with self.assertRaises(target.TargetError):
            target.resolve_held(self.fields, **self.opts)
        self.store.values[target.KEYS["branch"]] = None
        with self.assertRaises(target.TargetError):
            target.resolve_held(self.fields, store=self.store,
                                probe=lambda f, h: dict(observe(f, h), base_sha="d" * 40))
        self.assertEqual(saved, self.ledger.read_bytes())
        self.assertFalse(self.store.writes)

    def set_target(self):
        return target.update(overrides=self.fields, reconciled_head=self.hold["base"], **self.opts)

    def recover(self):
        return target.update(recover=True, reconciled_head=self.hold["base"], ledger=self.ledger, **self.opts)

    def events(self):
        return [json.loads(row) for row in self.ledger.read_bytes().splitlines()]

    def test_missing_conflicts_override_and_immutable_launch(self):
        self.assertEqual(set(target.KEYS.values()), set(target.inspect()["missing"]))
        with self.assertRaises(target.TargetError):
            target.resolve(**self.opts)
        preview = target.resolve(overrides=self.fields, **self.opts)
        with self.assertRaises(target.TargetError):
            preview.child_env()
        self.assertEqual(self.ledger.read_bytes(), self.original)
        key = target.KEYS["branch"]
        self.store.local = {"User": {key: "different"}, "Process": {key: "old"}}
        snap = self.set_target()
        self.assertEqual(self.store.writes, list(target.KEYS.values()))
        self.assertEqual(target.resolve(**self.opts), snap)
        self.assertEqual(target.inspect()["conflicts"], {"User": [key], "Process": [key]})
        self.assertEqual(self.store.local["User"][key], "different")
        self.assertEqual(self.store.local["Process"][key], "old")
        with self.assertRaises(FrozenInstanceError):
            snap.branch = "old"
        old = {key.lower(): "old", "OTHER": "keep"}
        child = target.launch_env(snap, old, **self.opts)
        self.assertEqual(child[key], BRANCH)
        self.assertNotIn(key.lower(), child)
        self.assertEqual(old[key.lower()], "old")
        self.assertEqual(child["OTHER"], "keep")
        self.assertEqual(self.set_target(), snap)
        self.assertEqual([e["phase"] for e in self.events()], ["sealed", target.PENDING, target.COMMITTED])

    def test_interruption_and_permission_denial_at_every_write(self):
        for offset in range(5):
            with self.subTest(offset=offset):
                self.ledger.write_bytes(self.original)
                self.store = Memory()
                self.opts["store"] = self.store
                self.store.denied = offset
                with self.assertRaises(PermissionError):
                    self.set_target()
                pending = self.events()[-1]
                self.assertEqual(target.PENDING, pending["phase"])
                self.assertEqual(pending["target"]["pr"], 14)
                self.assertIsNone(self.store.values[target.KEYS["revision"]])
                with self.assertRaises(target.TargetError):
                    target.resolve(**self.opts)
                with self.assertRaises(target.TargetError):
                    self.set_target()
                self.store.denied = None
                current = self.recover()
                self.assertEqual(current.revision, pending["attempt_id"])
                self.assertEqual(self.recover(), current)
                self.assertEqual(self.store.writes, list(target.KEYS.values()))
                self.assertEqual(len(self.events()), 3)
                self.assertTrue(self.ledger.read_bytes().startswith(self.original))

    def test_marker_without_ledger_commit_and_tampered_tuple(self):
        emit = target._record

        def fault(*args, **kwargs):
            if args[2] == target.COMMITTED:
                raise OSError("fixture stops after revision")
            emit(*args, **kwargs)

        with patch.object(target, "_record", side_effect=fault), self.assertRaises(OSError):
            self.set_target()
        self.assertTrue(self.store.values[target.KEYS["revision"]])
        with self.assertRaisesRegex(target.TargetError, "Interrupted"):
            target.resolve(**self.opts)
        snap = self.recover()
        self.assertEqual(snap, target.resolve(**self.opts))
        self.assertEqual(len(self.store.writes), 5)
        self.store.values[target.KEYS["revision"]] = "c" * 32
        with self.assertRaises(target.TargetError):
            target.resolve(**self.opts)

    def test_readback_mismatch_or_divergence_does_not_commit(self):
        with patch.object(self.store, "write"), self.assertRaisesRegex(target.TargetError, "readback"):
            self.set_target()
        self.store.values[target.KEYS["branch"]] = "unexpected"
        with self.assertRaisesRegex(target.TargetError, "Unrelated"):
            self.recover()
        self.assertEqual(self.events()[-1]["phase"], target.PENDING)
        self.assertIsNone(self.store.values[target.KEYS["revision"]])

    def test_explicit_fields_cannot_mask_machine_drift_or_private_worktree(self):
        initial = self.set_target()
        self.store.values[target.KEYS["branch"]] = "wrong"
        with self.assertRaises(target.TargetError):
            target.require_current(initial, **self.opts)
        restored = self.set_target()
        self.assertNotEqual(initial.revision, restored.revision)
        self.assertEqual(restored.machine(), self.store.values)
        self.assertEqual(restored, target.resolve(**self.opts))
        (self.root / "source.json").write_text("{}", encoding="utf8")
        with self.assertRaises(target.TargetError):
            target.resolve(store=self.store)

    def test_rollover_preserves_jobs_and_rejects_stale_mutation(self):
        old = self.set_target()
        preserved = self.ledger.read_bytes()
        self.hold.update(branch="next/successor", pr=15, localBranch="private/consolidate-15-session", base="d"*40)
        self.save_hold()
        with self.assertRaises(target.TargetError):
            target.require_current(old, **self.opts)
        self.fields["branch"] = self.hold["branch"]
        with self.assertRaisesRegex(target.TargetError, "Reconcile"):
            target.update(overrides=self.fields, reconciled_head=HEAD, **self.opts)
        new = self.set_target()
        self.assertEqual((15, self.fields["branch"]), (new.pr, new.branch))
        self.assertNotEqual(old.revision, new.revision)
        self.assertEqual(self.events()[-2]["previous"], old.machine())
        self.assertTrue(self.ledger.read_bytes().startswith(preserved))
        with self.assertRaises(target.TargetError):
            target.launch_env(old, **self.opts)
        self.assertEqual(self.events()[0]["obligations"], ["test"])
        self.assertEqual(old.branch, BRANCH)

    def test_worker_invalid_paths_held_lock_and_stale_lease(self):
        with contextlib.chdir(self.root), self.assertRaises(target.TargetError):
            self.set_target()
        with target.writer_lease(self.lease), self.assertRaises(OSError):
            self.set_target()
        for changes in ({"campaign_root": "."}, {"campaign_root": str(self.workspace)},
                        {"workspace": str(self.campaign)}, {"repo": "https://example.invalid"},
                        {"branch": "private/worker"}, {"branch": "bad..name"}, {"branch": "x/.foo"},
                        {"branch": "a//b"}, {"branch": "a.lock"}, {"branch": "a:b"}, {"branch": "refs/heads/x"}):
            with self.subTest(changes=changes), self.assertRaises(target.TargetError):
                target.update(overrides={**self.fields, **changes}, reconciled_head=HEAD, **self.opts)
        for bad in (dict(ledger=self.lease), dict(lease=self.ledger)):
            with self.assertRaises(target.TargetError):
                target.update(overrides=self.fields, reconciled_head=HEAD, **bad, **self.opts)
        self.hold.update(base="c" * 40)
        self.save_hold()
        with self.assertRaises(target.TargetError):
            target.update(overrides=self.fields, reconciled_head=HEAD, **self.opts)
        self.assertFalse(self.store.writes)
        self.assertEqual(self.ledger.read_bytes(), self.original)

    def test_live_readonly_probes_reject_wrong_repo_refs_fork_and_multiple_prs(self):
        remote = {"id": target.REPOSITORY_ID, "default_branch": "stable", "full_name": REPO}
        base = {"ref": "stable", "repo": remote, "sha": BASE}
        head = {"ref": BRANCH, "repo": remote, "sha": HEAD}
        author = next(iter(target.AUTHORS))
        pull = dict(state="open", number=14, base=base, head=head, user=dict(id=author, login=target.AUTHORS[author]))
        good = {"remote": "https://github.com/" + REPO + ".git", "pulls": [[pull]],
                "ref": HEAD, "workspace": str(self.workspace), "metadata": remote}

        def validate(**edits):
            values = {**good, **edits}

            def run(cwd, cmd, *args):
                if cmd == "gh":
                    self.assertIn("GET", args)
                    return json.dumps(values["pulls"] if "/pulls?" in args[-1] else values["metadata"])
                self.assertEqual(cmd, "git")
                op = args[1]
                return {"rev-parse": values["workspace"], "branch": self.hold["localBranch"],
                        "remote": values["remote"], "check-ref-format": "", "merge-base": "",
                        "ls-remote": (HEAD + "\trefs/heads/" + BRANCH + "\n" +
                                      values["ref"] + "\trefs/pull/14/head\n" + BASE + "\trefs/heads/stable")}[op]

            return target.resolve(overrides=self.fields, store=self.store,
                                  probe=lambda fields, hold: target.live_probe(fields, hold, run))

        self.assertEqual(14, validate().pr)
        for bad in (dict(pulls=[[]]), dict(pulls=[[pull], [{**pull, "number": 17}]]),
                    dict(pulls=[[{**pull, "merged_at": "then"}]]),
                    dict(pulls=[[{**pull, "head": {**head, "repo": {"id": 1}}}]]),
                    dict(pulls=[[{**pull, "number": 20}]]), dict(ref=BASE),
                    dict(remote="https://bad.invalid/owner/repo.git"), dict(workspace=str(self.campaign)),
                    dict(metadata={**remote, "id": 2}), dict(pulls=[[{**pull, "base": {**base, "ref": "elsewhere"}}]])):
            with self.subTest(keys=list(bad)), self.assertRaises(target.TargetError):
                validate(**bad)
        self.assertFalse(self.store.writes)

    def test_cli_no_user_fallback_and_fresh_process(self):
        args = ["--workspace", str(self.workspace), "--campaign-root", str(self.campaign),
                "--repo", REPO, "--branch", BRANCH, "--reconciled-head", HEAD]
        output, errors = io.StringIO(), io.StringIO()
        with patch.object(target, "live_probe", observe), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(errors):
            self.store.denied = 0
            self.assertEqual(2, target.controller(["set", *args]))
            self.assertIn("permission denied", errors.getvalue())
            self.store.denied = None
            self.assertEqual(0, target.controller(["recover", *args]))
            self.assertEqual(0, target.controller(["validate"]))
        snap = target.resolve(**self.opts)
        child = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--reader"],
                               text=True, input=json.dumps({"machine": self.store.values}),
                               capture_output=True, check=True, env=snap.child_env())
        self.assertEqual(json.loads(child.stdout), [BRANCH, snap.revision, BRANCH])

    def test_ci_uses_event_context_without_machine_or_ledger(self):
        env = {"GITHUB_ACTIONS": "true", "GITHUB_WORKSPACE": "event", target.KEYS["repo"]: "untrusted"}
        with patch.object(self.store, "read", side_effect=AssertionError("unexpected Machine read")), \
                patch.dict(os.environ, env):
            with self.assertRaises(target.TargetError):
                self.set_target()
            self.assertEqual({"GITHUB_ACTIONS": "true", "GITHUB_WORKSPACE": "event"}, target.launch_env(None, env))
        self.assertEqual(self.ledger.read_bytes(), self.original)


if __name__ == "__main__":
    if sys.argv[1:] == ["--reader"]:
        read_child()
    else:
        unittest.main()
