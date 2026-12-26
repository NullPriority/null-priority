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


def execution_environment(spec, inherited, python):
    """Pin the actual child inputs rather than accepting a caller-supplied suite label."""
    import hashlib
    from pathlib import Path

    env = spec.get("env")
    runtime = spec.get("runtime")
    guard.require(isinstance(runtime, dict) and set(runtime) <= {"inputs", "focused"}
                  and isinstance(runtime.get("inputs"), dict), "missing runtime proof")
    inputs = runtime["inputs"]
    guard.require(set(inputs) == {"python", "abi", "catalog", "native", "native_receipt"},
                  "missing sealed execution input")
    guard.require(spec["suite"] in {"pinned", "compact"} and spec["backend"] == "focused-unittest",
                  "unsupported focused suite")
    guard.require(isinstance(env, dict) and set(env) == {"MTG_CARD_DB"}, "invalid catalog environment")

    def verify(key, expected=None):
        row = inputs[key]
        guard.require(isinstance(row, dict) and set(row) == {"path", "sha256"}, "invalid " + key)
        path = Path(row["path"])
        guard.require(path.is_absolute() and path.is_file() and path.resolve(strict=True) == path,
                      "invalid file for " + key)
        if expected is not None:
            guard.require(path == Path(expected).resolve(strict=True), "wrong " + key)
        with path.open("rb") as stream:
            guard.require(hashlib.file_digest(stream, "sha256").hexdigest() == row["sha256"], "changed " + key)

    verify("python", python)
    verify("catalog", env["MTG_CARD_DB"])
    verify("native")
    verify("native_receipt")
    guard.require(isinstance(inputs["abi"], str) and inputs["abi"], "missing Python ABI")
    result = {k: v for k, v in inherited.items() if k.upper() not in {"MTG_CARD_DB", "QUORUNE_PINNED_CARD_DB"}}
    result.update(env)
    if spec["suite"] == "pinned":
        result["QUORUNE_PINNED_CARD_DB"] = env["MTG_CARD_DB"]
    return result


def verify_child(spec):
    import importlib.util
    import os
    from pathlib import Path
    import sys

    expected = execution_environment(spec, os.environ, sys.executable)
    guard.require(spec["runtime"]["inputs"]["abi"] == sys.implementation.cache_tag and
                  spec["platform"] == sys.platform, "wrong runtime ABI or platform")
    native = importlib.util.find_spec("_quorune_rules_native")
    guard.require(native and native.origin and Path(native.origin).resolve(strict=True) ==
                  Path(spec["runtime"]["inputs"]["native"]["path"]), "unbound native extension")
    guard.require(all(os.environ.get(k) == expected.get(k) for k in ("MTG_CARD_DB", "QUORUNE_PINNED_CARD_DB")),
                  "child catalog differs from dispatch")


def reserve(root, spec, dispatch, *, managed=False):
    """Reserve one complete union per frozen configuration. Preserve prior attempts."""
    identity = reservation_key(spec)
    # Unpartitioned historical reservations retain the old configuration-wide exclusion.
    legacy = _digest(configuration(spec))
    slot = identity if managed else legacy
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
                      and type(outcome.get("code")) is int
                      and (outcome["code"] != 0 or outcome.get("incomplete") is True),
                      "previous execution not terminal and failed")
    if managed and not retry and (root / ("reservation-" + legacy + ".json")).exists():
        raise FileExistsError("legacy reservation exists")
    reservation = root / ("reservation-" + slot + suffix + ".json")
    with reservation.open("x", encoding="utf8") as stream:
        json.dump(dict(dispatch=dispatch, execution_id=spec["execution_id"], work=identity,
                       retry=retry), stream)
    return reservation


def terminal(folder, spec, code, *, incomplete=False):
    guard.require(type(code) is int, "process is still running")
    row = dict(execution_id=spec["execution_id"], work=reservation_key(spec), code=code)
    if incomplete:
        row["incomplete"] = True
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
