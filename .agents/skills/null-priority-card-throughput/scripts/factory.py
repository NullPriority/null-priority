"""Coordinator-only entry point. Native tools are invoked by the operator, outside all locks."""
import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
import subprocess

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[3])]

import active_target
from campaign_guard import decode, require, artifact
from capacity import measure_host
from dispatch import Dispatcher
from hub_control import _lineage
from metrics import report
import migration
from policy import resolve
from portfolios import prepare
from runtime import capabilities, codex_events


def utc():
    return datetime.now(UTC).isoformat()


def settings(data):
    return resolve(data.get("request", {}), data.get("controls", {}))


def observe_native(state):
    events, unknown = [], {}
    for key, row in state.get("requests", {}).items():
        runtime = row["runtime"]
        if runtime["kind"] in {"completed", "released", "rejected"}:
            continue
        try:
            observed = codex_events(runtime, runtime.get("agent_id"), runtime["parent_id"])
            if not observed:
                unknown[key] = "no native receipt yet"
            if observed and "authorization" not in row:
                raise ValueError("unauthorized native session")
            events.extend(observed)
        except (OSError, ValueError) as exc:
            unknown[key] = str(exc)
    return events, unknown


def status(state, now):
    bound = state["binding"]
    return dict(controller=bound["controller"], policy=bound["policy"],
                requests={k: r["runtime"]["kind"] for k, r in state.get("requests", {}).items()},
                dispatch=state.get("dispatch"), capacity=state.get("capacity"),
                benchmark=report(state["events"], bound["session_start"], bound["author_start"], now))


def admission(target, state):
    """The writer must check the fence again before committing a reservation."""
    binding = migration.current(target, state)
    from factory_fence import permit
    permit(target, binding["controller"], factory_author=True)


def set_intake(target, paused):
    """Fence new work without relinquishing live claims, evidence or the controller."""
    from factory_fence import authority
    _, ledger, lease = _lineage(target)
    with active_target.writer_lease(lease):
        active_target.require_current(target)
        state = migration.database(target).read()
        bound = migration.current(target, state)
        row = authority(ledger)
        if row.get("intake_paused", False) is not paused:
            migration._record(ledger, bound, bound["controller"], "active",
                              intake_paused=paused, prior_epoch=row["recorded_ns"])
        require(authority(ledger).get("intake_paused", False) is paused, "intake transition failed")
        return dict(intake_paused=paused, controller=bound["controller"])


def authorize(target, journal, action, evidence, *, retry=False):
    """Hub admission is distinct from native tool admission. Never resend a spawn."""
    from bridge import admit, recover

    row = journal.read()["requests"][action["key"]]
    require(row["runtime"]["kind"] in {"spawn_requested", "continued"} and
            "authorization" not in row, "already sent or unresolved request")
    if row["role"] == "author":
        receipt = recover(target, row) if retry else None
        if not receipt:
            request = dict(action, portfolio=row["portfolio"],
                           requested_model=row["runtime"]["requested_model"],
                           requested_effort=row["runtime"]["requested_effort"])
            receipt = admit(target, request, evidence, journal=journal)
    else:
        receipt = {"scope": "read-only", "job": row["portfolio"]["id"]}

    def pin(state):
        admission(target, state)
        stored = state["requests"][action["key"]]
        require(stored == row, "request changed during admission")
        stored["authorization"] = receipt

    with active_target.writer_lease(_lineage(target)[2]):
        active_target.require_current(target)
        journal.update(pin)
    return {**action, "authorization": receipt, "model": row["runtime"]["requested_model"],
            "effort": row["runtime"]["requested_effort"]}


def pressure(target, policy, data):
    sample = data["resources"]
    args = {k: sample[k] for k in ("active", "queue", "heavy_gib", "quota", "hold")}
    args["reserve_gib"] = sample.get("reserve_gib", 0)
    args["model_commit_gib"] = sample.get("model_commit_gib")
    args["heavy_commit_gib"] = sample.get("heavy_commit_gib")
    args["limit"] = policy["max_children"]
    args["model_gib"] = sample.get("model_gib")
    first = measure_host(target.workspace, **args)
    second = measure_host(target.workspace, green_streak=first["governor"]["green_streak"],
                          heavy_streak=first["heavy_governor"]["green_streak"], **args)
    require(first["governor"]["floor_gib"] == second["governor"]["floor_gib"],
            "Changed reserve between samples")
    return second


def qualify(target, state, data, observed, policy):
    """Only use currently sealed checkpoints. Never infer ancestry from a packet."""
    from bridge import _scope

    protected = set(state["leases"]["inherited"]["ids"]) | set(data["protected_ids"])
    prepared = prepare(data["cards"], data["proven_routes"], protected,
                       policy, accepted_ids=data["accepted_ids"])
    pending = state["leases"].get("claims", {})
    jobs = {p["id"]: p for p in prepared["portfolios"]}
    jobs.update({c["portfolio"]["id"]: c["portfolio"] for c in pending.values()})
    valid, blocked, verified = {}, {}, {}
    observed.update(live=True, held_ids=sorted(protected), admissible=valid,
                    verified_predecessors=verified, sources={})
    head = active_target.checkout_commit(target) if data["admissions"] else None
    for name, job in jobs.items():
        if name not in data["admissions"]:
            blocked[name] = "missing sealed handoff"
            continue
        try:
            evidence = data["admissions"][name]
            index = evidence.get("index", 0)
            require(evidence["context"]["control"]["controller_id"] == state["binding"]["controller"],
                    "different checkpoint controller")
            _scope(target, dict(index=index, source=head, portfolio=job), evidence)
            if index:
                key, = (k for k, c in pending.items() if c["portfolio"]["id"] == name)
                seals = pending[key]["seals"]
                require(len(seals) == index, "unacknowledged predecessor")
                commit = seals[-1]["commit"]
                check = subprocess.run(["git", "merge-base", "--is-ancestor", commit, head],
                                       cwd=target.workspace, check=False)
                require(check.returncode == 0, "missing integrated predecessor")
                verified[key] = commit
                observed["sources"][key] = head
            valid[name] = index
        except (ValueError, KeyError, IndexError, OSError) as exc:
            blocked[name] = str(exc)
    return prepared, blocked


def tick(target, journal, data):
    state = journal.read()
    admission(target, state)
    policy = state["binding"]["policy"]
    controller = state["binding"]["controller"]
    events, unknown = observe_native(state)
    host = pressure(target, policy, data)
    now = utc()
    observed = dict(data["observations"], **host)
    from bridge import FACTORY_MODEL, FACTORY_EFFORT
    for job in observed.get("support", []):
        job.update(requested_model=FACTORY_MODEL, requested_effort=FACTORY_EFFORT)
    observed.update(controller=controller, parent_id=controller, requested_model=FACTORY_MODEL,
                    requested_effort=FACTORY_EFFORT, can_continue=True)
    operator = Dispatcher(journal, policy, guard=lambda s: admission(target, s))
    prepared, blocked = qualify(target, state, data, observed, policy)
    qualified = [job for job in prepared["portfolios"] if job["id"] in observed["admissible"]]
    with active_target.writer_lease(_lineage(target)[2]):
        active_target.require_current(target)
        actions = operator.tick(qualified, observed, now, events=events)
    approved = []
    for action in actions:
        try:
            evidence = data["admissions"].get(action["portfolio"])
            if action["role"] == "author":
                require(evidence is not None, "missing checkpoint seal")
                evidence.update(observed=now)
                evidence["context"]["governor"] = host["governor"]
            approved.append(authorize(target, journal, action, evidence))
        except (KeyError, ValueError, OSError) as exc:
            # Keep the reservation until verified reconciliation. No automatic retry.
            blocked[action["key"]] = str(exc)
    return dict(actions=approved, blocked=blocked, prerequisites=prepared["blockers"],
                native_unknown=unknown, host=host, dispatch=journal.read()["dispatch"])


def operate(command, data):
    if command == "settings":
        return {"policy": settings(data), "adapter": capabilities()}
    target = active_target.resolve()
    artifacts, _, lease = _lineage(target)
    if command in {"pause", "resume"}:
        return set_intake(target, command == "pause")
    if command == "upgrade":
        return migration.upgrade(target, data["review"])
    if command == "advance":
        return migration.advance(target)
    if command == "activate":
        migration.activate(target, data["inventory"], settings(data), data["review"],
                           data["session_start"], data["author_start"], data["history"])
    if command == "rollback":
        migration.rollback(target, data["inventory"])
        return {"mode": "legacy"}
    journal = migration.database(target)
    if command == "tick":
        return tick(target, journal, data)
    state = journal.read()
    migration.current(target, state)
    operator = Dispatcher(journal, state["binding"]["policy"])
    if command == "retry":
        admission(target, state)
        row = state["requests"][data["key"]]
        require(row["role"] == "author" and "authorization" not in row and
                row["runtime"]["kind"] in {"spawn_requested", "continued"},
                "only a never-emitted author request can resume")
        require(not codex_events(row["runtime"], row["runtime"].get("agent_id"),
                                 state["binding"]["controller"]), "native receipt exists")
        observed = dict(data["observations"], **pressure(target, state["binding"]["policy"], data))
        qualify(target, state, data, observed, state["binding"]["policy"])
        name = row["portfolio"]["id"]
        step = row["portfolio"]["checkpoints"][row["index"]]
        from capacity import assess
        budget = assess(state["binding"]["policy"], observed, state.get("capacity"))
        queue = row["portfolio"].get("queue", "default")
        require(budget["max_add"] and budget["author_allowed"] and queue in budget["known"] and
                queue not in budget["paused"] and observed["admissible"].get(name) == row["index"] and
                not set(step["ids"]).intersection(observed["held_ids"]) and not observed.get("halt"),
                "retry needs fresh admission")
        action = {k: v for k, v in row.items() if k not in ("portfolio", "runtime", "number")}
        action.update(portfolio=name, kind="continue" if row.get("predecessor") else "spawn")
        evidence = data["admissions"][name]
        evidence.update(observed=utc())
        evidence["context"]["governor"] = observed["governor"]
        return authorize(target, journal, action, evidence, retry=True)
    if command == "reconcile":
        events, unknown = observe_native(state)
        with active_target.writer_lease(lease):
            migration.current(target, journal.read())
            pending = operator.reconcile(events, utc())
        return {"unobserved": pending, "unknown": unknown}
    if command == "measure":
        # Preserve original gate evidence. A measurement cannot update an assignment or verdict.
        from metrics import STAGES
        observation = artifact(artifacts, data["reference"], True)
        require(observation["controller"] == state["binding"]["controller"] and
                observation["kind"] in {*STAGES, "cache_hit", "cache_miss", "invalidation"}
                and "lane" not in observation, "expected a controller measurement")
        artifact(artifacts, observation["evidence"])
        with active_target.writer_lease(lease):
            def append(saved):
                migration.current(target, saved)
                if observation not in saved["events"]:
                    saved["events"].append(observation)
                    status(saved, utc())
            journal.update(append)
        return {"observation": data["reference"]}
    if command == "receipt":
        event = artifact(artifacts, data["reference"], True)
        with active_target.writer_lease(lease):
            state = journal.read()
            migration.current(target, state)
            capture(operator, state, event, artifacts)
        return {"recorded": event["key"]}
    from factory_fence import authority
    return dict(status(state, utc()),
                intake_paused=authority(artifacts.parent / "phase.jsonl").get("intake_paused", False))


def capture(operator, state, event, artifacts):
    """The sole operator pins verified private receipts. Workers cannot self-release."""
    row = state["requests"][event["key"]]
    kind = event["kind"]
    require(kind in {"admitted", "uncertain", "rejected", "working", "waiting", "checkpoint",
                     "blocked", "acknowledge", "released"}, "observe native turns via reconcile")
    require("authorization" in row or kind in {"rejected", "released"}, "not authorized")
    receipt = event.get("receipt")
    if row.get("rejected") and kind == "released" and row["role"] == "author":
        require(receipt and set(receipt) == {"key", "rejected"} and receipt["key"] == row["key"],
                "verify the pre-start rejection")
    if receipt:
        require(kind in {"acknowledge", "checkpoint", "released"}, "unexpected receipt")
        for field in ("rejected",) if "rejected" in receipt else ("handoff", "ack"):
            ref = receipt[field]
            evidence = artifact(artifacts, {"path": ref, "sha256": ref}, True)
            require(evidence["key"] == row["key"] and evidence["kind"] == field and
                    evidence["controller"] == state["binding"]["controller"], "wrong handoff")
            if field != "rejected":
                require(all(evidence[k] == receipt[k] for k in ("source", "commit", "index", "unresolved"))
                        and evidence["ids"] == row["authorization"]["ids"], "different checkpoint")
        if "ack" in receipt:
            require(evidence["handoff"] == receipt["handoff"], "wrong acknowledgement")
    if kind == "acknowledge":
        operator.acknowledge(event["key"], receipt)
    else:
        operator.observe(event)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("settings", "pause", "resume", "upgrade", "activate", "tick", "reconcile",
                                            "receipt", "measure", "status", "advance", "retry", "rollback"))
    parser.add_argument("input", type=Path, nargs="?")
    args = parser.parse_args()
    result = operate(args.command, decode(args.input.read_bytes()) if args.input else {})
    print(json.dumps(result, sort_keys=True, allow_nan=False))
