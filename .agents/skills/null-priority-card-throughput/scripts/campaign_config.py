"""Pure policy resolution for one campaign role. No launch, grant or receipt.

The controller supplies authority, capacity, sealed constraints and observations
separately from the override layers. An explanation never qualifies a runtime.
"""

import argparse
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re

from campaign_guard import unique_object
from provider_adapter import (
    default_profile,
    default_reviewer_route,
    resolve_reviewer_route,
    resolve_role,
    validate_reviewer_route,
    validate_role_settings,
    validate_route_shape,
)


_LAYERS = ("profile", "campaign", "run", "role", "assignment")
_TOKENS = {"max_uncached_input_tokens", "max_output_tokens"}
_LIMITS = {"author_cap", "max_heavy_producers", "deadline_utc", *_TOKENS}
_INVARIANTS = {
    "reserve_independent_review_capacity": True,
    "frozen_candidates": 1,
    "successor_assemblies": 1,
    "reuse_policy": "verified-owner-inputs",
}
_DEFAULTS = {
    **_INVARIANTS,
    "initial_authors": 3,
    "author_cap": 6,
    "owner_lookahead_ids": 40,
    "proven_batch_target": 10,
    "proven_batch_max": 20,
    "canary_size": 1,
    "idle_coalesce_max_seconds": 600,
    "ready_age_soft_limit_seconds": 900,
    "ready_service_high_cycles": 1.0,
    "ready_service_low_cycles": 0.5,
    "cohort_target": 60,
    "publication_interval_minutes": 60,
    "control_packet_soft_chars": 6000,
    "delta_packet_soft_chars": 2000,
    "progress_interval_seconds": 1800,
    "max_heavy_producers": 1,
    "coalesce_in_successor": True,
    "generation_mode": "unknown",
    "expected_critical_path_seconds": None,
    "completion_reserve_seconds": 0,
    "ready_age_override_reason": None,
    "deadline_utc": None,
    "max_uncached_input_tokens": None,
    "max_output_tokens": None,
}
_POLICY = {*_DEFAULTS, "reviewer_route", "profile_id"}
_ZERO_ALLOWED = {"initial_authors", "author_cap", "expected_critical_path_seconds",
                 "completion_reserve_seconds", "idle_coalesce_max_seconds", "max_heavy_producers", *_TOKENS}


def _fields(obj, label, required=(), optional=()):
    if type(obj) is not dict or any(type(k) is not str for k in obj):
        raise ValueError(f"{label} must be a JSON object")
    unknown = obj.keys() - set(required) - set(optional)
    missing = set(required) - obj.keys()
    if missing or unknown:
        raise ValueError(f"{label} missing {sorted(missing)}, unknown {sorted(unknown)}")


def _text(value, name):
    if type(value) is not str or not value or value.strip() != value or not value.isprintable():
        raise ValueError(f"invalid {name}")


def _count(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _deadline(value):
    _text(value, "deadline_utc")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)", value):
        raise ValueError("deadline_utc requires an ISO UTC timestamp")
    return datetime.fromisoformat(value)


def _validate(key, value):
    if key in _INVARIANTS:
        expected = _INVARIANTS[key]
        if type(value) is not type(expected) or value != expected:
            raise ValueError(f"fixed policy {key} must be {expected!r}")
    elif key == "reviewer_route":
        validate_reviewer_route(value)
    elif key == "profile_id":
        _text(value, key)
    elif _DEFAULTS[key] is None and value is None:
        return
    elif key == "deadline_utc":
        _deadline(value)
    elif key == "ready_age_override_reason":
        _text(value, key)
    elif key == "generation_mode":
        if type(value) is not str or value not in {"unknown", "cold", "warm", "cached", "history_only"}:
            raise ValueError("unsupported generation_mode")
    elif key == "coalesce_in_successor":
        if type(value) is not bool:
            raise ValueError("coalesce_in_successor must be boolean")
    elif key in ("ready_service_high_cycles", "ready_service_low_cycles"):
        if type(value) not in (int, float) or value < 0 or (type(value) is float and not math.isfinite(value)):
            raise ValueError(f"invalid {key}")
    else:
        _count(value, key, 0 if key in _ZERO_ALLOWED else 1)
        if key == "canary_size" and value > 5:
            raise ValueError("canary_size must be between 1 and 5")


def _runtime_fields(settings, role, profile):
    _fields(settings, role, optional=("alias", "model_id", "effort", "tier"))
    for key, value in settings.items():
        _text(value, key)
    validate_role_settings(role, {"profile": profile, **settings})


def _preferences(request, role):
    values = {**_DEFAULTS, "profile_id": default_profile(), "reviewer_route": default_reviewer_route()}
    sources = dict.fromkeys(values, "defaults")
    runtime, origins = {}, {}
    for layer in _LAYERS:
        policy = request.get(layer, {})
        _fields(policy, layer, optional=(*_POLICY, "roles", "all_roles", "runtime"))
        profile = policy.get("profile_id", values["profile_id"])
        if profile != values["profile_id"]:
            runtime.clear()
            origins.clear()
        for key in _POLICY.intersection(policy):
            _validate(key, policy[key])
            values[key], sources[key] = deepcopy(policy[key]), layer
        roles = policy.get("roles", {})
        if type(roles) is not dict:
            raise ValueError(f"{layer}.roles must be an object")
        for name, fields in roles.items():
            _text(name, "role")
            _runtime_fields(fields, name, profile)
        shared = policy.get("all_roles", {})
        _fields(shared, "all_roles", optional=("model_id", "effort", "tier"))
        for key, value in shared.items():
            _text(value, key)
        updates = [("all_roles", {} if role in ("certifier", "bookkeeping") else shared),
                   (f"roles.{role}", roles.get(role, {})), ("runtime", policy.get("runtime", {}))]
        for scope, settings in updates:
            _runtime_fields(settings, role, profile)
            if "alias" in settings:
                runtime.clear()
                origins.clear()
            runtime.update(settings)
            origins.update(dict.fromkeys(settings, f"{layer}.{scope}"))
    return {**values, "runtime": runtime}, {**sources, "runtime": origins}


def _limit(effective, owners, authority, capacity):
    for source, bounds in (("authority", authority), ("capacity", capacity)):
        for key in _LIMITS.intersection(bounds):
            limit = bounds[key]
            current = effective[key]
            if limit is None:
                raise ValueError(f"{source}.{key} cannot be null")
            _validate(key, limit)
            if current is None or (_deadline(limit) < _deadline(current) if key == "deadline_utc" else limit < current):
                effective[key] = limit
                owners[key] = f"{source}.{key}"
    if effective["initial_authors"] > effective["author_cap"]:
        effective["initial_authors"] = effective["author_cap"]
        owners["initial_authors"] = "effective.author_cap"
    effective["available_authors"] = max(0, effective["author_cap"] - capacity["active_authors"])
    owners["available_authors"] = "effective.author_cap minus capacity.active_authors"


def _digest(value):
    payload = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def resolve_config(request, *, authority, capacity, sealed=None, observed=None, capabilities=None):
    """Resolve defaults < selected host < campaign < run < role < assignment.

    Caps count total author slots after support and independent review reservations.
    Actual active work consumes capacity even after a reduction. A sealed subset
    takes precedence over defaults. Conflicting overrides require a fresh seal.
    """
    _fields(request, "request", ("identity",), (*_LAYERS, "schema_version"))
    version = request.get("schema_version", 1)
    if type(version) is not int or version != 1:
        raise ValueError("unsupported configuration schema")
    identity = request["identity"]
    _fields(identity, "identity", ("campaign_id", "run_id", "role"), ("assignment_id",))
    for key, value in identity.items():
        _text(value, key)
    if "assignment" in request and "assignment_id" not in identity:
        raise ValueError("assignment overrides require assignment_id")
    role = identity["role"]
    _fields(authority, "authority", ("author_cap",), (*_LIMITS, "allow_reviewer_override"))
    _fields(capacity, "capacity", ("author_cap",), ("active_authors", "max_heavy_producers"))
    authority = {"allow_reviewer_override": False, **authority}
    capacity = {"active_authors": 0, **capacity}
    if type(authority["allow_reviewer_override"]) is not bool:
        raise ValueError("allow_reviewer_override must be boolean")
    _count(capacity["active_authors"], "active_authors")

    requested, sources = _preferences(request, role)
    effective, owners = deepcopy(requested), deepcopy(sources)
    locked = {} if sealed is None else sealed
    _fields(locked, "sealed", optional=(*_POLICY, "runtime"))
    if sealed is not None and not locked:
        raise ValueError("sealed settings cannot be empty")
    for key, value in locked.items():
        if key == "runtime":
            _runtime_fields(value, role, locked.get("profile_id", effective["profile_id"]))
            for field, setting in value.items():
                if field in requested[key] and requested[key][field] != setting:
                    raise ValueError(f"override conflicts with sealed runtime.{field}")
                effective[key][field], owners[key][field] = setting, "sealed"
        else:
            _validate(key, value)
            if sources[key] != "defaults" and requested[key] != value:
                raise ValueError(f"override conflicts with sealed {key}")
            effective[key], owners[key] = deepcopy(value), "sealed"

    _limit(effective, owners, authority, capacity)
    if max(effective["proven_batch_target"], effective["canary_size"]) > effective["proven_batch_max"]:
        raise ValueError("handoff or canary exceeds proven_batch_max")
    if effective["ready_service_low_cycles"] >= effective["ready_service_high_cycles"]:
        raise ValueError("low watermark must be below high watermark")
    route = resolve_reviewer_route(
        effective["reviewer_route"], sealed_route=locked.get("reviewer_route"),
        allow_override=authority["allow_reviewer_override"], capabilities=capabilities,
    )
    effective["reviewer_route"] = route
    runtime = resolve_role(role, {"profile": effective["profile_id"], **effective["runtime"]},
                           capabilities=capabilities, reviewer_route=route)
    effective["runtime"] = runtime
    if runtime["profile"] != effective["profile_id"]:
        effective["profile_id"], owners["profile_id"] = runtime["profile"], "reviewer_route"
    for field, value in runtime.items():
        if field not in owners["runtime"] or value != requested["runtime"].get(field):
            if owners["runtime"].get(field) != "sealed":
                owners["runtime"][field] = "identity" if field == "role" else "provider_adapter"
    for key, value in locked.items():
        if key == "runtime":
            if any(runtime.get(k) != v for k, v in value.items()):
                raise ValueError("cannot honor sealed runtime")
        elif effective[key] != value:
            raise ValueError(f"cannot honor sealed {key} within current constraints")

    actual, matches = None, None
    if observed is not None:
        _fields(observed, "observed", ("provider", "model_id", "effort"), ("family", "tier"))
        validate_route_shape({k: v for k, v in observed.items() if k != "tier"})
        if observed.get("tier") is not None:
            _text(observed["tier"], "observed.tier")
        actual = observed.copy()
        expected = route if role == "certifier" else runtime
        checks = [expected.get(k) == v for k, v in actual.items() if expected.get(k) is not None and v is not None]
        matches = False if False in checks else (
            True if all(expected.get(k) is not None for k in ("provider", "model_id", "effort"))
            and (expected.get("tier") is None or actual.get("tier") is not None) else None
        )

    snapshot = {
        "schema_version": version, "identity": identity.copy(), "requested": requested,
        "effective": effective, "evidence_policy": {"reviewer_route": route.copy()},
        "provenance": {"requested": sources, "effective": owners, "authority": authority,
                       "capacity": capacity, "capabilities_sha256": _digest(capabilities)},
    }
    return {**snapshot, "snapshot_id": _digest(snapshot), "observed": actual,
            "observed_matches_route": matches}


def decode_config(text):
    """Reject duplicate fields, including nested overrides, before precedence is applied."""
    def finite(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("configuration must contain finite numbers")
        return value

    return json.loads(text, object_pairs_hook=unique_object, parse_constant=finite, parse_float=finite)


def explain_config(result):
    """Compact JSON for operators. The full snapshot remains the evidence input."""
    return {key: result[key] for key in (
        "snapshot_id", "identity", "requested", "effective", "observed", "observed_matches_route",
    )} | {"sources": result["provenance"]["effective"]}


def main():
    parser = argparse.ArgumentParser(description="Resolve or explain one role without dispatching work.")
    parser.add_argument("action", choices=("resolve", "explain"))
    parser.add_argument("request", type=Path)
    parser.add_argument("--context", required=True, type=Path, help="separate controller limits and observations")
    args = parser.parse_args()
    try:
        request = decode_config(args.request.read_bytes())
        context = decode_config(args.context.read_bytes())
        _fields(context, "context", ("authority", "capacity"), ("sealed", "observed", "capabilities"))
        result = resolve_config(request, **context)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(explain_config(result) if args.action == "explain" else result,
                     allow_nan=False, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
