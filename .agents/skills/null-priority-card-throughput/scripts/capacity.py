"""Dispatch budgets over controller observations and a read-only host sampler.

Live callers merge measure_host() outside any journal transaction. A synthetic
host of green, heavy (defer local heavy jobs) or critical is useful in tests.
Each queues[name] gives ready, integration and successor ID counts. Optional
maps keyed by stage are forecast (incoming IDs over five minutes), age_seconds
(oldest item), and service_seconds (observed aggregate seconds/ID). Without
forecast, estimate upcoming checkpoints from active_authors, never all claims.
Unknown classes have no replacement openings. Retain the last assess result
for hysteresis. Assessments cannot release a lease or authorize an operation.

qualified counts independent runnable and occupied author lanes. checkpoints
and first_pass (0..1) provide growth evidence. replacements counts spare
portfolios. Optional scouting_seconds, completion_seconds (per author) and
starvation_count size the replacement buffer against recent demand.
idle_scouts/testers count only safe idle unreserved roles, and
reserved_testers includes busy processes. heavy_slots counts remaining local
slots after CPU, memory and I/O reservations. native_builders,
generation_producers, frozen and publishing count active exclusive owners.
"""
import math
import shutil

_SECONDS = {"ready": 3600, "integration": 7200, "successor": 10800}
_HORIZON = 300


def _number(value, name, *, integer=False):
    if (type(value) is not int and (integer or type(value) is not float)
            or value < 0 or not math.isfinite(value)):
        raise ValueError(f"Invalid capacity observation: {name}")
    return value


def _count(data, name, default=0):
    return _number(data.get(name, default), name, integer=True)


def measure_host(disk_root, *, active, limit, queue, reserve_gib=0, heavy_gib,
                 green_streak=0, quota=False, hold=False, model_gib=None, heavy_streak=None,
                 model_commit_gib=None, heavy_commit_gib=None):
    """Subtract pending reservations and measured peaks before testing the floor."""
    import governor

    for n in (active, limit, queue, green_streak):
        _number(n, "host count", integer=True)
    if limit > 129 or type(hold) is not bool or type(quota) is not bool:
        raise ValueError("Invalid governor controls")
    _number(reserve_gib, "reserve_gib")
    if not _number(heavy_gib, "heavy_gib") or (
            model_gib is not None and not _number(model_gib, "model_gib")):
        raise ValueError("Expected positive incremental memory costs")
    if model_gib is None and model_commit_gib is not None:
        raise ValueError("Missing physical model peak")
    if heavy_commit_gib is None:
        heavy_commit_gib = heavy_gib
    if not _number(heavy_commit_gib, "heavy_commit_gib"):
        raise ValueError("Expected positive commit peak")
    cpu, ram, commit = governor.windows_sample()
    _number(commit, "commit_free_gib")
    disk = shutil.disk_usage(disk_root).free / 2**30

    sample = cpu, ram, disk, queue, active, limit, green_streak
    if model_gib is None:
        model = governor.evaluate(*sample, reserve_gib, quota, hold, commit_free_gib=commit)
        model["model_max_add"] = model["max_add"]
    else:
        model = governor.evaluate_model(*sample, reserve_gib, model_gib, quota, hold,
                                        commit_free_gib=commit, model_commit_gib=model_commit_gib,
                                        heavy_gib=heavy_gib, heavy_commit_gib=heavy_commit_gib)
    slots = model["model_max_add"]
    heavy = governor.evaluate(*sample[:-1], green_streak if heavy_streak is None else heavy_streak,
                              model["projected_gib"] + heavy_gib, quota, hold, commit_free_gib=commit,
                              commit_cost=model["projected_commit_gib"] + heavy_commit_gib)
    if heavy["floor_gib"] != model["floor_gib"]:
        raise ValueError("Changed reserve during sampling")
    if model["state"] != "green" or model["green_streak"] < 2:
        host = "critical"
    else:
        host = "green" if heavy["green_streak"] >= 2 and not model.get("model_only") else "heavy"
    return dict(host=host, max_add=slots, governor=model, heavy_governor=heavy)


def _stage(stage, row, limits, latched, expected):
    size = _count(row, stage, None)
    age = _number(row.get("age_seconds", {}).get(stage, 0), "age_seconds")
    incoming = _count(row.get("forecast", {}), stage, expected)
    cost = row.get("service_seconds", {}).get(stage)
    seconds = _SECONDS[stage]
    high, low = limits["high"], limits["low"]
    if cost is None:
        # No credit for unmeasured drainage.
        drain, per_id = 0, seconds / high
    else:
        if not _number(cost, "service_seconds"):
            raise ValueError("Expected positive service time")
        drain, per_id = min(size, int(_HORIZON / cost)), cost
    peak = max(size, size + incoming - drain)
    work = peak * per_id
    clear = peak <= low and (cost is None or work <= seconds / 2) and age <= seconds / 2
    blocked = peak >= high or work >= seconds or age >= seconds or (latched and not clear)
    return dict(ids=size, peak=peak, forecast=incoming, age_seconds=age,
                service_seconds=per_id, estimated=cost is None, work_seconds=work,
                clear=clear, blocked=blocked, room=max(0, min(high, int(seconds / per_id)) - peak))


def _pressure(policy, queues, previous, reasons):
    if not isinstance(queues, dict):
        raise ValueError("Expected queues by dependency class")
    # Retain a latch across a missing sample. Never reuse missing openings.
    blocked = dict(previous.get("blocked", {}))
    stages, openings = {}, {}
    for name, row in queues.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(row, dict):
            raise ValueError("Invalid queue observation")
        for field in ("forecast", "age_seconds", "service_seconds"):
            values = row.get(field, {})
            if not isinstance(values, dict) or values.keys() - _SECONDS.keys():
                raise ValueError(f"Invalid {field} by stage")
        burst = _count(row, "active_authors") * policy["checkpoint_size"]
        estimate = math.ceil(burst * _HORIZON / (60 * policy["session_minutes"][0]))
        stages[name] = {
            stage: _stage(stage, row, policy["watermarks"][stage],
                          stage in blocked.get(name, []), estimate if stage == "ready" else 0)
            for stage in _SECONDS
        }
        held = [k for k, value in stages[name].items() if value["blocked"]]
        if held:
            blocked[name] = held
            reasons.extend(f"{name}:{stage}:backpressure" for stage in held)
            openings[name] = 0
        else:
            blocked.pop(name, None)
            room = min(value["room"] for value in stages[name].values())
            openings[name] = room * 60 * policy["session_minutes"][0] // (
                _HORIZON * policy["checkpoint_size"])
    return dict(known=sorted(queues), paused=sorted(blocked), blocked=blocked,
                stages=stages, openings=openings)


def _buffer(policy, authors, obs):
    latency = _number(obs.get("scouting_seconds", 0), "scouting_seconds")
    interval = _number(obs.get("completion_seconds", policy["session_minutes"][0] * 60),
                       "completion_seconds")
    if not interval:
        raise ValueError("Expected a positive completion interval")
    need = max(math.ceil(authors / 2), math.ceil(authors * latency / interval))
    return min(2 * authors, need + _count(obs, "starvation_count") // 2)


def _staff(policy, obs, previous, pressure, reasons):
    qualified = _count(obs, "qualified")
    passed = _number(obs.get("first_pass", 0), "first_pass")
    if passed > 1:
        raise ValueError("Expected first_pass in [0,1]")
    stages = pressure["stages"].values()
    supply = any(pressure["openings"].values())
    grow = (supply and _count(obs, "checkpoints") > 0 and passed >= .8
            and qualified > policy["authors"] and obs.get("host") in ("green", "heavy"))
    prefix = "expanded_" if grow else ""
    roles = {k: policy[prefix + k] for k in ("authors", "scouts", "testers")}
    if grow:
        roles["authors"] = min(roles["authors"], qualified)
    buffer = _buffer(policy, roles["authors"], obs)
    replacements = _count(obs, "replacements")
    ready = [s["ready"] for s in stages]
    safe = {"scouts": replacements >= buffer, "testers": all(v["clear"] for v in ready)}
    restore = {"scouts": replacements <= buffer // 2, "testers": any(v["blocked"] for v in ready)}
    borrowed = {}
    for role in ("scouts", "testers"):
        retained = previous.get("borrowed", {}).get(role, 0)
        idle = _count(obs, "idle_" + role)
        reserved = _count(obs, "reserved_" + role)
        available = max(0, roles[role] - max(1, reserved))
        demand = max(0, min(qualified, policy["max_authors"]) - roles["authors"])
        count = min(available, demand, max(retained, idle if safe[role] else 0))
        if restore[role] or not supply:
            count = 0
        borrowed[role] = count
        roles[role] -= count
        roles["authors"] += count
    if not supply:
        reasons.append("no open replacement queue")
    elif qualified < roles["authors"]:
        reasons.append("insufficient observed independent supply")
    children = sum(roles.values()) + policy["consolidators"] + policy["certifiers"]
    return dict(**roles, children=children, borrowed=borrowed, replacement_target=buffer)


def assess(policy, observations, previous):
    """Return allocation targets. Dispatch deducts occupied lanes and reservations."""
    reasons = []
    previous = previous or {}
    pressure = _pressure(policy, observations.get("queues", {}), previous, reasons)
    staffing = _staff(policy, observations, previous, pressure, reasons)
    host = observations.get("host")
    author_only = observations.get("governor", {}).get("model_only", False)
    if author_only:
        # Keep the total ceiling so dispatch still deducts existing support.
        staffing.update(scouts=0, testers=0, consolidators=0, certifiers=0)
        reasons.append("measured memory permits bounded authors only")
    threads = host in ("green", "heavy") and staffing["children"] > 0
    heavy_slots = _count(observations, "heavy_slots") if host == "green" and not author_only else 0
    heavy = heavy_slots > 0
    if not threads:
        reasons.append("critical or unknown host pressure or no native capacity")
    if not heavy:
        reasons.append("heavy process capacity unavailable")
    maximum = min(staffing["children"], _count(observations, "max_add", staffing["children"]))

    def free(name):
        return _count(observations, name, 1) == 0

    return dict(**staffing, **pressure, reasons=reasons, threads_allowed=threads,
                author_allowed=threads and staffing["authors"] > 0,
                max_add=maximum if threads else 0, heavy_allowed=heavy, heavy_slots=heavy_slots,
                allow_native=heavy and free("native_builders"),
                allow_generation=heavy and free("generation_producers"),
                allow_freeze=threads and not author_only and free("frozen"),
                allow_publish=threads and not author_only and free("publishing"))
