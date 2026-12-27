"""Resolve a plan, independently of native admission or acceptance evidence.

Only the coordinator supplies controls. Omit absent managed limits. Native limits
and context observations may be unknown (null). Older saved author preferences
are diagnostic only under the current factory mandate.
"""

from dataclasses import asdict, dataclass, field
from fractions import Fraction


@dataclass(frozen=True)
class Request:
    target_children: int = 16
    max_children: int = 20
    portfolio_size: int = 30
    checkpoint_size: int = 10
    refill_seconds: int = 60
    session_minutes: list[int] = field(default_factory=lambda: [20, 45])
    context_limit: int = 500_000
    context_fraction: float = 0.70
    headroom: int = 16_000
    watermarks: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class Controls:
    native_limit: int | None = None
    managed_limit: int | None = None
    managed_authors: int | None = None
    saved_authors: int | None = None
    effective_window: int | None = None
    auto_compaction_limit: int | None = None


_WATERMARKS = {"ready": (30, 60), "integration": (60, 120), "successor": (120, 240)}


def _integer(name, value, minimum=0, maximum=None):
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"invalid {name}")
    return value


def _watermarks(overrides):
    if not isinstance(overrides, dict) or overrides.keys() - _WATERMARKS.keys():
        raise ValueError("invalid watermarks")
    result = {}
    for name, (low, high) in _WATERMARKS.items():
        pair = overrides.get(name, {"low": low, "high": high})
        if not isinstance(pair, dict) or pair.keys() != {"low", "high"}:
            raise ValueError(f"invalid {name} watermarks")
        low = _integer(name, pair["low"])
        result[name] = {"low": low, "high": _integer(name, pair["high"], low + 1)}
    return result


def _allocation(children: int, author_cap: int) -> dict[str, int]:
    # Reserve independent authority first. Add support at profile boundaries.
    roles = {
        "consolidators": int(children >= 1),
        "certifiers": int(children >= 2),
        "testers": int(children >= 4) + int(children >= 15) + int(children >= 20),
        "scouts": int(children >= 5) + int(children >= 13),
    }
    roles["authors"] = min(children - sum(roles.values()), author_cap)
    return roles


def _context_terms(plan: Request, limits: Controls) -> dict[str, int]:
    fraction = plan.context_fraction
    if type(fraction) not in (int, float) or not 0 < fraction < 1:
        raise ValueError("invalid context_fraction")
    _integer("headroom", plan.headroom, 1)
    terms = {"absolute": _integer("context_limit", plan.context_limit, 1, 500_000)}
    if limits.effective_window is not None:
        window = _integer("effective_window", limits.effective_window, 1)
        terms["window_fraction"] = int(window * Fraction(str(fraction)))
    if limits.auto_compaction_limit is not None:
        limit = _integer("auto_compaction_limit", limits.auto_compaction_limit, 1)
        terms["compaction_less_headroom"] = limit - plan.headroom
    if min(terms.values()) < 1:
        raise ValueError("no usable context after headroom")
    return terms


def resolve(request: dict, controls: dict) -> dict:
    """Validate JSON inputs and emit effective settings with their binding terms."""
    if not isinstance(request, dict) or not isinstance(controls, dict):
        raise ValueError("request and controls must be objects")
    try:
        plan, limits = Request(**request), Controls(**controls)
    except TypeError as error:
        raise ValueError("unknown factory setting") from error
    _integer("target_children", plan.target_children, 12, 20)
    _integer("max_children", plan.max_children, 0, 20)
    _integer("portfolio_size", plan.portfolio_size, 1)
    _integer("checkpoint_size", plan.checkpoint_size, 5, 10)
    _integer("refill_seconds", plan.refill_seconds, 1)
    minutes = plan.session_minutes
    if not isinstance(minutes, list) or len(minutes) != 2:
        raise ValueError("invalid session_minutes")
    first = _integer("session_minutes", minutes[0], 1)
    _integer("session_minutes", minutes[1], first)
    if limits.saved_authors is not None:
        _integer("saved_authors", limits.saved_authors)
    caps = {"max_children": plan.max_children}
    if limits.native_limit is not None:
        caps["native_limit"] = _integer("native_limit", limits.native_limit)
    if "managed_limit" in controls:
        caps["managed_limit"] = _integer("managed_limit", limits.managed_limit)
    maximum = min(caps.values())
    target = min(plan.target_children, maximum)
    author_cap = max(0, maximum - 2)
    if "managed_authors" in controls:
        author_cap = min(author_cap, _integer("managed_authors", limits.managed_authors))
    expanded = _allocation(maximum, author_cap)
    terms = _context_terms(plan, limits)
    return {
        **asdict(plan),
        **_allocation(target, author_cap),
        "target_children": target,
        "max_children": maximum,
        "max_authors": author_cap,
        "native_limit": limits.native_limit,
        "expanded_authors": expanded["authors"],
        "expanded_scouts": expanded["scouts"],
        "expanded_testers": expanded["testers"],
        "context_limit": min(terms.values()),
        "watermarks": _watermarks(plan.watermarks),
        "provenance": {
            "requested": asdict(plan),
            "explicit": sorted(request),
            "controls": dict(controls),
            "child_limits": caps,
            "context_terms": terms,
            "staffing": "authorized factory profile supersedes saved author preferences",
        },
    }
