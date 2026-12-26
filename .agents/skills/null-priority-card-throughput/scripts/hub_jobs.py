"""Deterministic reservations and duration-aware planning for the existing test hub."""
from __future__ import annotations

from collections import defaultdict
import json
import math

import campaign_guard as guard


def _digest(data):
    return guard.digest(json.dumps(data, sort_keys=True, allow_nan=False,
                                   separators=(",", ":")).encode())


def configuration(spec):
    return {**{key: spec[key] for key in ("candidate", "platform", "backend", "suite")},
            "env": spec.get("env", {}), "runtime": spec.get("runtime", {})}


def reservation_key(spec):
    """A work identity includes the complete selector and parameter obligations."""
    cases = spec.get("required_subcases", {})
    selectors = guard.strings(spec["required_selectors"], "required selectors")
    guard.require(isinstance(cases, dict) and set(cases) <= set(selectors), "foreign case obligation")
    for tokens in cases.values():
        guard.strings(tokens, "subcases")
        for token in tokens:
            guard.sha(token, 64, "subcase fingerprint")
    return _digest(dict(configuration(spec), selectors=sorted(selectors),
                        cases={k: sorted(v) for k, v in cases.items()}))


def reserve(root, spec, dispatch):
    """Reserve one complete union per frozen configuration. Preserve prior attempts."""
    slot = _digest(configuration(spec))
    identity = reservation_key(spec)
    retry = spec.get("retry")
    suffix = ""
    if retry is not None:
        guard.require(isinstance(retry, dict) and set(retry) == {"previous", "reason"}
                      and isinstance(retry["reason"], str) and retry["reason"].strip()
                      and isinstance(retry["previous"], str) and retry["previous"]
                      and retry["previous"] != spec["execution_id"], "explicit retry needs its failed predecessor")
        suffix = "-" + guard.digest(retry["previous"].encode())
        previous = root / suffix[1:]
        request = guard.decode((previous / "request.json").read_bytes())
        guard.require(request["execution_id"] == retry["previous"]
                      and reservation_key(request) == identity, "retry scope changed")
        outcome = guard.decode((previous / "terminal.json").read_bytes())
        guard.require(outcome["execution_id"] == retry["previous"] and outcome["work"] == identity
                      and type(outcome.get("code")) is int and outcome["code"] != 0,
                      "previous execution not terminal and failed")
    reservation = root / ("reservation-" + slot + suffix + ".json")
    with reservation.open("x", encoding="utf8") as stream:
        json.dump(dict(dispatch=dispatch, execution_id=spec["execution_id"], work=identity,
                       retry=retry), stream)
    return reservation


def terminal(folder, spec, code):
    guard.require(type(code) is int, "process is still running")
    row = dict(execution_id=spec["execution_id"], work=reservation_key(spec), code=code)
    path = folder / "terminal.json"
    try:
        with path.open("x", encoding="utf8") as stream:
            json.dump(row, stream)
    except FileExistsError:
        guard.require(guard.decode(path.read_bytes()) == row, "terminal evidence changed")


def partition(selectors, seconds, setup, slots):
    """Balance historical module service and setup without splitting shared fixtures."""
    guard.require(type(slots) is int and slots > 0, "positive shard count required")
    group = defaultdict(list)
    for selector in sorted(guard.strings(selectors, "selectors")):
        module = selector.rsplit(".", 2)[0]
        group[module].append(selector)
    values = [*seconds.values(), *setup.values()]
    guard.require(all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in values),
                  "invalid duration")
    unknown = sorted(set(selectors) - set(seconds))
    known = sorted(seconds[k] for k in selectors if k in seconds)
    fallback = known[len(known) // 2] if known else 1
    costs = {k: setup.get(k, 0) + sum(seconds.get(i, fallback) for i in ids)
             for k, ids in group.items()}
    shards = [{"selectors": [], "estimate_seconds": 0} for _ in range(min(slots, len(group)))]
    for module in sorted(group, key=lambda k: (-costs[k], k)):
        shard = min(shards, key=lambda row: (row["estimate_seconds"], len(row["selectors"])))
        shard["selectors"].extend(group[module])
        shard["estimate_seconds"] += costs[module]
    return {"shards": shards, "unknown": unknown}


def case_token(parameters):
    """Hash stable application-provided subtest parameters instead of logging their values."""
    return _digest(dict(parameters))
