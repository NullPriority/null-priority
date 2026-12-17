"""Inspect nested trigger condition trees."""

from collections.abc import Mapping, Sequence
from typing import Any


def condition_mentions_field(
    condition: Mapping[str, Any] | None,
    field: str,
) -> bool:
    if not isinstance(condition, Mapping):
        return False
    if condition.get("field") == field:
        return True
    for key in ("all", "any"):
        values = condition.get(key)
        if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
            if any(
                condition_mentions_field(value, field)
                for value in values
                if isinstance(value, Mapping)
            ):
                return True
    nested = condition.get("not")
    return isinstance(nested, Mapping) and condition_mentions_field(
        nested, field
    )
