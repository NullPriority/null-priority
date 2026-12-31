"""Hub-owned active delivery target. No implicit checkout, pull creation or publishing.

From the held controller checkout invoke 'hub_evidence.py target inspect', then
'... target validate --repo OWNER/REPO --workspace ABS --campaign-root ABS
--branch REMOTE_HEAD' to preview, and '... target set' with the same options
plus --reconciled-head SHA after reconciling private work and any successor.
Validate without overrides on resume. Explicit options supersede Machine defaults.
--ledger and --lease must be the existing phase.jsonl and consolidation.json.
After interruption or denied Machine write retry '... target recover --campaign-root
ABS --reconciled-head SHA' under the same writer authority. Never recreate the PR.
User and process conflicts are reported by name. Only new children receive the
snapshot. CI uses the event checkout. Evidence capture for sealed jobs needs no
active target and must retain the original source and obligations.
"""

import argparse
import hashlib
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid


KEYS = dict(repo="NULLPRIORITY_REPO", workspace="NULLPRIORITY_WORKSPACE",
            branch="NULLPRIORITY_ACTIVE_BRANCH", campaign_root="NULLPRIORITY_CAMPAIGN_ROOT",
            revision="NULLPRIORITY_TARGET_REVISION")
FIELDS = tuple(KEYS)[:-1]
REPOSITORY_ID = 1315651577
AUTHORS = {132730687: "NullPriority", 199175422: "chatgpt-codex-connector[bot]"}
PENDING = "target_pending"
COMMITTED = "target_committed"
ADVANCED = "target_head_advanced"


class TargetError(ValueError):
    """Unsafe or unconfirmed delivery selection."""


def _require(condition, reason):
    if not condition:
        raise TargetError(reason)


def in_ci(env=None):
    env = os.environ if env is None else env
    return any(str(env.get(k, "")).casefold() not in ("", "false", "0")
               for k in ("CI", "GITHUB_ACTIONS", "GITHUB_EVENT_PATH"))


def _clean(env):
    return {k: v for k, v in env.items() if k.upper() not in KEYS.values()}


@dataclass(frozen=True)
class Snapshot:
    repo: str
    workspace: str
    branch: str
    campaign_root: str
    revision: str
    pr: int
    base_branch: str
    head_sha: str
    base_sha: str

    def machine(self):
        return {key: getattr(self, field) for field, key in KEYS.items()}

    def child_env(self, env=None):
        _require(self.revision, "Preview cannot authorize a launch")
        return {**_clean(os.environ if env is None else env), **self.machine()}


class WindowsStore:
    """Equivalent to Environment.Get/SetEnvironmentVariable with explicit scopes."""

    machine_key = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"

    def read(self, scope):
        if scope == "Process":
            return {k: os.environ.get(k) for k in KEYS.values()}
        _require(os.name == "nt", "Windows Machine settings unavailable")
        import winreg
        root, key = ((winreg.HKEY_LOCAL_MACHINE, self.machine_key) if scope == "Machine"
                     else (winreg.HKEY_CURRENT_USER, "Environment"))
        result = dict.fromkeys(KEYS.values())
        try:
            registry = winreg.OpenKey(root, key, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_WOW64_64KEY)
        except FileNotFoundError:
            if scope == "User":
                return result
            raise
        with registry:
            for name in result:
                try:
                    value, kind = winreg.QueryValueEx(registry, name)
                except FileNotFoundError:
                    continue
                _require(kind == winreg.REG_SZ or scope == "User", "Expected literal Machine strings")
                result[name] = value
        return result

    def write(self, name, value):
        import winreg
        _require(name in KEYS.values(), "Unknown target variable")
        access = winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, self.machine_key, 0, access) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def _machine(store):
    values = store.read("Machine")
    _require(values == store.read("Machine"), "Machine values changed during read")
    return values


def inspect(store=None):
    store = store or WindowsStore()
    values = _machine(store)
    conflicts = {}
    for scope in ("User", "Process"):
        local = store.read(scope)
        conflicts[scope] = [k for k, v in local.items() if v is not None and v != values[k]]
    return {"missing": [k for k, v in values.items() if not v], "conflicts": conflicts,
            "present": [k for k, v in values.items() if v]}


def _path(value, *, file=False):
    _require(isinstance(value, (str, Path)) and str(value).strip() == str(value), "Invalid target path")
    p = Path(value)
    _require(p.is_absolute() and ".." not in p.parts and not p.is_symlink()
             and p.resolve(strict=True) == p and (p.is_file() if file else p.is_dir()),
             "Expected existing absolute path without aliases")
    return p


def _bound(expected, given):
    p = _path(expected, file=True)
    _require(given is None or _path(given, file=True) == p, "Ledger or lease does not match target")
    return p


def _branch(name):
    _require(isinstance(name, str) and name and name != "HEAD" and not name.startswith(
        ("-", "refs/", "private/", "origin/")) and not name.endswith((".", "/"))
        and not any(s in name for s in ("..", "@{", "//")) and name != "@"
        and not re.search(r"[\x00-\x20\x7f~^:?*\\\[]", name)
        and all(x and not x.startswith(".") and not x.endswith(".lock") for x in name.split("/")),
        "Invalid remote delivery branch")


def _sha(value):
    _require(type(value) is str and re.fullmatch(r"[0-9a-f]{40}", value)
             and value != "0" * 40, "Invalid Git commit")
    return value


def _settings(values, overrides):
    overrides = overrides or {}
    _require(set(overrides) <= set(FIELDS), "Unknown target field")
    fields = {k: overrides.get(k, values[KEYS[k]]) for k in FIELDS}
    _require(all(type(v) is str and v for v in fields.values()), "Missing Machine target fields")
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", fields["repo"])
             and not fields["repo"].endswith(".git"), "Invalid repository")
    _branch(fields["branch"])
    workspace, root = _path(fields["workspace"]), _path(fields["campaign_root"])
    _require(workspace != root and root not in workspace.parents and workspace not in root.parents
             and not any((p / ".git").exists() for p in (root, *root.parents)),
             "Evidence must be outside Git and separate from the workspace")
    return {**fields, "workspace": str(workspace), "campaign_root": str(root)}


def _run(workspace, *argv):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
    try:
        result = subprocess.run(argv, cwd=workspace, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError):
        raise TargetError("Read-only Git or GitHub probe failed") from None
    return result.stdout.decode("utf8").strip()


def _pairs(items):
    out = dict(items)
    _require(len(out) == len(items), "Duplicate metadata key")
    return out


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=_pairs)
    except (ValueError, UnicodeError):
        raise TargetError("Invalid target metadata") from None


def _eligible(pull, default):
    base, head, user = pull["base"], pull["head"], pull["user"]
    return (pull["state"] == "open" and not pull.get("merged_at") and base["ref"] == default
            and base["repo"]["id"] == REPOSITORY_ID and head["repo"]
            and head["repo"]["id"] == REPOSITORY_ID and user["id"] in AUTHORS
            and AUTHORS[user["id"]] == user["login"])


def _controller_root(workspace, hold):
    """Confirm the hold belongs to the persistent controller, not a task branch."""
    parent = Path(workspace).parent
    _bound(parent / "Integration.ps1", None)
    saved = _json(_bound(parent / "source.json", None).read_bytes())
    _require(all(saved[name] == hold[field] for name, field in (
        ("pr", "pr"), ("branch", "branch"), ("default", "default"), ("source", "base"))),
        "Controller source and consolidation lease differ")


def live_probe(fields, hold, run=_run):
    """Read the trusted repository, active controller branch and exact PR refs."""
    repo, cwd, branch = fields["repo"], fields["workspace"], fields["branch"]
    _controller_root(cwd, hold)

    def git(*args):
        return run(cwd, "git", "--no-optional-locks", *args)

    def github(path, *options):
        return _json(run(cwd, "gh", "api", "--hostname", "github.com", "--method", "GET",
                         *options, "repos/" + repo + path))

    _require(_path(git("rev-parse", "--show-toplevel")) == Path(cwd)
             and git("branch", "--show-current") == hold["localBranch"], "Not the held controller checkout")
    git("check-ref-format", "refs/heads/" + branch)
    for options in ((), ("--push",)):
        _require(git("remote", "get-url", "--all", *options, "origin") == "https://github.com/" + repo + ".git",
                 "Controller remote mismatch")
    metadata = github("")
    default = metadata["default_branch"]
    _require(metadata["id"] == REPOSITORY_ID and metadata["full_name"] == repo
             and default == hold["default"], "Untrusted repo or base")
    pages = github("/pulls?state=open&per_page=100", "--paginate", "--slurp")
    pulls = [p for page in pages for p in page if _eligible(p, default)]
    _require(len(pulls) == 1 and pulls[0]["head"]["ref"] == branch
             and pulls[0]["number"] == hold["pr"], "Need the sole active campaign PR")
    pull = pulls[0]
    expected = {"refs/heads/" + branch: _sha(pull["head"]["sha"]),
                f"refs/pull/{hold['pr']}/head": hold["base"],
                "refs/heads/" + default: _sha(pull["base"]["sha"])}
    lines = git("ls-remote", "--refs", "origin", *expected).splitlines()
    _require(sorted(lines) == sorted(sha + "\t" + ref for ref, sha in expected.items()), "Remote refs moved")
    git("merge-base", "--is-ancestor", hold["base"], "HEAD")
    return dict(pr=pull["number"], base_branch=default, head_sha=pull["head"]["sha"],
                base_sha=pull["base"]["sha"])


def _paths(fields, ledger, lease):
    journal = _bound(Path(fields["campaign_root"]) / "phase.jsonl", ledger)
    hold = _bound(Path(fields["workspace"]).parent / "consolidation.json", lease)
    return journal, hold


def _live(fields, lease, probe):
    hold = _json(lease.read_bytes())
    try:
        _require(type(hold["pr"]) is int and hold["pr"] > 0 and hold["branch"] == fields["branch"]
                 and hold["default"] != fields["branch"]
                 and hold["localBranch"].startswith(f"private/consolidate-{hold['pr']}-")
                 and hold["startedUtc"], "Different or missing consolidation lease")
        _sha(hold["base"])
        _branch(hold["default"])
        observed = (probe or live_probe)(fields, hold)
        _require(type(observed["pr"]) is int and observed["pr"] == hold["pr"]
                 and observed["base_branch"] == hold["default"]
                 and _sha(observed["head_sha"]) == hold["base"], "Lease and live PR differ")
        _sha(observed["base_sha"])
        return Snapshot(**fields, revision="", **observed)
    except (KeyError, TypeError, AttributeError):
        raise TargetError("Incomplete controller or PR metadata") from None


def _history(ledger):
    """Keep the legacy ledger append-only. Pending must pair with its exact commit."""
    current = pending = run = None
    with ledger.open("rb") as stream:
        for line in stream:
            _require(line.endswith(b"\n"), "Truncated campaign ledger")
            row = _json(line)
            _require(type(row) is dict, "Malformed ledger row")
            phase = row.get("phase")
            if phase not in (PENDING, COMMITTED, ADVANCED):
                run = row.get("run_id") or run
                continue
            _require(row.get("role") == "hub" and row.get("wave_id") == "delivery"
                     and type(row.get("attempt_id")) is str and type(row.get("target")) is dict
                     and row["target"].get("revision") == row["attempt_id"]
                     and re.fullmatch("[a-f0-9]{32}", row["attempt_id"]), "Invalid target writer or revision")
            if phase == ADVANCED:
                _require(current and not pending and row.get("previous_head") == current["head_sha"]
                         and _sha(row["target"].get("head_sha")) != current["head_sha"]
                         and row["target"] == {**current, "head_sha": row["target"]["head_sha"]},
                         "Unpaired head checkpoint")
                current = row["target"]
            elif phase == PENDING:
                _require(type(row.get("previous")) is dict and set(row["previous"]) == set(KEYS.values()),
                         "Invalid pending predecessor")
                if pending is None:
                    _require("supersedes" not in row, "Orphan bootstrap replacement")
                else:
                    # A replacement is one durable record. Never leave a gap between
                    # abandoning an unwritten intent and reserving its successor.
                    old, new = pending["target"], row["target"]
                    _require(current is None and row.get("supersedes") == pending["attempt_id"]
                             and row["attempt_id"] != pending["attempt_id"]
                             and row["previous"] == pending["previous"] == dict.fromkeys(KEYS.values())
                             and _sha(old.get("head_sha")) != _sha(new.get("head_sha"))
                             and new == {**old, "revision": row["attempt_id"], "head_sha": new["head_sha"]},
                             "Invalid bootstrap replacement")
                pending = row
            else:
                _require(pending and pending["attempt_id"] == row["attempt_id"]
                         and pending["target"] == row["target"], "Unpaired target commit")
                current, pending = row["target"], None
    _require(type(run) is str and run, "Existing campaign lineage required")
    return run, current, pending


def _record(ledger, run, phase, snapshot, **fields):
    row = dict(run_id=run, wave_id="delivery", cohort_id="controller", batch_id="target",
               attempt_id=snapshot.revision, role="hub", phase=phase, recorded_ns=time.time_ns(),
               target=asdict(snapshot), **fields)
    flags = os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(ledger, flags), "ab") as stream:
        stream.write((json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())


def resolve(*, ledger=None, lease=None, overrides=None, store=None, probe=None):
    """Return the current committed selection, or a read-only explicit preview."""
    _require(not in_ci(), "CI must use its event checkout")
    store = store or WindowsStore()
    machine = _machine(store)
    fields = _settings(machine, overrides)
    journal, hold = _paths(fields, ledger, lease)
    current = _live(fields, hold, probe)
    _, committed, pending = _history(journal)
    _require(not pending, "Interrupted target update. Recover before launch")
    _require(_machine(store) == machine, "Machine target changed during validation")
    if overrides:
        return current
    snapshot = replace(current, revision=machine[KEYS["revision"]])
    _require(snapshot.revision and committed == asdict(snapshot), "Selection changed. Reconcile before mutation")
    return snapshot



@dataclass(frozen=True)
class HeldSnapshot(Snapshot):
    """Explicit legacy scope only. There is no committed Machine revision."""

    lease_sha256: str


def _check_bootstrap_head(journal, pending, current):
    """Validate an untouched bootstrap against a live controller and its submission."""
    empty = dict.fromkeys(KEYS.values())
    prior = _sha(pending["target"].get("head_sha"))
    expected = replace(current, revision=pending["attempt_id"], head_sha=prior)
    _require(pending["previous"] == empty and pending["target"] == asdict(expected),
             "Conflicting pending transition")
    _check_advance(journal, prior, current, pending.get("recorded_ns"))


def _check_advance(journal, prior, current, after_ns):
    if prior != current.head_sha:
        # A normal controller push advances the remote lease in place.
        # Require its independent hub receipt and the local commit graph.
        def git(*args):
            return _run(current.workspace, "git", "--no-optional-locks", *args)

        git("merge-base", "--is-ancestor", prior, current.head_sha)
        git("merge-base", "--is-ancestor", current.head_sha, "HEAD")
        tree = _sha(git("rev-parse", current.head_sha + "^{tree}"))
        with journal.open("rb") as stream:
            witnessed = any(
                row.get("phase") == "submitted" and row.get("role") == "hub"
                and row.get("batch_id") == "hub" and row.get("commit") == current.head_sha
                and row.get("tree") == tree and type(row.get("recorded_ns")) is int
                and type(after_ns) is int
                and row["recorded_ns"] > after_ns
                for row in (_json(line) for line in stream)
            )
        _require(witnessed, "Advanced head lacks a matching hub submission")


def resolve_held(overrides, *, store=None, probe=None):
    """Select an existing hold explicitly while Machine initialization is deferred.

    Never a fallback from resolve(). The pending journal can veto an explicit
    selection, but cannot supply any part of it, including its revision.
    """
    _require(not in_ci(), "CI must use its event checkout")
    _require(isinstance(overrides, dict) and set(overrides) == set(FIELDS),
             "Explicit legacy scope requires the complete tuple")
    store = store or WindowsStore()
    empty = dict.fromkeys(KEYS.values())
    _require(_machine(store) == empty, "Explicit legacy scope requires absent Machine settings")
    fields = _settings(empty, overrides)
    journal, hold = _paths(fields, None, None)
    lease_digest = hashlib.sha256(hold.read_bytes()).hexdigest()
    current = _live(fields, hold, probe)
    _, committed, pending = _history(journal)
    _require(committed is None, "Committed target requires normal reconciliation")
    if pending is not None:
        _check_bootstrap_head(journal, pending, current)
    _require(_machine(store) == empty and hashlib.sha256(hold.read_bytes()).hexdigest() == lease_digest,
             "Legacy scope changed during validation")
    return HeldSnapshot(**asdict(current), lease_sha256=lease_digest)


def require_held(target):
    _require(isinstance(target, HeldSnapshot) and not target.revision, "Expected explicit legacy scope")
    explicit = {k: getattr(target, k) for k in FIELDS}
    _require(resolve_held(explicit) == target, "Stale legacy scope")
    return {**_clean(os.environ), **{KEYS[k]: value for k, value in explicit.items()}}


def require_current(snapshot, **kwargs):
    _require(isinstance(snapshot, Snapshot) and snapshot.revision
             and resolve(**kwargs) == snapshot, "Stale delivery selection")
    return snapshot


def checkout_commit(snapshot):
    """Pin this controller's current local source separately from its remote base."""
    return _sha(_run(snapshot.workspace, "git", "--no-optional-locks", "rev-parse", "HEAD"))


def launch_env(snapshot, env=None, **kwargs):
    """Recheck at reservation/launch. Never retarget an existing child or sealed job."""
    if in_ci() or in_ci(env):
        return _clean(os.environ if env is None else env)
    return require_current(snapshot, **kwargs).child_env(env)


@contextmanager
def writer_lease(hold):
    """Match Integration.ps1's exclusive refresh.lock without creating another lease."""
    lock = _bound(hold.with_name("refresh.lock"), None)
    if os.name == "nt":
        import _winapi
        handle = _winapi.CreateFile(str(lock), 0xC0000000, 0, 0, 3, 0x80, 0)
        try:
            yield
        finally:
            _winapi.CloseHandle(handle)
    else:
        import fcntl
        with lock.open("r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


def _finish(store, journal, hold, run, target, before, fields, probe):
    desired = target.machine()
    observed = _machine(store)
    _require(all(observed[k] in (before[k], desired[k]) for k in desired), "Unrelated Machine change")
    marker = KEYS["revision"]
    _require(observed[marker] != desired[marker] or observed == desired, "Invalid final revision")
    for k in FIELDS:
        name = KEYS[k]
        if observed[name] != desired[name]:
            store.write(name, desired[name])
    _require(_machine(store) == {**desired, marker: observed[marker]}, "Machine tuple readback failed")
    _require(_live(fields, hold, probe) == replace(target, revision=""), "Target changed before commit")
    if observed[marker] != desired[marker]:
        store.write(marker, target.revision)
    _require(_machine(store) == desired, "Machine revision readback failed")
    _record(journal, run, COMMITTED, target)
    return target


def update(*, reconciled_head, ledger=None, lease=None, overrides=None, store=None, probe=None, recover=False):
    """The leased integration writer calls this only after private-work reconciliation."""
    _require(not in_ci(), "CI may not update delivery settings")
    store = store or WindowsStore()
    before = _machine(store)
    if recover:
        root = (overrides or {}).get("campaign_root") or (Path(ledger).parent if ledger else before[KEYS["campaign_root"]])
        _, committed, pending = _history(_bound(_path(root) / "phase.jsonl", ledger))
        intended = pending["target"] if pending else committed
        _require(intended and intended.get("campaign_root") == str(_path(root)), "No matching transition to recover")
        _require(all(intended.get(k) == v for k, v in (overrides or {}).items()), "Different pending target")
        overrides = {k: intended[k] for k in FIELDS}
    fields = _settings(before, overrides)
    journal, hold = _paths(fields, ledger, lease)
    _require(Path.cwd().resolve() == Path(fields["workspace"]), "Run from the held controller checkout")
    with writer_lease(hold):
        run, committed, pending = _history(journal)
        current = _live(fields, hold, probe)
        _require(current.head_sha == _sha(reconciled_head), "Reconcile the current live head first")
        _require(before == _machine(store), "Selection changed while acquiring writer lease")
        if pending:
            _require(recover, "Pending update exists. Use recover")
            target = replace(current, revision=pending["attempt_id"])
            if asdict(target) != pending["target"]:
                _require(committed is None and before == dict.fromkeys(KEYS.values()),
                         "Pending PR identity changed after initialization")
                _check_bootstrap_head(journal, pending, current)
                _require(_machine(store) == before and _live(fields, hold, probe) == current,
                         "Bootstrap changed during reconciliation")
                target = replace(current, revision=uuid.uuid4().hex)
                _record(journal, run, PENDING, target, previous=before, supersedes=pending["attempt_id"])
            else:
                run = pending["run_id"]
                before = pending["previous"]
        else:
            target = replace(current, revision=before[KEYS["revision"]])
            if committed == asdict(target) and before == target.machine():
                return target
            _require(not recover, "No matching pending target")
            target = replace(current, revision=uuid.uuid4().hex)
            _record(journal, run, PENDING, target, previous=before)
        return _finish(store, journal, hold, run, target, before, fields, probe)


def advance(*, reconciled_head, ledger=None, lease=None, store=None, probe=None):
    """Checkpoint a normal push without changing the selected Machine route."""
    _require(not in_ci(), "CI may not advance delivery settings")
    store = store or WindowsStore()
    machine = _machine(store)
    fields = _settings(machine, None)
    journal, hold = _paths(fields, ledger, lease)
    _require(Path.cwd().resolve() == Path(fields["workspace"]), "Run from the held controller checkout")
    with writer_lease(hold):
        run, committed, pending = _history(journal)
        _require(committed and not pending, "Need a committed target without pending changes")
        current = _live(fields, hold, probe)
        _require(current.head_sha == _sha(reconciled_head), "Reconcile the current live head first")
        target = replace(current, revision=machine[KEYS["revision"]])
        prior = _sha(committed.get("head_sha"))
        _require(target.revision and committed == asdict(replace(target, head_sha=prior)),
                 "Changed selection or PR base requires a target update")
        _require(_machine(store) == machine, "Machine target changed")
        if prior != target.head_sha:
            # Only a submission following this selection can advance its head.
            with journal.open("rb") as stream:
                checkpoint = max(row["recorded_ns"] for row in map(_json, stream)
                                 if row.get("phase") in (COMMITTED, ADVANCED))
            _check_advance(journal, prior, target, checkpoint)
            _require(_live(fields, hold, probe) == current and _machine(store) == machine,
                     "Target changed before checkpoint")
            _record(journal, run, ADVANCED, target, previous_head=prior)
        return target


def controller(argv):
    """Single hub subcommand. Do not forward private probe output."""
    parser = argparse.ArgumentParser(prog="hub_evidence.py target", allow_abbrev=False)
    parser.add_argument("action", choices=("inspect", "validate", "set", "recover", "advance"))
    for field in (*FIELDS, "ledger", "lease", "reconciled_head"):
        parser.add_argument("--" + field.replace("_", "-"))
    args = parser.parse_args(argv)
    try:
        _require(not in_ci(), "CI uses its event checkout")
        options = {k: getattr(args, k) for k in FIELDS if getattr(args, k) is not None}
        kwargs = dict(ledger=args.ledger, lease=args.lease, overrides=options)
        if args.action == "inspect":
            report = inspect()
        elif args.action == "validate":
            report = {"target": asdict(resolve(**kwargs)), **inspect()}
        else:
            _require(args.reconciled_head, "Supply --reconciled-head after reconciling private work")
            if args.action == "advance":
                _require(not options, "Advance uses the committed Machine tuple only")
                result = advance(ledger=args.ledger, lease=args.lease, reconciled_head=args.reconciled_head)
            else:
                result = update(**kwargs, recover=args.action == "recover", reconciled_head=args.reconciled_head)
            report = {"target": asdict(result), **inspect()}
        print(json.dumps(report, sort_keys=True))
        return 0
    except TargetError as exc:
        print(str(exc), file=sys.stderr)
    except PermissionError:
        print("Machine or controller permission denied. Inspect the ledger and recover any pending transition.",
              file=sys.stderr)
    except (OSError, KeyError, TypeError, ValueError):
        print("Cannot verify target storage, inputs or writer lock. Inspect before retrying.", file=sys.stderr)
    return 2
