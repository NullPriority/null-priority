"""Dependency-free strict JSON decoding hooks for server modules."""

from __future__ import annotations

from math import isfinite
from typing import Any, NoReturn


def unique_json_object(
    pairs: list[tuple[str, Any]],
    *,
    error: str = "duplicate JSON field",
) -> dict[str, Any]:
    """Build a dict from decoded object pairs, rejecting duplicate keys."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(error)
    return result


def reject_nonfinite_json(
    _value: str,
    *,
    error: str = "nonfinite JSON number",
) -> NoReturn:
    """Reject NaN, Infinity, and -Infinity constants during JSON decoding."""
    raise ValueError(error)


def parse_finite_float(
    value: str,
    *,
    error: str = "nonfinite JSON number",
) -> float:
    """Parse a JSON float string and reject nonfinite overflow values."""
    number = float(value)
    if not isfinite(number):
        raise ValueError(error)
    return number
