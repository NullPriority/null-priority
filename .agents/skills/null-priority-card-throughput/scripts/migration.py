"""Transfer admission under the existing controller lock, never a second lease.

Inventory and review are trusted operator observations. Preserve their supporting
evidence privately. Retry an interrupted prepare with identical arguments. If
the inventory changed, reconcile it again and roll back before reopening intake.
Only the campaign ledger grants authority. A SQLite write alone cannot do so.
"""
from dataclasses import asdict
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess

import active_target
import campaign_guard as guard
from campaign_guard import require
import factory_fence
import hub_control
import hub_evidence
from bridge import _claims_path
from journal import Journal
from leases import paths
from metrics import _utc, report
from policy import resolve
from provider_adapter import default_reviewer_route


def database(target):
    guard.sha(target.revision, 32, "Machine revision")
    return Journal(Path(target.campaign_root) / "factory" / target.revision)


def _digest(payload):
    return guard.digest(json.dumps(payload, sort_keys=True, allow_nan=False).encode())


def _clock(value):
    at = datetime.fromisoformat(value)
    require(at.utcoffset() is not None, "missing time zone")
    return at.astimezone(UTC).isoformat()


def _controller():
    value = os.environ.get("CODEX_THREAD_ID")
    guard.strings([value], "controller")
    return value


def _delivery(target, data):
    """The integration controller rewrites only the hold base after a normal push."""
    hold = guard.decode(data)
    require(hold.pop("base") == target.head_sha, "different hold base")
    route = asdict(target)
    del route["head_sha"]
    return _digest([route, hold])


def current(target, state):
    """Call under writer_lease after checking the live target, before admission."""
    binding = state["binding"]
    controller = _controller()
    row = factory_fence.permit(target, controller, factory_author=True, inspect_only=True)
    _, _, hold = hub_control._lineage(target)
    require(not state.get("rolled_back") and binding["controller"] == controller
            and binding["revision"] == target.revision and binding["head_sha"] == target.head_sha
            and row["phase"] == "controller_handover" and row["binding_sha256"] == _digest(binding)
            and binding["lease_sha256"] == row["lease_sha256"] == guard.digest(hold.read_bytes()),
            "stale factory binding")
    if "review_sha256" in binding:
        require(_digest(state["review"]) == binding["review_sha256"]
                and state["review"]["commit"] == binding["source"], "changed upgrade review")
    return binding


def _git(target, *args):
    try:
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=target.workspace,
                                       env={k: v for k, v in os.environ.items()
                                            if not k.upper().startswith("GIT_")})
    except subprocess.CalledProcessError as exc:
        raise guard.GuardError("unverified implementation history") from exc


def skill_delta(target, old, new):
    """Check every commit and both sides of renames, including reverted changes."""
    guard.sha(old, 40, "previous implementation")
    guard.sha(new, 40, "new implementation")
    require(old != new, "unchanged implementation")
    _git(target, "merge-base", "--is-ancestor", old, new)
    # The previous source may predate consolidation. Retired paths are
    # permitted in reviewed history only, never in the destination tree.
    retired = ".agents/skills/null-priority-card-factory"
    require(not _git(target, "ls-tree", "-z", new, "--", retired),
            "retired factory tree in upgrade")
    allowed = ((retired + "/").encode(), b".agents/skills/null-priority-card-throughput/")
    family = b".agents/skills/null-priority-card-family-consolidation/"
    guides = {
        b"AGENTS.md", b"docs/development/agent-workflow.md", b"docs/development/code-health.md",
        b"docs/extension/card-implementation.md", b"docs/index.md", family + b"SKILL.md",
        family + b"references/goal-loop.md", family + b"references/mapping.md",
        family + b"references/spannercg.md", family + b"references/ownership.md",
    }
    # With rename detection disabled each side has its own raw mode/path pair.
    history = _git(target, "log", "--full-history", "--root", "--diff-merges=separate",
                   "--no-renames", "--raw", "-z", "--format=", old + ".." + new, "--")
    fields = history.split(b"\0")
    require(len(fields) >= 3 and len(fields) % 2 == 1 and not fields[-1], "invalid upgrade history")
    modes = {(b":100644", b"100644", b"M"), (b":000000", b"100644", b"A"),
             (b":100644", b"000000", b"D")}
    for index in range(0, len(fields) - 1, 2):
        meta, path = fields[index].split(), fields[index + 1]
        require(len(meta) == 5 and (meta[0], meta[1], meta[4]) in modes
                and (path.startswith(allowed) or path in guides), "outside factory upgrade scope")
    patch = _git(target, "diff", "--binary", "--full-index", old, new)
    require(patch, "empty factory upgrade")
    return guard.digest(patch)


def _review(target, artifacts, review, *, previous_source=None):
    route = default_reviewer_route()
    authors = guard.strings(review["authors"], "implementation authors")
    guard.strings([review["reviewer"], _controller()], "independent reviewer")
    guard.strings([review["invocation_id"]], "review invocation")
    require(review["model"] == route["model_id"] and review["effort"] == route["effort"]
            and review["reviewer"] not in authors and review["decision"] == "approve"
            and review["tests_passed"] is True and review["native_sha256"] != review["tests_sha256"],
            "missing independent implementation approval")
    for key in ("tests_sha256", "native_sha256"):
        digest = review[key]
        guard.artifact(artifacts, {"path": digest, "sha256": digest})

    require(not _git(target, "status", "--porcelain", "--untracked-files=all")
            and active_target.checkout_commit(target) == review["commit"]
            and _git(target, "rev-parse", "HEAD^{tree}").decode().strip() == review["tree"],
            "implementation source changed")
    patch = (skill_delta(target, previous_source, review["commit"]) if previous_source is not None
             else guard.digest(_git(target, "diff", "--binary", "--full-index", target.head_sha, "HEAD")))
    require(patch == review["diff_sha256"], "implementation source changed")


def _verified(target, inventory, ledger, hold, *, retry=None):
    active_target.require_current(target)
    row = factory_fence.authority(ledger)
    require(row and inventory.get("target_revision", target.revision) == target.revision
            and row["controller_id"] == inventory["previous_controller"]
            and row["target_revision"] == target.revision and row["role"] == "hub",
            "wrong prior controller")
    require(all(inventory["checks"].get(k) is True for k in
                ("workers", "jobs", "seals", "handoffs", "claims", "frozen", "previous_stopped")),
            "incomplete reconciliation")
    data = ledger.read_bytes()
    size = inventory["ledger_bytes"]
    require(type(size) is int and 0 < size <= len(data) and data[size-1:size] == b"\n"
            and guard.digest(data[:size]) == inventory["ledger_sha256"], "ledger changed")
    if len(data) != size:
        require(retry and row.get("factory_mode") == "preparing" and row["attempt_id"] == retry
                and data[size:].count(b"\n") == 1 and guard.decode(data[size:]) == row,
                "reconcile newer ledger entries")
    claims = _claims_path(target).read_bytes()
    require(guard.digest(claims) == inventory["claims_sha256"]
            and guard.digest(hold.read_bytes()) == inventory["lease_sha256"], "claims or lease changed")
    guard.strings(inventory["protected_ids"], "protected IDs", allow_empty=True)
    require({p.casefold() for p in guard.decode(claims)} <= paths(inventory["protected_writes"]),
            "unprotected shared claims")
    return row


def _record(ledger, binding, previous, mode, **proof):
    identity = dict(run_id="factory", wave_id="delivery", cohort_id="controller", batch_id="migration",
                    role="hub", attempt_id=binding["attempt"], controller_id=previous if mode == "preparing"
                    else binding["controller"], previous=previous, target_revision=binding["revision"],
                    lease_sha256=binding["lease_sha256"], source=binding["source"], head_sha=binding.get("head_sha"),
                    next_controller=binding["controller"], binding_sha256=_digest(binding), factory_mode=mode)
    phase = "controller_handover" if mode in {"active", "legacy"} else "factory_transition"
    if "intake_paused" not in proof:
        prior = factory_fence.authority(ledger) or {}
        proof["intake_paused"] = prior.get("intake_paused", False)
    hub_evidence.record(ledger, identity, phase, **proof)


def upgrade(target, review):
    """Upgrade the reviewed skills in place. Retry with the same review after an interruption."""
    artifacts, ledger, hold = hub_control._lineage(target)
    with active_target.writer_lease(hold):
        active_target.require_current(target)
        db = database(target)
        state = db.read()
        row = factory_fence.authority(ledger)
        controller = _controller()
        binding = state["binding"]
        raw = hold.read_bytes()
        require(row and row.get("role") == "hub" and row["controller_id"] == binding["controller"] == controller
                and row["target_revision"] == binding["revision"] == target.revision
                and row["head_sha"] == binding["head_sha"] == target.head_sha
                and row["lease_sha256"] == binding["lease_sha256"] == guard.digest(raw)
                and binding["delivery"] == _delivery(target, raw) and not state.get("rolled_back"),
                "wrong upgrade authority")
        active = row.get("factory_mode") == "active"
        installed = binding["source"] == review["commit"]
        require(row["source"] == (binding["source"] if active else review["commit"]), "wrong upgrade source")
        if active:
            current(target, state)
        else:
            require(row.get("factory_mode") == "upgrading" and row["phase"] == "factory_transition",
                    "different migration in progress")
        prior = state["upgrades"][-1] if installed and state.get("upgrades") else state
        old, original = prior["binding"], prior["review"]
        require(original["commit"] == old["source"] and all(review[k] != original[k]
                for k in ("invocation_id", "tests_sha256", "native_sha256")), "stale upgrade review")
        _review(target, artifacts, review, previous_source=old["source"])
        new = dict(old, source=review["commit"], previous_source=old["source"], review_sha256=_digest(review))
        proof = dict(prior_binding_sha256=_digest(old), prior_review_sha256=_digest(original))
        if installed:
            require(binding == new and state["review"] == review, "different installed upgrade")
            if active:
                return binding
        if active:
            _record(ledger, new, controller, "upgrading", **proof)
        else:
            require(row["binding_sha256"] == _digest(new) and all(row[k] == v for k, v in proof.items()),
                    "different pending upgrade")

        def install(saved):
            require(saved["binding"] == old and saved["review"] == original and not saved.get("rolled_back"),
                    "factory changed during upgrade")
            saved.setdefault("upgrades", []).append(dict(binding=old, review=original))
            saved.update(binding=new, review=review)

        if not installed:
            db.update(install)
        require(hold.read_bytes() == raw and db.read()["binding"] == new, "changed hold or journal")
        _record(ledger, new, controller, "active", **proof)
        return current(target, db.read())


def advance(target):
    """Rebind one confirmed active_target.advance, never a new hold, PR or revision."""
    _, ledger, hold = hub_control._lineage(target)
    with active_target.writer_lease(hold):
        active_target.require_current(target)
        db = database(target)
        state = db.read()
        binding = state["binding"]
        row = factory_fence.authority(ledger)
        controller = _controller()
        require(not state.get("rolled_back") and row and row["controller_id"] == controller
                == binding["controller"] and row["target_revision"] == binding["revision"] == target.revision,
                "wrong controller or target")
        raw = hold.read_bytes()
        require(binding["delivery"] == _delivery(target, raw), "replacement hold or target")
        mode = row.get("factory_mode")
        if mode == "active" and binding["head_sha"] == target.head_sha:
            return current(target, state)
        require(mode in {"active", "advancing"}, "unavailable during migration")
        # Until the final handover, the journal may contain either side of the update.
        prior = row if mode == "active" else row["prior"]
        old = dict(binding, head_sha=prior["head_sha"], lease_sha256=prior["lease_sha256"])
        new = dict(binding, head_sha=target.head_sha, lease_sha256=guard.digest(raw))
        require(old != new and binding in (old, new) and _digest(old) == prior["binding_sha256"]
                and (binding == old if mode == "active" else row["binding_sha256"] == _digest(new)),
                "inconsistent advance")
        checkpoint = None
        for entry in hub_control._rows(ledger):
            if entry.get("phase") == active_target.ADVANCED:
                checkpoint = entry
        require(checkpoint and checkpoint["previous_head"] == old["head_sha"] != target.head_sha
                and checkpoint["recorded_ns"] > prior["recorded_ns"] and checkpoint["target"] == asdict(target),
                "missing same-PR target advance")
        active_target._check_advance(ledger, old["head_sha"], target, prior["recorded_ns"])
        proof = dict(prior={k: prior[k] for k in ("head_sha", "lease_sha256", "binding_sha256", "recorded_ns")},
                     checkpoint_sha256=_digest(checkpoint))
        if mode == "active":
            _record(ledger, new, controller, "advancing", **proof)
        else:
            require(row["checkpoint_sha256"] == proof["checkpoint_sha256"], "changed advance evidence")

        def rebind(saved):
            require(saved["binding"] == binding and not saved.get("rolled_back"), "changed factory binding")
            saved["binding"] = new

        db.update(rebind)
        require(hold.read_bytes() == raw and db.read()["binding"] == new, "changed hold or journal")
        _record(ledger, new, controller, "active", **proof)
        return current(target, db.read())


def _idle(state):
    require(not state.get("leases", {}).get("claims") and
            all(r["runtime"]["kind"] in {"released", "completed", "rejected"}
                for r in state.get("requests", {}).values()), "pending factory assignments")


def activate(target, inventory, policy, review, session_start, author_start, history):
    """Install the original clocks, protected inventory and policy. Return the active binding."""
    artifacts, ledger, hold = hub_control._lineage(target)
    clocks = dict(session_start=_clock(session_start), author_start=_clock(author_start))
    now = datetime.now(UTC)
    require(_utc(clocks["session_start"]) <= _utc(clocks["author_start"]) <= now
            and all(_clock(inventory.get("clocks", clocks)[k]) == v for k, v in clocks.items()),
            "invalid campaign clocks")
    require(isinstance(history, list), "invalid history")
    history = [dict(e, at=_clock(e["at"])) for e in history]
    require(all(e["kind"] != "migration" for e in history), "invalid history")
    # Validate the exact status path before fencing intake, including stage IDs and event times.
    report(history, **clocks, now=now.isoformat())
    terms = policy["provenance"]
    require(policy == resolve({k: terms["requested"][k] for k in terms["explicit"]}, terms["controls"]),
            "changed effective policy")
    binding = dict(controller=_controller(), revision=target.revision, policy=policy, **clocks,
                   lease_sha256=inventory["lease_sha256"], source=review["commit"])
    with active_target.writer_lease(hold):
        binding.update(head_sha=target.head_sha, delivery=_delivery(target, hold.read_bytes()))
        binding["attempt"] = _digest([binding, inventory, review, history])
        _review(target, artifacts, review)
        row = factory_fence.authority(ledger)
        if row and row.get("factory_mode") == "active":
            active_target.require_current(target)
            require(current(target, database(target).read()) == binding, "different active migration")
            return binding
        row = _verified(target, inventory, ledger, hold, retry=binding["attempt"])
        db = database(target)
        mode = row.get("factory_mode", "legacy")
        if mode == "legacy":
            _record(ledger, binding, row["controller_id"], "preparing")
        else:
            require(mode == "preparing" and row["binding_sha256"] == _digest(binding),
                    "different migration in progress")

        def install(state):
            if state.get("binding") == binding:
                return
            _idle(state)
            require(not state or state.get("rolled_back") is True, "existing state needs reconciliation")
            state.update(binding=binding, inventory=inventory, review=review, rolled_back=False)
            state.setdefault("leases", {})["inherited"] = dict(
                ids=inventory["protected_ids"], writes=inventory["protected_writes"])
            state.setdefault("events", list(history)).append(dict(kind="migration", at=now.isoformat()))

        db.update(install)
        installed = db.read()
        require(installed["binding"] == binding and installed["inventory"] == inventory
                and installed["review"] == review and not installed["rolled_back"],
                "migration failed to persist")
        _record(ledger, binding, row["controller_id"], "active")
        return current(target, db.read())


def rollback(target, inventory):
    """Restore legacy intake to the reconciled sole controller. Keep the journal and all evidence."""
    _, ledger, hold = hub_control._lineage(target)
    with active_target.writer_lease(hold):
        row = _verified(target, inventory, ledger, hold)
        require(row.get("factory_mode") in {"active", "preparing", "rolling_back"}
                and row["next_controller"] == _controller(), "no owned migration to reverse")
        db = database(target)
        if row["factory_mode"] == "active":
            current(target, db.read())
        controller = _controller()
        binding = dict(controller=controller, revision=target.revision, source=active_target.checkout_commit(target),
                       lease_sha256=inventory["lease_sha256"], attempt=_digest(inventory))

        def retain(state):
            _idle(state)
            state.update(rolled_back=True, rollback_inventory=inventory)

        _idle(db.read())
        if row["factory_mode"] != "rolling_back":
            _record(ledger, binding, row["controller_id"], "rolling_back")
        db.update(retain)
        _record(ledger, binding, controller, "legacy")
        return factory_fence.permit(target, controller)
