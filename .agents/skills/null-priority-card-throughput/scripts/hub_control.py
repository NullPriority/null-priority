"""Operator commands and lease-bound decisions for the existing evidence hub."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

import active_target
import campaign_guard as guard
from campaign_config import decode_config, explain_config, resolve_config
from campaign_planner import plan_next
from campaign_view import monitor, role_packet


def _read(path):
    return decode_config(Path(path).read_bytes())


def _identity(settings):
    return settings["identity"]


def _previous(ledger, root, identity):
    latest = None
    with ledger.open("rb") as stream:
        for line in stream:
            guard.require(line.endswith(b"\n"), "incomplete ledger line")
            row = guard.decode(line)
            if row.get("phase") == "planning" and row.get("identity_key") == identity:
                latest = row
    if latest is None:
        return None
    stored = guard.artifact(root, latest["decision"], True)
    guard.require(stored["configuration"]["identity"] == identity, "wrong planning lineage")
    return stored


def plan_for_hub(request, context, snapshot, now, *, previous=None):
    """Caller supplies trusted host limits separately from preferences."""
    context = dict(context)
    if "governor" in context:
        from governor import bounded_capacity
        context["capacity"] = bounded_capacity(context["capacity"], context.pop("governor"))
    config = resolve_config(request, **context)
    state = dict(snapshot)
    if previous is not None:
        guard.require(_identity(config) == _identity(previous["configuration"]), "wrong run")
        if previous["configuration"]["snapshot_id"] == config["snapshot_id"]:
            state["prior_state"] = previous["decision"]["state"]
    outcome = plan_next(state, config["effective"], now)
    return {"configuration": config, "decision": outcome}


def record_plan(target, request, context, snapshot, now):
    """Append only to the established campaign ledger under its current writer lock."""
    from hub_evidence import record, save

    root = Path(target.campaign_root)
    artifacts = root / "artifacts"
    ledger = root / "phase.jsonl"
    lease = Path(target.workspace).parent / "consolidation.json"
    guard.require(Path.cwd().resolve() == Path(target.workspace) and artifacts.is_dir(), "not the hub")
    guard.require("prior_state" not in snapshot, "hub owns the resume state")
    with active_target.writer_lease(lease):
        active_target.require_current(target)
        identity = request["identity"]
        previous = _previous(ledger, artifacts, identity)
        result = plan_for_hub(request, context, snapshot, now, previous=previous)
        settings, plan = result["configuration"], result["decision"]
        # A source alone cannot authorize a new action on another delivery target.
        guard.require(snapshot.get("source") == active_target.checkout_commit(target), "stale source")
        if previous and not plan["actions"] and previous["configuration"] == settings and (
            previous["decision"]["state"] == plan["state"] and previous["target"] == asdict(target)
        ):
            return {"changed": False, "actions": [], "snapshot_id": settings["snapshot_id"]}
        result.update(target=asdict(target), input=save(artifacts, snapshot), observed_at=now)
        config_ref = save(artifacts, settings)
        ref = save(artifacts, result)
        active_target.require_current(target)
        event = dict(run_id=identity["run_id"], wave_id="planning", role="hub",
                     cohort_id="proposed", batch_id=identity.get("assignment_id", identity["role"]),
                     attempt_id=ref["sha256"])
        record(ledger, event, "planning", identity_key=identity, configuration=config_ref, decision=ref)
        return {"changed": True, "configuration": config_ref, "decision": ref,
                "actions": [{"kind": a["kind"], "key": a["key"]} for a in plan["actions"]],
                "reasons": plan["reasons"], "unknowns": plan["unknowns"]}


def authorize_action(target, reference, key, expected_kind, *, source):
    """Reject stale proposals. Applying a proposal still requires the action's own gate."""
    root = Path(target.campaign_root)
    active_target.require_current(target)
    decision = guard.artifact(root / "artifacts", reference, True)
    current = _previous(root / "phase.jsonl", root / "artifacts", _identity(decision["configuration"]))
    guard.require(current == decision and decision["target"] == asdict(target), "superseded proposal")
    view = guard.artifact(root / "artifacts", decision["input"], True)
    guard.require(source == view.get("source") == active_target.checkout_commit(target), "stale proposal")
    matches = [a for a in decision["decision"]["actions"] if a["key"] == key and a["kind"] == expected_kind]
    guard.require(len(matches) == 1, "unplanned action")
    return matches[0]


def handoff_packet(target, reference, key, contract, cards, *, evidence, findings=()):
    """Materialize the authorized complete handoff, never the entire speculative portfolio."""
    action = authorize_action(target, reference, key, "PROPOSE_HANDOFF", source=contract["source"])
    handoff = action["handoff"]
    guard.require(set(contract["assigned_ids"]) == set(handoff["oracle_ids"])
                  and set(contract["claims"]) == set(handoff["write_paths"])
                  and contract.get("owner") == handoff["owner"], "handoff scope changed")
    decision = guard.artifact(Path(target.campaign_root) / "artifacts", reference, True)
    limit = decision["configuration"]["effective"]["control_packet_soft_chars"]
    return role_packet("author", contract, cards, evidence=evidence, findings=findings, max_chars=limit)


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
    for name in ("packet", "qualify", "trace"):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("request", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "status":
            result = monitor(args.ledger, cursor=_read(args.cursor) if args.cursor else None,
                             snapshot=_read(args.snapshot) if args.snapshot else None, wave_id=args.wave_id)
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
                result = resolve_config(settings, **context)
                if args.mode == "explain":
                    result = explain_config(result)
        print(json.dumps(result, allow_nan=False, separators=(",", ":"), sort_keys=True))
        return 0
    except (OSError, TypeError, KeyError, ValueError) as exc:
        print(f"Controller rejected request: {exc}", file=sys.stderr)
        return 2
