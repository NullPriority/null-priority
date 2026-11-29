from __future__ import annotations

"""Read-only traversal shared by nested capability-shaped effect programs."""

from collections.abc import Iterable, Mapping
from typing import Any


def nested_effects(value: Any):
    yield from _nested_effects_in((value,))


def _nested_effects_in(values: Iterable[Any]):
    """Inspect scalar children in place and recurse into their containers."""
    for value in values:
        if isinstance(value, Mapping):
            operation = value.get("op")
            if isinstance(operation, str) and operation:
                yield value
            yield from _nested_effects_in(value.values())
        elif isinstance(value, (list, tuple)):
            yield from _nested_effects_in(value)


def nested_effect_operations(value: Any) -> set[str]:
    return {effect["op"] for effect in nested_effects(value)}


def contains_aftermath_kind(value: Any, kind: str) -> bool:
    if isinstance(value, Mapping):
        if value.get("kind") == kind:
            return True
        return any(contains_aftermath_kind(child, kind) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_aftermath_kind(child, kind) for child in value)
    return False


def contains_nested_key(value: Any, key: str) -> bool:
    if isinstance(value, Mapping):
        return key in value or any(contains_nested_key(child, key) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_nested_key(child, key) for child in value)
    return False
