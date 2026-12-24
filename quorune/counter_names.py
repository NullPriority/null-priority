from __future__ import annotations

"""Low-level canonical counter-name values without state-model dependencies."""

from typing import Any, Mapping
import re

EXISTING_COUNTER_AMOUNT = "existing_named_counter_count"
ALL_COUNTER_AMOUNTS = "existing_all_counter_counts"


def existing_counter_amount_descriptor() -> dict[str, Any]:
    return {"kind": EXISTING_COUNTER_AMOUNT, "schema_version": 1}


def is_existing_counter_amount(value: Any) -> bool:
    return (isinstance(value, Mapping) and set(value) == {"kind", "schema_version"}
            and value["kind"] == EXISTING_COUNTER_AMOUNT
            and type(value["schema_version"]) is int and value["schema_version"] == 1)


class CounterStateError(ValueError):
    """A typed counter change cannot be planned or committed exactly."""


def normalized_counter_name(value: str) -> str:
    result = " ".join(str(value).casefold().split())
    if not result:
        raise CounterStateError("Counter changes require a counter name")
    return result


_SIGNED_COUNTER = re.compile(r"(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)")


def power_toughness_counter_modifier(
    counters: Mapping[str, int], stat: str
) -> int | None:
    """CR 122.1a. Fold one axis without assuming equal or nonzero magnitudes."""
    if stat not in {"power", "toughness"}:
        raise ValueError("Counter characteristic must be power or toughness")
    if not isinstance(counters, Mapping):
        return None
    total = 0
    for name, count in counters.items():
        if not isinstance(name, str):
            return None
        match = _SIGNED_COUNTER.fullmatch(name)
        if match is None:
            continue
        if type(count) is not int or count < 0:
            return None
        try:
            delta = int(match[stat])
        except ValueError:
            # Python can reject excessively long integer strings. Do not
            # return an incomplete modifier or break the enclosing query.
            return None
        total += delta * count
    return total


__all__ = ["CounterStateError", "normalized_counter_name", "EXISTING_COUNTER_AMOUNT", "existing_counter_amount_descriptor", "is_existing_counter_amount"]
