"""Project a cycle from the verified journal. This module never mutates campaign state."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import flow_queue
import flow_verify


def require(value, why):
    if not value:
        raise ValueError(why)


def read(path):
    def mapping(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate input keys")
        return result
    return json.loads(Path(path).read_bytes(), object_pairs_hook=mapping)


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def settings(overrides=None):
    cfg = read(Path(__file__).resolve().parents[1] / "flow.json")
    for key, value in (overrides or {}).items():
        require(key in cfg and isinstance(cfg[key], dict) and isinstance(value, dict), f"Bad group {key}")
        require(not value.keys() - cfg[key].keys(), f"Unknown option in {key}")
        cfg[key].update(value)
    team, queue, verify, check = (cfg[k] for k in ("team", "queue", "verification", "checkpoint"))
    numbers = [team["authors"], team["refill_seconds"], queue["packet_size"], queue["rounds"],
               queue["aging_minutes"], verify["batch_cards"], verify["max_wait_minutes"],
               verify["initial_processes"], verify["max_processes"], check["accepted_cards"]]
    require(all(type(v) is int and v > 0 for v in numbers), "Expected positive integers")
    require(team["authors"] <= 128 and queue["rounds"] >= 2, "Invalid team or stock")
    require(type(team["rust_enabled"]) is bool, "Use true or false for rust_enabled")
    require(team["author_effort"] in ("medium", "light"), "Use medium or light for routine implementation")
    require(all(team[k] in ("low", "light", "medium", "high") for k in team if k.endswith("_effort")),
            "Unknown effort")
    require(verify["initial_processes"] <= verify["max_processes"], "Invalid process limits")
    require(type(verify["screen_first"]) is bool, "Use true or false for screen_first")
    require(verify["group_by"] in ("module", "class"), "Choose fixture scope")
    require(verify["catalogs"] == ["compact", "pinned"], "Both catalogs are required")
    for val in (check["elapsed_hours"], verify["reserve_gib"], verify["margin_gib"]):
        require(type(val) in (float, int) and math.isfinite(val) and val > 0, "Expected a finite positive value")
    require(verify["reserve_gib"] >= 2, "Preserve the machine safety floor")
    limit = cfg["limits"]["stop_remaining_percent"]
    require(type(limit) is int and 0 <= limit < 100, "Invalid stop percentage")
    return cfg


def _number(value):
    require(type(value) in (float, int) and math.isfinite(value) and value >= 0, "Invalid observation")
    return value


def _ids(values):
    require(isinstance(values, list) and all(type(s) is str and s and s.strip() == s for s in values),
            "Canonical IDs must be nonempty strings")
    return {x.casefold() for x in values}


def observe(snapshot, cfg):
    """Project one decision. The host supplies trusted observed inputs; no role is impersonated."""
    mode = snapshot["mode"]
    require(mode in ("run", "drain", "pause"), "Unknown mode")
    head, tree = snapshot["head"], snapshot["tree"]
    require(all(isinstance(x, str) and re.fullmatch(r"[0-9a-f]{40}", x) for x in (head, tree)),
            "Expected frozen commit and tree")
    limit, v, team = cfg["limits"]["stop_remaining_percent"], cfg["verification"], cfg["team"]
    windows = snapshot.get("remaining_percent", [])
    require(isinstance(windows, list) and all(_number(x) <= 100 for x in windows), "Bad usage observation")
    reason = None
    if windows and min(windows) <= limit:
        mode, reason = "pause", "usage_limit"
    elif limit and not windows:
        mode, reason = "pause", "usage_unknown"
    accepted, held = (_ids(snapshot[k]) for k in ("accepted", "held"))
    require(not accepted & held, "Resolve conflicting status")
    completed = _ids(snapshot["submitted"]) - accepted - held
    accepted_at_checkpoint = _ids(snapshot["checkpoint"]["accepted"])
    net = len(accepted - accepted_at_checkpoint) - len(accepted_at_checkpoint - accepted)
    age = _number(snapshot["checkpoint"]["elapsed_hours"])
    due = (net >= cfg["checkpoint"]["accepted_cards"] or age >= cfg["checkpoint"]["elapsed_hours"])
    seconds = _number(snapshot.get("oldest_submission_seconds", 0))
    busy = snapshot["busy"]
    require(type(busy) is list, "Busy roster required")
    in_flight = set()
    for active in busy:
        ids = _ids(active["oracle_ids"])
        require(not (ids & in_flight), "An ID has two active authors")
        in_flight.update(ids)
    require(not completed & in_flight, "Reconcile submitted and active attempts")
    require(type(snapshot["team_limit"]) is int and 0 <= snapshot["team_limit"] <= 128,
            "Supply the agreed child count")
    support = ["test_consolidator", "independent_verifier"]
    if due or snapshot.get("publishing"):
        support.append("checkpoint")
    if team["rust_enabled"]:
        support.append("rust_performance")
    other = snapshot.get("other_children", 0)
    require(type(other) is int and other >= 0, "Count other actual support children")
    free = max(0, snapshot["team_limit"] - other)
    # Preserve actual seats. Support never evicts running authors.
    support = support[:max(0, free - max(len(busy), int(mode == "run" and bool(snapshot.get("candidates")))))]
    authors = min(team["authors"], max(0, free - len(support)))
    admission = snapshot.get("available_author_starts", 0)
    require(type(admission) is int and admission >= 0, "Use measured admission capacity")
    idle = min(admission, max(0, authors - len(busy))) if mode == "run" else 0
    queue = dict(cfg["queue"], authors=max(1, authors or team["authors"]))
    for key in ("proven_routes", "protected_paths", "protected_writes", "protected_ids",
                "original_releases", "as_of", "release_as_of"):
        if key in snapshot:
            queue[key] = snapshot[key]
    rows = snapshot.get("candidates", []) if mode == "run" else []
    require(all(row.get("source") == head for row in rows), "Reinspect stale queue sources")
    inventory = flow_queue.plan(rows, queue, busy=busy, held=sorted(held | completed),
                                accepted=sorted(accepted))
    available = inventory["packets"][:idle]
    needs_test = bool(completed) and (len(completed) >= v["batch_cards"] or mode == "drain"
                or seconds >= 60 * v["max_wait_minutes"] or bool(snapshot.get("repair_ready"))
                or bool(snapshot.get("source_exhausted")) or bool(snapshot.get("dependency_blocked")))
    testing = snapshot.get("testing", False)
    require(type(testing) is bool, "Invalid test lease")
    if mode == "pause":
        group = "checkpoint_only"
    elif testing:
        group = "attach"
    elif needs_test:
        group = "freeze"
    else:
        group = "accumulate"
    # Return every ready packet in a common immutable snapshot. Consumption requires
    # the existing transactional controller and fresh file ownership checks.
    return dict(controller_input_sha256=digest(snapshot), settings_sha256=digest(cfg),
                source=head, tree=tree, mode=mode, reason=reason, author_limit=authors,
                support=support, queue=inventory, pulls=[p["packet_id"] for p in available],
                refill=mode == "run" and inventory["stock"]["replenish"],
                verification=dict(action=group, pending=sorted(completed)),
                checkpoint=dict(review_due=due, net=net, elapsed_hours=age,
                                attach=bool(snapshot.get("publishing"))),
                scout_enabled="rust_performance" in support and mode != "pause",
                advisory_only=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["settings", "queue", "pulse", "verify", "screen", "review-ready", "route"])
    p.add_argument("input", nargs="?")
    p.add_argument("--config", help="Partial JSON overlay on flow.json")
    p.add_argument("--pair-fixtures", action="store_true",
                   help="verify only: keep fixture groups separate and pair short catalog tasks first")
    args = p.parse_args(argv)
    if args.pair_fixtures and args.operation != "verify":
        p.error("--pair-fixtures requires verify")
    cfg = settings(read(args.config) if args.config else {})
    if args.operation == "settings":
        return cfg
    if not args.input:
        p.error("supply an input JSON file")
    data = read(args.input)
    if args.operation == "pulse":
        return observe(data, cfg)
    if args.operation == "queue":
        q = dict(cfg["queue"], authors=cfg["team"]["authors"])
        q.update(data.get("planning", {}))
        return flow_queue.plan(data["cards"], q, busy=data.get("busy", []),
                               accepted=data.get("accepted", []), held=data.get("held", []))
    if args.operation == "verify":
        v = cfg["verification"].copy()
        history = data.get("history", {})
        identity = data["identity"]
        permitted = {"head", "tree", "attempt", "environment", "inventory", "cold_seconds", "inputs_sha256"}
        require(set(identity) <= permitted, "Put resource limits in the campaign profile")
        require({"attempt", "head", "tree"} <= identity.keys(), "Fresh source and attempt required")
        v.update(identity)
        limit = cfg["verification"]["max_processes"]
        trials = history.get("samples", [])
        requested = v.get("initial_processes") if not trials else limit
        v["max_processes"] = min(v["max_processes"], requested, limit)
        return flow_verify.plan(data["cards"], v, resources=data["resources"], history=history,
                                pair_fixtures=args.pair_fixtures)
    if args.operation == "screen":
        return flow_verify.screen(data["plan"], data["receipts"])
    if args.operation == "review-ready":
        return flow_verify.review_ready(data["plan"], data["receipts"],
                                        handed_off=data.get("handed_off", ()))
    result = flow_verify.route(data["plan"], data["receipts"])
    result["acceptance"] = False
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(main(), sort_keys=True, indent=2, allow_nan=False))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        sys.exit(f"Input rejected: {exc}")
