"""Trusted tester and generation worker helpers. Never dispatch authority.

Run one Jobs instance inside the hub's reserved producer on the frozen checkout.
Supply measured CPU slots, RAM (MiB) and I/O tokens net of other reservations.
Only the supervisor calls poll. Keep it alive until all work drains. Reconcile
lost processes through the hub before retrying. No result here grants acceptance.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import partial
from pathlib import Path
import sys

_legacy = Path(__file__).resolve().parents[2] / "null-priority-card-throughput" / "scripts"
if _legacy.is_dir() and str(_legacy) not in sys.path:
    sys.path.insert(0, str(_legacy))

import campaign_guard as guard
import focused_pool
import hub_evidence
from hub_jobs import reservation_key


def tester_handoff(checkpoint, spec, tester, slots, isolated_modules, *,
                   stats=(), events=(), setup_seconds=None):
    """Prepare an unsealed focused job. The hub seals and launches the entire union."""
    guard.candidate(spec["candidate"])
    guard.strings([checkpoint["author"], tester], "author and tester")
    for oid in guard.strings(checkpoint["ids"], "checkpoint IDs"):
        guard.oid(oid)
    guard.require(checkpoint["source"] == spec["candidate"]["commit"]
                  and spec["backend"] == "focused-unittest"
                  and "focused" not in spec.get("runtime", {}), "wrong or already configured job")
    job = deepcopy(spec)
    selectors = job["required_selectors"]
    job.setdefault("runtime", {})["focused"] = focused_pool.settings(
        selectors, slots, isolated_modules, stats=stats, events=events, setup_seconds=setup_seconds)
    # Use the runner's partitioner, including the exclusive fixture stage.
    stages = focused_pool._groups(job) or [[selectors]]
    return dict(checkpoint=deepcopy(checkpoint), tester=tester, spec=job, stages=stages,
                work=reservation_key(job), purpose="development")


def poll_test(handle, root, spec, observe):
    """Poll hub_evidence.launch once. Collect terminal evidence on the tester lane."""
    process, folder, before, _ = handle
    row = dict(execution_id=spec["execution_id"], pid=process.pid)
    if process.poll() is None:
        return dict(row, state="running")
    guard.require(before == spec["candidate"] and
                  guard.decode((folder / "request.json").read_bytes()) == spec, "changed test identity")
    try:
        receipt = hub_evidence.finish(handle, root, spec, observe)
        hub_evidence.adapter.normalize_job(root, receipt, spec, before)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return dict(row, state="failed" if process.returncode else "incomplete", reason=str(exc))
    return dict(row, state="collected", receipt=receipt)


def _budget(values, minimum=1):
    guard.require(isinstance(values, dict) and set(values) == {"cpu", "ram_mb", "io"}
                  and all(type(n) is int and n >= minimum for n in values.values()), "invalid budget")
    return values.copy()


def _transition():
    from scripts import finalize_generated as runner

    command = (str(Path(sys.executable).resolve()), "scripts/update_rules_scheduler.py", "--validate-policy")
    guard.require(runner._run_command("pre-corpus-semantic-transition", command) == 0,
                  "pre-corpus policy failed")
    return {"ok": True}


class Jobs:
    """One immutable hub candidate, one supervisor. observe() returns a fresh hub snapshot."""

    def __init__(self, limits, source, observe):
        guard.candidate(source)
        self.source, self.observe = deepcopy(source), observe
        self.limits = _budget(limits)
        self.pool = ThreadPoolExecutor(max_workers=self.limits["cpu"])
        self.pending, self.running, self.results = {}, {}, {}
        self.sealed = False
        self.heavy = set()
        self.transfers = {}

    def preflight(self, name, cost, check):
        """Add a trusted independent read-only callback returning {'ok': True, ...}."""
        guard.strings([name], "check name")
        guard.require(not self.sealed and name not in self.pending and callable(check), "invalid check")
        self.pending[name] = (_budget(cost), (), check)

    def generation(self, owner_ids, database, costs):
        """Queue safe manifest owners and prerequisites once, after all preflight checks."""
        from scripts import finalize_generated as runner

        guard.require(not self.sealed, "epoch already sealed")
        guard.strings(owner_ids, "owners")
        _, specs = runner.reusable_owner_selection(runner.load_manifest(), owner_ids)
        if any(spec.write_with_database for spec in specs):
            guard.require(isinstance(database, Path) and database.is_absolute(), "pinned database required")
            self.preflight("semantic-transition", costs["semantic-transition"], _transition)
        checks = tuple(self.pending)
        owners = {}
        for spec in specs:
            guard.require(spec.id not in self.pending and spec.id != "harvest-outcome-history"
                          and (spec.storage == "tracked" or spec.reuse_policy == "safe"),
                          "owner requires separate finalization")
            owners[spec.id] = (_budget(costs[spec.id]), checks + tuple(spec.depends_on),
                               partial(self._owner, spec, database))
        self.pending.update(owners)
        self.heavy.update(owners)
        self.sealed = True

    def _owner(self, spec, database):
        from scripts import finalize_generated as runner

        # Canonical runner takes the cache lease, validates fingerprints and
        # payload bytes, rechecks inputs and passes the shared frontier forward.
        result = runner._run_local_owner(spec, database, self.transfers,
                                         validate_only=spec.storage == "tracked")
        guard.require(result["owner"] == spec.id, "wrong owner receipt")
        return dict(ok=True, **{k: result[k] for k in
                                ("owner", "execution", "cache_hit", "cache_reason",
                                 "duration_seconds", "input_fingerprint")})

    def _execute(self, task):
        guard.require(self.observe() == self.source, "source drift before job")
        result = task()
        guard.require(self.observe() == self.source, "source drift during job")
        guard.require(isinstance(result, dict) and result.get("ok") is True, "job did not succeed")
        return result

    def poll(self, *, heavy_allowed, limits=None):
        """Harvest finished futures and start ready jobs that fit. Never wait or retry."""
        self.sealed = True
        free = self.limits.copy()
        if limits is not None:
            for key, value in _budget(limits, 0).items():
                free[key] = min(free[key], value)
        for name, (cost, future) in list(self.running.items()):
            if future.done():
                del self.running[name]
                try:
                    self.results[name] = future.result()
                except Exception as exc:
                    self.results[name] = dict(ok=False, reason=str(exc))
            else:
                for key in free:
                    free[key] -= cost[key]
        for name, (cost, deps, task) in list(self.pending.items()):
            if any(d in self.results and not self.results[d]["ok"] for d in deps):
                self.results[name] = dict(ok=False, reason="blocked prerequisite")
            elif ((heavy_allowed is True or name not in self.heavy) and all(d in self.results for d in deps)
                  and all(cost[k] <= free[k] for k in free)):
                self.running[name] = (cost, self.pool.submit(self._execute, task))
                for key in free:
                    free[key] -= cost[key]
            else:
                continue
            del self.pending[name]
        if not self.running and not self.pending:
            self.pool.shutdown(wait=False)
        return dict(running=list(self.running), pending=list(self.pending),
                    results=deepcopy(self.results), free=free)
