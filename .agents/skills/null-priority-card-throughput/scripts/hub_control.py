"""Operator commands and lease-bound decisions for the existing evidence hub."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import sys
import time

import active_target
import campaign_guard as guard
from campaign_config import decode_config, explain_config, resolve_config
from campaign_planner import plan_next
from campaign_view import monitor, role_packet


def _read(path):
    return decode_config(Path(path).read_bytes())


def _identity(settings):
    return settings["identity"]


def _previous(ledger, root, identity, *, fresh=False):
    latest = None
    with ledger.open("rb") as stream:
        for line in stream:
            guard.require(line.endswith(b"\n"), "incomplete ledger line")
            row = guard.decode(line)
            if row.get("identity_key") == identity:
                if row.get("phase") == "planning":
                    latest = row
                elif row.get("phase") == "planning_blocked":
                    latest = None
    if latest is None:
        return None
    stored = guard.artifact(root, latest["decision"], True)
    guard.require(stored["configuration"]["identity"] == identity, "wrong planning lineage")
    if fresh:
        interval = stored["configuration"]["effective"]["progress_interval_seconds"]
        guard.require(0 <= time.time_ns() - latest["recorded_ns"] < interval * 1_000_000_000,
                      "planning observation expired; remeasure capacity")
    return stored


def plan_for_hub(request, context, snapshot, now, *, previous=None, factory_author=False):
    """Caller supplies trusted host limits separately from preferences."""
    context = dict(context)
    context.pop("control", None)
    context.pop("prospective", None)
    if factory_author:
        guard.require(request["identity"]["role"] in {"author", "bounded_author", "difficult_author"}
                      and "governor" in context and snapshot.get("verification_dispatch") is None,
                      "factory model admission requires a measured author-only request")
    if "governor" in context:
        from governor import bounded_capacity
        context["capacity"] = bounded_capacity(context["capacity"], context.pop("governor"),
                                               factory_author=factory_author)
    config = resolve_config(request, **context)
    state = dict(snapshot)
    if previous is not None:
        guard.require(_identity(config) == _identity(previous["configuration"]), "wrong run")
        if previous["configuration"]["snapshot_id"] == config["snapshot_id"]:
            state["prior_state"] = previous["decision"]["state"]
    outcome = plan_next(state, config["effective"], now, factory_author=factory_author)
    result = {"configuration": config, "decision": outcome}
    if factory_author:
        result["factory_author"] = True
        outcome["actions"] = [a for a in outcome["actions"] if a["kind"] == "PROPOSE_HANDOFF"]
    return result


def _check_control(control, artifacts, ledger):
    guard.require(isinstance(control, dict) and set(control) == {"controller_id", "wave", "assignment_ref"},
                  "missing leased controller identity")
    assignment, _ = _legacy_seal(ledger.parent, artifacts, ledger, control["wave"], control["assignment_ref"],
                                  control["controller_id"])
    return assignment["run_id"]


def _check_lanes(target, artifacts, control, settings, capabilities, prospective):
    """Replay any non-default host evidence before recording and applying."""
    from provider_adapter import resolve_role, role_inventory, verify_prospective_policy

    role = settings["identity"]["role"]
    policy = settings["effective"]
    review = resolve_role("certifier", {}, capabilities=capabilities, reviewer_route=policy["reviewer_route"])
    guard.require(review["available"], "independent review lane unavailable")
    if review["provider"] != "gemini":
        guard.require(prospective is None, "unexpected prospective review authority")
    for job, runtime in ((role, policy["runtime"]), ("certifier", review)):
        if runtime["provider"] == "openai":
            continue
        from native_admission import usable

        inventory = role_inventory(capabilities, job)
        guard.require(runtime["provider"] == "gemini" and runtime["host"] == "antigravity"
                      and runtime["available"], "missing native role inventory")
        ref = inventory["qualification_ref"]
        evidence = usable(artifacts, ref, job, runtime, target, control["controller_id"])
        if job == "certifier":
            guard.require(isinstance(prospective, dict)
                          and prospective.get("qualification", {}).get("native_ref") == ref,
                          "missing prospective native authorization")
            approval = verify_prospective_policy(artifacts, **prospective)
            successor = guard.artifact(artifacts, prospective["successor_ref"], True)
            guard.require(approval["qualification"] == evidence
                          and approval["reviewer_route"] == policy["reviewer_route"]
                          and successor["assignment_sha256"] == control["assignment_ref"]["sha256"]
                          and successor["run_id"] == settings["identity"]["run_id"],
                          "wrong native successor or authority")


def _admitted_input(snapshot, context, configuration, *, target, artifacts, control, prospective,
                    factory_author=False):
    """A preview is not authority. Fail closed on missing hub measurements."""
    from governor import bounded_capacity

    metrics = snapshot.get("metrics", {})
    guard.require(isinstance(metrics, dict) and type(metrics.get("observation_id")) is str
                  and metrics["observation_id"].strip(), "missing current observation")
    for key in ("review_available", "native_available", "stable_inputs"):
        guard.require(metrics.get(key) is True, "missing or negative " + key)
    for key in ("review_capacity", "verification_capacity"):
        guard.require(type(metrics.get(key)) is int and metrics[key] > 0, "missing " + key)
    role = configuration["identity"]["role"]
    policy = configuration["effective"]
    guard.require(role in {"hub", "mapper", "author", "bounded_author", "difficult_author"}
                  and policy["runtime"]["available"] and configuration["observed_matches_route"] is not False,
                  "unavailable or mismatched operation role")
    _check_lanes(target, artifacts, control, configuration, context.get("capabilities"), prospective)
    capacity = context["capacity"]
    guard.require("active_authors" in capacity and "max_heavy_producers" in capacity, "missing occupied capacity")
    bounded_capacity(capacity, context.get("governor"), factory_author=factory_author)
    guard.require(context["governor"]["state"] == "green", "host pressure forbids new operations")
    for card in snapshot.get("cards", []):
        guard.require(card.get("classification") is not None and
                      (card["classification"] not in {"new", "repair"} or
                       card.get("eligible") is True and card.get("source_qualified") is True),
                      "unqualified demand")
    if generation := snapshot.get("generation"):
        guard.require(generation["source"] == snapshot.get("source"), "stale generation source")
        active = metrics.get("active_heavy_producers")
        guard.require(type(active) is int and active >= 0, "missing producer occupancy")
        if not factory_author and any(row["status"] == "missing" for row in generation["owners"]) and not any(
                row["status"] == "running" for row in generation["owners"]):
            guard.require(active < policy["max_heavy_producers"], "producer capacity exhausted")


def _execution_id(target, key):
    return guard.digest(json.dumps([target.revision, key]).encode())


def _dispatch_epoch(target, controller_id, factory_author):
    """Bind handoff proposals to one uninterrupted admission period."""
    from factory_fence import permit

    row = permit(target, controller_id, factory_author=factory_author)
    if row and "factory_mode" in row:
        return guard.digest(json.dumps(row, sort_keys=True).encode())
    return None


def _retry_handoff(target, artifacts, ledger, control, actions, retry):
    """One new approval per terminal rejection. Never reopen the original action."""
    prior, rejected = retry
    episode = _execution_id(target, prior["approved_action"])
    history = [r for r in _rows(ledger) if r.get("attempt_id") == episode]
    guard.require(history and history[-1]["phase"] == "action_done"
                  and history[-1].get("factory_request") == prior["key"]
                  and guard.artifact(artifacts, history[-1]["receipt"], True) == prior,
                  "unconfirmed factory approval")
    refusal = guard.artifact(artifacts, {"path": rejected, "sha256": rejected}, True)
    decision = guard.artifact(artifacts, prior["decision"], True)
    guard.require(decision["control"] == control and decision.get("factory_author") is True
                  and refusal["kind"] == "rejected" and refusal["key"] == prior["key"]
                  and refusal["controller"] == control["controller_id"], "wrong factory rejection")
    for item in actions:
        handoff = item["handoff"]
        if (sorted(handoff["oracle_ids"]) == sorted(prior["ids"])
                and sorted(handoff["write_paths"]) == sorted(prior["writes"])):
            item["retry_of"] = prior["approved_action"]
            item["rejection"] = rejected
            item["key"] = guard.digest(("factory-retry:" + episode).encode())


def record_plan(target, request, context, snapshot, now, *, factory_author=False, factory_retry=None,
                factory_request=None):
    """Only a verified hub can make a plan actionable. Re-propose until acknowledged."""
    from hub_evidence import record, save

    artifacts, ledger, lease = _lineage(target)
    guard.require("prior_state" not in snapshot, "hub owns the resume state")
    context = dict(context)
    control = context.pop("control", None)
    prospective = context.pop("prospective", None)
    guard.require(type(target) is active_target.Snapshot and target.revision, "new work requires a committed target")
    with active_target.writer_lease(lease):
        active_target.require_current(target)
        guard.require(_check_control(control, artifacts, ledger) == request["identity"]["run_id"],
                      "wrong controller run")
        if factory_request is not None:
            guard.require(factory_author is True and factory_request, "invalid factory request")
            # Do not supersede a completed but not yet pinned approval on replay.
            earlier = [r for r in _rows(ledger) if r.get("factory_request") == factory_request]
            guard.require(not earlier or earlier[-1]["phase"] == "action_retry",
                          "recover or reconcile existing factory approval")
        identity = request["identity"]
        epoch = None
        if identity["role"] != "hub":
            epoch = _dispatch_epoch(target, control["controller_id"], factory_author)
        previous = _previous(ledger, artifacts, identity)
        if previous and (previous["target"] != asdict(target) or previous.get("control") != control):
            previous = None
        # Advisory de-duplication must never consume an unexecuted proposal.
        state = dict(snapshot)
        if previous:
            state["prior_state"] = {**previous["decision"]["state"], "action_keys": []}
        settings = None
        try:
            result = plan_for_hub(request, context, state, now, factory_author=factory_author)
            settings, plan = result["configuration"], result["decision"]
            _admitted_input(snapshot, context, settings, target=target, artifacts=artifacts,
                            control=control, prospective=prospective, factory_author=factory_author)
        except ValueError:
            if previous is not None and (factory_author or settings is not None):
                settings = settings or previous["configuration"]
                record(ledger, dict(run_id=identity["run_id"], wave_id="planning", role="hub",
                                    cohort_id="blocked", batch_id="hub", attempt_id=settings["snapshot_id"]),
                       "planning_blocked", identity_key=identity)
            raise
        guard.require(snapshot.get("source") == active_target.checkout_commit(target), "stale source")
        if settings["identity"]["role"] == "hub":
            plan["actions"] = [a for a in plan["actions"] if a["kind"] != "PROPOSE_HANDOFF"]
        else:
            plan["actions"] = [a for a in plan["actions"] if a["kind"] == "PROPOSE_HANDOFF"]
        if snapshot.get("verification_dispatch") is not None:
            guard.require(identity["role"] == "hub", "verification requires the hub role")
            plan["actions"].extend(_test_actions(target, artifacts, snapshot, control, settings))
        if factory_retry is not None:
            guard.require(factory_author is True and factory_retry[0]["source"] == snapshot["source"],
                          "invalid author retry")
            _retry_handoff(target, artifacts, ledger, control, plan["actions"], factory_retry)
        done = {row["attempt_id"] for row in _rows(ledger) if row.get("phase") == "action_done"}
        plan["actions"] = [a for a in plan["actions"] if _execution_id(target, a["key"]) not in done]
        result.update(target=asdict(target), input=save(artifacts, snapshot), control=control)
        if factory_request is not None:
            result["factory_request"] = factory_request
        if epoch is not None:
            result["dispatch_epoch"] = epoch
        if any(x["provider"] == "gemini" for x in (settings["effective"]["runtime"],
                                                    settings["effective"]["reviewer_route"])):
            result["native_lanes"] = dict(capabilities=context["capabilities"], prospective=prospective)
            if prospective is not None and snapshot.get("verification_dispatch") is not None:
                dispatch = guard.artifact(artifacts, snapshot["verification_dispatch"], True)
                guard.require(dispatch["plan_sha256"] == prospective["successor_ref"]["sha256"],
                              "dispatch outside prospective review")
        pending = [{"kind": a["kind"], "key": a["key"]} for a in plan["actions"]]
        if previous and result == {k: v for k, v in previous.items() if k != "observed_at"}:
            return {"changed": False, "actions": [], "pending": pending,
                    "decision": save(artifacts, previous), "snapshot_id": settings["snapshot_id"]}
        result["observed_at"] = now
        config_ref = save(artifacts, settings)
        ref = save(artifacts, result)
        active_target.require_current(target)
        event = dict(run_id=identity["run_id"], wave_id="planning", role="hub",
                     cohort_id="proposed", batch_id=identity.get("assignment_id", identity["role"]),
                     attempt_id=ref["sha256"])
        record(ledger, event, "planning", identity_key=identity, configuration=config_ref, decision=ref)
        return {"changed": True, "configuration": config_ref, "decision": ref, "actions": pending,
                "reasons": plan["reasons"], "unknowns": plan["unknowns"]}


def authorize_action(target, reference, key, expected_kind, *, source, factory_author=False):
    """Reject stale proposals. Applying a proposal still requires the action's own gate."""
    root = Path(target.campaign_root)
    active_target.require_current(target)
    decision = guard.artifact(root / "artifacts", reference, True)
    current = _previous(root / "phase.jsonl", root / "artifacts", _identity(decision["configuration"]), fresh=True)
    guard.require(current == decision and decision["target"] == asdict(target), "superseded proposal")
    _check_control(decision.get("control"), root / "artifacts", root / "phase.jsonl")
    guard.require(decision.get("factory_author", False) is factory_author, "wrong dispatcher")
    if expected_kind == "PROPOSE_HANDOFF":
        epoch = _dispatch_epoch(target, decision["control"]["controller_id"], factory_author)
        guard.require(decision.get("dispatch_epoch") == epoch, "dispatcher changed since proposal")
    config = decision["configuration"]
    policy = config["effective"]
    if any(item["provider"] == "gemini" for item in (policy["runtime"], policy["reviewer_route"])):
        lanes = decision.get("native_lanes")
        guard.require(isinstance(lanes, dict), "missing live native evidence")
        _check_lanes(target, root / "artifacts", decision["control"], config, **lanes)
    view = guard.artifact(root / "artifacts", decision["input"], True)
    guard.require(source == view.get("source") == active_target.checkout_commit(target), "stale proposal")
    matches = [a for a in decision["decision"]["actions"] if a["key"] == key and a["kind"] == expected_kind]
    guard.require(len(matches) == 1, "unplanned action")
    return matches[0]


def apply_action(target, reference, key, expected_kind, *, source, operation, controller_id,
                 factory_author=False, factory_request=None):
    """Apply a single latest proposal through the trusted operator's own admission gate."""
    artifacts, ledger, hold = _lineage(target)
    with active_target.writer_lease(hold):
        action = authorize_action(target, reference, key, expected_kind, source=source,
                                  factory_author=factory_author)
        decision = guard.artifact(artifacts, reference, True)
        control = decision["control"]
        guard.require(control["controller_id"] == controller_id, "wrong action controller")
        guard.require(expected_kind != "WAIT_FOR_EXISTING_OWNER", "observe the existing producer")
        config = decision["configuration"]
        identity = dict(run_id=config["identity"]["run_id"], wave_id=control["wave"], role="hub",
                        cohort_id="planned", batch_id=action.get("batch_id", "hub"),
                        attempt_id=_execution_id(target, key), controller_id=controller_id, proposal=reference,
                        action_key=key, source=source, target_revision=target.revision)
        guard.require(decision.get("factory_request") == factory_request, "different factory request")
        if factory_request is not None:
            guard.require(factory_author and expected_kind == "PROPOSE_HANDOFF" and factory_request,
                          "invalid factory request")
            identity["factory_request"] = factory_request
        environment = active_target.launch_env(target)
        return _apply(artifacts, ledger, identity, action, operation, environment)


def _test_actions(target, artifacts, snapshot, control, settings):
    from hub_jobs import configuration, reservation_key

    ref = snapshot["verification_dispatch"]
    dispatch = guard.artifact(artifacts, ref, True)
    guard.require(dispatch.get("target_revision") == target.revision
                  and dispatch["controller_id"] == control["controller_id"], "wrong dispatch target")
    digest = dispatch["plan_sha256"]
    plan = guard.artifact(artifacts, {"path": digest, "sha256": digest}, True)
    cards, authors, _, included, jobs = guard.validate_plan(plan)
    assignment = guard.artifact(artifacts, control["assignment_ref"], True)
    guard.validate_assignment(assignment, control["assignment_ref"]["sha256"], plan, cards, included, jobs)
    guard.envelope(dispatch, plan)
    guard.require(plan["reviewer_route"] == settings["effective"]["reviewer_route"], "wrong sealed review lane")
    guard.require(type(dispatch["agent_id"]) is str and dispatch["agent_id"].strip()
                  and dispatch["agent_id"] != plan["controller_id"] and dispatch["agent_id"] not in authors,
                  "reviewer not independent")
    guard.require(plan["cohort_id"] == dispatch["cohort_id"] == snapshot["frozen_cohort"]
                  and plan["assignment_sha256"] == control["assignment_ref"]["sha256"]
                  and plan["candidate"]["commit"] == snapshot["source"], "wrong frozen plan")
    guard.require(set(jobs) == set(dispatch["jobs"]), "verification job scope changed")
    result, seen = [], {}
    for name, selectors in jobs.items():
        spec = dispatch["jobs"][name]
        guard.require(spec["job_id"] == name and spec["candidate"] == plan["candidate"]
                      and set(spec["required_selectors"]) == selectors, "wrong verification selection")
        group = json.dumps(configuration(spec), sort_keys=True)
        claimed = seen.setdefault(group, set())
        guard.require(claimed.isdisjoint(selectors), "overlapping verification partitions")
        claimed.update(selectors)
        key = guard.digest(json.dumps([reservation_key(spec), spec.get("retry")], sort_keys=True).encode())
        result.append(dict(kind="RUN_FOCUSED_TEST", dispatch=ref, job_id=name, key=key))
    return result


def handoff_packet(target, reference, key, contract, cards, *, evidence, findings=(), factory_author=False):
    """Materialize the authorized complete handoff, never the entire speculative portfolio."""
    action = authorize_action(target, reference, key, "PROPOSE_HANDOFF", source=contract["source"],
                              factory_author=factory_author)
    handoff = action["handoff"]
    guard.require(set(contract["assigned_ids"]) == set(handoff["oracle_ids"])
                  and set(contract["claims"]) == set(handoff["write_paths"])
                  and contract.get("owner") == handoff["owner"], "handoff scope changed")
    decision = guard.artifact(Path(target.campaign_root) / "artifacts", reference, True)
    limit = decision["configuration"]["effective"]["control_packet_soft_chars"]
    role = "mapper" if decision["configuration"]["identity"]["role"] == "mapper" else "author"
    return role_packet(role, contract, cards, evidence=evidence, findings=findings, max_chars=limit)



def _lineage(target):
    root = Path(target.campaign_root)
    artifacts = active_target._path(root / "artifacts")
    journal, hold = active_target._paths(asdict(target), None, None)
    guard.require(Path.cwd().resolve() == Path(target.workspace), "operation requires the held checkout")
    return artifacts, journal, hold


def _rows(ledger):
    with ledger.open("rb") as stream:
        for line in stream:
            guard.require(line.endswith(b"\n"), "incomplete campaign record")
            yield guard.decode(line)


def _apply(artifacts, ledger, identity, action, operation, environment):
    """Claim before any effect, retain unknown outcomes until explicitly reconciled."""
    from hub_evidence import record, save

    key = identity["attempt_id"]
    previous = [r for r in _rows(ledger) if r.get("attempt_id") == key
                and r.get("phase") in {"action_started", "action_done", "action_retry"}]
    if previous:
        last = previous[-1]
        if last["phase"] == "action_done":
            return guard.artifact(artifacts, last["receipt"], True)
        guard.require(last["phase"] == "action_retry", "action already started; reconcile before retry")
    record(ledger, identity, "action_started", action=save(artifacts, action))
    receipt = operation(action, environment)
    guard.require(isinstance(receipt, dict) and receipt, "operation requires a durable receipt")
    record(ledger, identity, "action_done", receipt=save(artifacts, receipt))
    return receipt


def reconcile_interruption(target, *, attempt_id, controller_id, evidence_ref, verify):
    """Record an independent terminal observation. Never repeat ambiguous side effects."""
    from hub_evidence import record, save

    artifacts, ledger, hold = _lineage(target)
    guard.sha(attempt_id, 64, "operation identity")
    with active_target.writer_lease(hold):
        rows = [row for row in _rows(ledger) if row.get("attempt_id") == attempt_id]
        guard.require(rows and rows[-1]["phase"] == "action_started", "no interrupted action")
        row = rows[-1]
        guard.require(row["role"] == "hub" and row["controller_id"] == controller_id, "wrong action owner")
        if row.get("lease_sha256"):
            active_target.require_held(target)
            guard.require(row["lease_sha256"] == target.lease_sha256, "different legacy hold")
        else:
            active_target.require_current(target)
            guard.require(row["target_revision"] == target.revision, "different target")
        evidence = guard.artifact(artifacts, evidence_ref, True)
        guard.require(evidence.get("attempt_id") == attempt_id and evidence.get("reason")
                      and evidence["outcome"] in {"completed", "never_started"}
                      and verify(row, evidence) is True, "unverified operation outcome")
        identity = {k: v for k, v in row.items() if k not in {"action", "phase", "recorded_ns"}}
        if evidence["outcome"] == "completed":
            result = evidence.get("receipt")
            guard.require(type(result) is dict and result, "missing completion receipt")
            record(ledger, identity, "action_done", receipt=save(artifacts, result), recovery=evidence_ref)
        else:
            record(ledger, identity, "action_retry", recovery=evidence_ref)


def _legacy_seal(root, artifacts, ledger, wave, assignment_ref, controller_id):
    guard.require(isinstance(wave, str) and re.fullmatch(r"[A-Za-z0-9_-]+", wave), "invalid wave")
    folder = active_target._path(root / wave)
    seal = _read(folder / "seal.json")
    guard.require(assignment_ref == seal["assignment"], "wrong sealed assignment")
    records = {}
    for name in ("assignment", "contract"):
        data = guard.artifact(artifacts, seal[name])
        guard.require(data == (folder / (name + ".json")).read_bytes(), "sealed inputs changed")
        records[name] = guard.decode(data)
    assignment, contract = records["assignment"], records["contract"]
    guard.require(controller_id and controller_id == assignment["controller_id"]
                  and contract["key"] == wave, "wrong wave or controller")
    guard.require(any(
        row.get("role") == "hub" and row.get("phase") in {"submitted", "sealed", "reconciled_submission"}
        and row.get("run_id") == assignment["run_id"]
        and row.get("wave_id") == wave and row.get("assignment_sha256") == assignment_ref["sha256"]
        for row in _rows(ledger)
    ), "assignment has no prior hub evidence")
    return assignment, contract


def apply_legacy(target, *, assignment_ref, controller_id, source, work_id, operation, wave):
    """Continue one already sealed wave. The operator supplies a trusted, noninteractive callback.

    Do not call an external lock-taking publisher inside the callback. Its own
    controller must recheck the reviewed source and live selection at commit.
    """
    artifacts, ledger, hold = _lineage(target)
    guard.require(type(work_id) is str and work_id.strip() == work_id and work_id, "stable work ID required")
    with active_target.writer_lease(hold):
        assignment, contract = _legacy_seal(ledger.parent, artifacts, ledger, wave, assignment_ref, controller_id)
        env = active_target.require_held(target)
        base = active_target._sha(contract["base"])
        guard.require(active_target.checkout_commit(target) == active_target._sha(source), "stale legacy source")
        active_target._run(target.workspace, "git", "--no-optional-locks", "merge-base", "--is-ancestor", base, source)
        key = guard.digest(json.dumps([assignment_ref["sha256"], source, work_id]).encode())
        identity = dict(run_id=assignment["run_id"], wave_id=wave, role="hub", cohort_id="legacy",
                        batch_id="hub", attempt_id=key, assignment_sha256=assignment_ref["sha256"],
                        work_id=work_id, source=source, controller_id=controller_id, lease_sha256=target.lease_sha256)
        return _apply(artifacts, ledger, identity, assignment, operation, env)


def command(argv):
    if argv and argv[0] == "target":
        return active_target.controller(argv[1:])
    parser = argparse.ArgumentParser(prog="hub_evidence.py", allow_abbrev=False)
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("resolve", "explain", "plan", "record-plan"):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("request", type=Path)
        p.add_argument("--context", type=Path, required=True)
        if name in ("plan", "record-plan"):
            p.add_argument("--snapshot", type=Path, required=True)
            p.add_argument("--now", required=True)
    p = sub.add_parser("status", allow_abbrev=False)
    p.add_argument("ledger", type=Path)
    p.add_argument("--cursor", type=Path)
    p.add_argument("--snapshot", type=Path)
    p.add_argument("--wave-id")
    for name in ("packet", "qualify", "trace", "native-issue", "native-capture"):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("request", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "status":
            result = monitor(args.ledger, cursor=_read(args.cursor) if args.cursor else None,
                             snapshot=_read(args.snapshot) if args.snapshot else None, wave_id=args.wave_id)
        elif args.mode in ("native-issue", "native-capture"):
            from native_admission import capture, issue
            handler = issue if args.mode == "native-issue" else capture
            result = handler(active_target.resolve(), **_read(args.request))
        elif args.mode == "packet":
            data = _read(args.request)
            result = handoff_packet(active_target.resolve(), **data)
        elif args.mode == "qualify":
            from provider_adapter import qualify_reconciled_lane
            result = qualify_reconciled_lane(**_read(args.request))
        elif args.mode == "trace":
            from hub_evidence import trace_submissions
            result = trace_submissions(**_read(args.request))
        else:
            settings = _read(args.request)
            context = _read(args.context)
            if args.mode == "record-plan":
                result = record_plan(active_target.resolve(), settings, context, _read(args.snapshot), args.now)
            elif args.mode == "plan":
                result = plan_for_hub(settings, context, _read(args.snapshot), args.now)
            else:
                context.pop("control", None)
                context.pop("prospective", None)
                if "governor" in context:
                    from governor import bounded_capacity
                    context["capacity"] = bounded_capacity(context["capacity"], context.pop("governor"))
                result = resolve_config(settings, **context)
                if args.mode == "explain":
                    result = explain_config(result)
        print(json.dumps(result, allow_nan=False, separators=(",", ":"), sort_keys=True))
        return 0
    except (OSError, TypeError, KeyError, ValueError) as exc:
        print(f"Controller rejected request: {exc}", file=sys.stderr)
        return 2
