"""Offline cohort planning and routing. No discovery, execution or acceptance."""
from collections import defaultdict
from hashlib import sha256
import json
import math
import re


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _name(value):
    _need(isinstance(value, str) and value.strip() == value and value, "missing identity")
    return value


def _list(values):
    _need(isinstance(values, list) and values, "expected nonempty list")
    return values


def _number(value, integer=False):
    _need((type(value) is int or (not integer and type(value) is float))
          and math.isfinite(value) and value >= 0, "bad measurement")
    return value


def _source(cards, config, key):
    value = _name(config.get(key, cards[0].get(key)))
    _need(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", value)
          and all(c.get(key, value) == value for c in cards)
          and (key in config or all(key in c for c in cards)), "missing or mixed " + key)
    return value


def _selector(raw):
    name = _name(raw).removeprefix("tests.")
    _need(all(s.isidentifier() for s in name.split(".")), "bad selector")
    return name


def _method(name):
    parts = name.split(".")
    return len(parts) >= 3 and parts[-1].startswith("test_")


def _index(inventory):
    names = [_selector(s) for s in _list(inventory)]
    _need(len(names) == len(set(names)) and all(map(_method, names)), "bad inventory")
    prefixes = defaultdict(list)
    for name in names:
        parts = name.split(".")
        for count in range(len(parts) - 2, len(parts) + 1):
            prefixes[".".join(parts[:count])].append(name)
    return prefixes


def _expand(selector, inventory):
    if inventory is None:
        _need(_method(selector), "broad selector needs a closed inventory")
        return [selector]
    return _list(inventory.get(selector))


def _capacity(resources, config, history):
    r = resources
    limits = [_number(v, True) for v in
              (r["cpu"], r["slots"], config.get("max_processes", 8))]
    for free, peak in (("physical_free_gib", "peak_gib"), ("commit_free_gib", "peak_commit_gib")):
        cost = _number(r[peak])
        _need(cost > 0, "missing peak")
        limits.append(math.floor((_number(r[free]) - max(2, _number(config.get("reserve_gib", 2)))
                                  - _number(config.get("margin_gib", 1))) / cost))
    cap = max(0, min(limits))
    # Compare like-for-like cohorts. Prefer fewer processes on equal throughput.
    rates = defaultdict(list)
    for sample in history.get("samples", []):
        n = _number(sample["processes"], True)
        rate = _number(sample["cases_per_second"])
        if 0 < n <= cap:
            rates[n].append(rate)
    return max(rates, key=lambda n: (sum(rates[n]) / len(rates[n]), -n)) if rates else cap


def _owners(cards, config):
    owners = defaultdict(set)
    workers = {}
    indexes = {}
    exclusive = set()
    early = set()
    catalogs = _list(config.get("catalogs", ["compact", "pinned"]))
    _need(len(set(catalogs)) == len(catalogs), "duplicate catalog")
    for card in cards:
        oid = _name(card["oracle_id"]).casefold()
        _need(oid not in workers, "duplicate oracle_id")
        workers[oid] = dict(worker=_name(card["worker"]),
                            write_paths=sorted({_name(p) for p in _list(card["write_paths"])}))
        for item in _list(card["tests"]):
            spec = dict(selector=item) if isinstance(item, str) else item
            name = _selector(spec["selector"])
            env = _name(spec.get("environment", config.get("environment", "default")))
            first = spec.get("screen", False)
            _need(type(first) is bool and (not first or _method(name)), "screen needs an exact method and bool")
            alone = spec.get("exclusive", False)
            _need(type(alone) is bool, "bad isolation flag")
            lanes = [spec["catalog"]] if "catalog" in spec else catalogs
            for lane in lanes:
                _need(_name(lane) in catalogs, "unexpected catalog")
                if "inventory" in config and (lane, env) not in indexes:
                    indexes[lane, env] = _index(config["inventory"][lane][env])
                methods = indexes.get((lane, env))
                for s in _expand(name, methods):
                    if s.startswith("local."):
                        gate = "compact" if s.split(".")[-1].startswith("test_compact_") else "pinned"
                        _need(lane == gate, "provide the correct local gate catalog")
                    owners[lane, env, s].add(oid)
                    if first:
                        early.add((lane, env, s))
                    if alone or s.startswith("local."):
                        exclusive.add((lane, env, s.rsplit(".", 2)[0]))
    return owners, workers, exclusive, early


def _review_digest(schedule):
    data = {k: v for k, v in schedule.items() if k != "review_sha256"}
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _paired_order(tasks, stage, group_by):
    """Finish short pairs first within the same nonexclusive stage."""
    pairs = defaultdict(list)
    by_id = {t["task_id"]: t for t in tasks}
    for tid in stage:
        task = by_id[tid]
        fixture = task["selectors"][0].rsplit(".", 1 if group_by == "class" else 2)[0]
        pairs[task["environment"], fixture].append(tid)
    def cost(key):
        return sum(by_id[tid]["seconds"] for tid in pairs[key]), key
    return [tid for key in sorted(pairs, key=cost) for tid in pairs[key]]


def plan(cards, config, *, resources, history=None, pair_fixtures=False):
    """Return a frozen-source schedule. Invalid or incomplete inputs are rejected."""
    _need(type(pair_fixtures) is bool, "invalid fixture pairing flag")
    head = _source(_list(cards), config, "head")
    tree = _source(cards, config, "tree")
    history = history or {}
    attempt = _name(config.get("attempt", "initial"))
    n = _capacity(resources, config, history)
    owners, workers, exclusive, early = _owners(cards, config)
    inputs = config.get("inputs_sha256")
    _need(inputs is None or re.fullmatch("[0-9a-f]{64}", _name(inputs)), "bad input digest")
    failed = history.get("failed_selectors", [])
    _need(isinstance(failed, list), "bad failure history")
    previous = {_selector(s) for s in failed}
    _need(all(_method(s) for s in previous), "failure history needs exact methods")
    # A past failure is scheduling information only. It cannot add or drop coverage.
    early.update(k for k in owners if k[2] in previous)
    if not config.get("screen_first", True):
        early.clear()
    # Where the same test runs in both lanes, screen the cheaper one first.
    early = {(lane, env, s) for lane, env, s in early
             if lane == "compact" or ("compact", env, s) not in early}
    early_exclusive = {(lane, env, s.rsplit(".", 2)[0]) for lane, env, s in early} & exclusive
    group = config.get("group_by", "module")
    _need(group in ("module", "class"), "bad grouping")
    batches = defaultdict(lambda: defaultdict(list))
    for lane, env, s in sorted(owners):
        module = s.rsplit(".", 2)[0]
        alone = (lane, env, module) in exclusive
        key = module if alone or group == "module" else s.rsplit(".", 1)[0]
        first = (lane, env, s) in early or (lane, env, module) in early_exclusive
        batches[first, lane, env, alone][key].append(s)
    tasks, stages = [], []
    # Independent environments share the same global process and memory limit.
    regular = defaultdict(list)
    def order(item):
        first, lane, env, alone = item
        return not first, not alone, lane, env
    for first, lane, env, alone in sorted(batches, key=order):
        groups = batches[first, lane, env, alone]
        profile = history.get("timings", {}).get(lane, {}).get(env, {})
        times = profile.get("seconds", {})
        setup = profile.get("setup", {})
        costs = {key: _number(setup.get(key, 0)) + sum(
            _number(times.get(s, config.get("cold_seconds", 4.25))) for s in values)
            for key, values in groups.items()}
        separate = alone or pair_fixtures
        width = len(groups) if separate else min(len(groups), max(n, 1))
        bins = [dict(seconds=0, selectors=[]) for _ in range(width)]
        for index, key in enumerate(sorted(groups, key=lambda k: (-costs[k], k))):
            row = bins[index] if separate else min(bins, key=lambda b: (b["seconds"], len(b["selectors"])))
            row["seconds"] += costs[key]
            row["selectors"].extend(groups[key])
        stage = []
        for row in bins:
            ids = {s: sorted(owners[lane, env, s]) for s in row["selectors"]}
            row.update(catalog=lane, environment=env, exclusive=alone, owners=ids, screen=first)
            payload = [attempt, head, tree, inputs, lane, env, alone, first, ids, workers]
            row["task_id"] = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            tasks.append(row)
            if alone:
                regular[first, True].append([row["task_id"]])
            else:
                stage.append(row["task_id"])
        if stage:
            regular[first, False].append(stage)
    for first in (True, False):
        stages.extend(regular[first, True])
        queues = regular[first, False]
        if queues:
            # Interleave large jobs from each catalog. Start at most n at a time.
            stage = [queue[i] for i in range(max(map(len, queues))) for queue in queues if i < len(queue)]
            stages.append(_paired_order(tasks, stage, group) if pair_fixtures else stage)
    schedule = dict(head=head, tree=tree, inputs_sha256=inputs, attempt=attempt, processes=n,
                    tasks=tasks, stages=stages if n else [],
                    cards=workers, status="ready" if n else "blocked")
    schedule["review_sha256"] = _review_digest(schedule)
    return schedule


def _check(task, receipts, source):
    expected = task["selectors"]
    if len(receipts) != 1:
        return "duplicate_receipt" if receipts else "missing_receipt", expected
    result = receipts[0]
    if any(result.get(k) != v for k, v in source.items()):
        return "stale_source", expected
    if any(result.get(k) != task[k] for k in ("catalog", "environment")):
        return "wrong_context", expected
    if result.get("status") not in ("pass", "fail"):
        return "setup_or_execution_error", expected
    cases = result.get("cases")
    if not isinstance(cases, list) or any(not isinstance(c, dict) or
            not isinstance(c.get("selector"), str) for c in cases):
        return "bad_cases", expected
    by_id = {c["selector"]: c.get("status") for c in cases}
    if len(by_id) != len(cases) or set(by_id) != set(expected):
        return "case_inventory_mismatch", expected
    failed = [s for s in expected if by_id[s] != "pass"]
    if (bool(failed) != (result["status"] == "fail")
            or any(status not in ("pass", "fail") for status in by_id.values())):
        return "invalid_outcome", expected
    return "failed_case", failed


def route(plan, results):
    """Route complete task receipts against a trusted plan for the current source."""
    receipts = defaultdict(list)
    known = {t["task_id"] for t in plan["tasks"]}
    _need(known and len(known) == len(plan["tasks"]), "invalid task inventory")
    error = None
    for r in results:
        if not isinstance(r, dict) or not isinstance(r.get("task_id"), str) or r["task_id"] not in known:
            error = "unknown_receipt"
        else:
            receipts[r["task_id"]].append(r)
    if plan["status"] != "ready":
        error = "no_capacity"
    cards = {oid: dict(info, status="pass", failures=[]) for oid, info in plan["cards"].items()}
    source = {k: plan[k] for k in ("head", "tree")}
    failures, rerun = [], []
    for task in plan["tasks"]:
        tid = task["task_id"]
        reason, selectors = ((error, task["selectors"]) if error else
                             _check(task, receipts[tid], source))
        if not selectors:
            continue
        context = {k: task[k] for k in ("catalog", "environment", "exclusive")}
        rerun.append(dict(context, selectors=selectors))
        for s in selectors:
            ids = task["owners"][s]
            failures.append(dict(context, task_id=tid, selector=s, reason=reason,
                                 oracle_ids=ids, workers=sorted({cards[i]["worker"] for i in ids})))
            for oid in ids:
                cards[oid]["status"] = "blocked"
                cards[oid]["failures"].append(len(failures) - 1)
    return dict(source, status="blocked" if failures else "pass", cards=cards,
                failures=failures, rerun=rerun)


def review_ready(plan, receipts, *, handed_off=()):
    """Queue independent inspection from a complete plan and receipts so far.

    Task IDs bind the attempt, source, input digest, execution context and
    selector owners. The caller retains the plan and records handoffs. This
    read-only view cannot accept a card, release a stage or change the roster.
    """
    _need(plan.get("review_sha256") == _review_digest(plan),
          "review-ready needs the complete frozen plan from verify")
    _need(isinstance(receipts, list), "expected receipt list")
    _need(isinstance(handed_off, (list, tuple)) and all(
        isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key) for key in handed_off
    ), "expected review handoff IDs")
    sent = set(handed_off)
    tasks = _list(plan["tasks"])
    cards = plan["cards"]
    _need(isinstance(cards, dict) and cards, "missing card inventory")
    required = {oid: set() for oid in cards}
    for task in tasks:
        tid = task["task_id"]
        owners = task["owners"]
        selectors = _list(task["selectors"])
        _need(len(owners) == len(selectors) and set(owners) == set(selectors),
              "review needs the full selector inventory")
        for ids in owners.values():
            for oid in _list(ids):
                _need(oid in required, "unknown card owner")
                required[oid].add(tid)
    _need(all(required.values()), "card without verification tasks")
    if plan["status"] == "ready":
        scheduled = [tid for stage in plan["stages"] for tid in stage]
        _need(len(scheduled) == len(tasks) and set(scheduled) == {t["task_id"] for t in tasks},
              "review needs all stages, including unfinished work")

    routed = route(plan, receipts)
    pending, errors = defaultdict(set), defaultdict(list)
    failures = []
    for problem in routed["failures"]:
        if problem["reason"] == "missing_receipt":
            for oid in problem["oracle_ids"]:
                pending[oid].add(problem["task_id"])
        else:
            for oid in problem["oracle_ids"]:
                errors[oid].append(len(failures))
            failures.append(problem)

    rows, ready = {}, []
    for oid in sorted(cards):
        task_ids = sorted(required[oid])
        key = sha256(json.dumps([oid, task_ids]).encode()).hexdigest()
        if errors[oid]:
            state = "blocked"
        elif pending[oid]:
            state = "waiting"
        elif key in sent:
            state = "handed_off"
        else:
            state = "ready"
            ready.append(oid)
        rows[oid] = dict(status=state, handoff_id=key, task_ids=task_ids,
                         waiting=sorted(pending[oid]), failures=errors[oid])
    return dict(head=plan["head"], tree=plan["tree"], attempt=plan["attempt"],
                inputs_sha256=plan["inputs_sha256"], acceptance=False, ready=ready,
                cards=rows, failures=failures)


def screen(plan, receipts):
    """Release the remaining queue only after its exact early receipts pass."""
    initial = [t for t in plan["tasks"] if t.get("screen")]
    ids = {t["task_id"] for t in initial}
    _need(len(ids) == len(initial), "duplicate screen task")
    if initial:
        checked = route(dict(plan, tasks=initial), receipts)
        failures = checked["failures"]
    else:
        _need(not receipts, "unexpected screen receipts")
        failures = []
    ready = not failures and plan["status"] == "ready"
    remaining = [[tid for tid in group if tid not in ids] for group in plan["stages"]]
    return dict(status="continue" if ready else "blocked", acceptance=False,
                failures=failures, stages=[row for row in remaining if row] if ready else [])
