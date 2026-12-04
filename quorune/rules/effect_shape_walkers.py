from __future__ import annotations

"""Read-only traversal shared by nested capability-shaped effect programs."""

from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class _EffectShape:
    source: object
    effects: tuple[Mapping[str, Any], ...]
    keys: frozenset[object]


_EMPTY_SHAPE = _EffectShape(None, (), frozenset())
_SCALAR_TYPES = (str, bool, int, float)
_ShapeKey = int | tuple[int, ...]
_DECODED_SHAPES: ContextVar[dict[_ShapeKey, _EffectShape] | None] = ContextVar(
    "decoded_effect_shapes", default=None,
)


@contextmanager
def decoded_effect_shapes():
    """Share shape reads during one immutable-in-analysis CardProgram decode."""
    token = _DECODED_SHAPES.set({})
    try:
        yield
    finally:
        _DECODED_SHAPES.reset(token)


def _read_shape(value: Any, shapes: dict[_ShapeKey, _EffectShape]) -> _EffectShape:
    # Validators build fresh tuples around the same decoded containers.
    # Their ordered child identities retain both order and multiplicity.
    key = tuple(map(id, value)) if type(value) is tuple else id(value)
    existing = shapes.get(key)
    if existing is not None:
        return existing
    mapping = isinstance(value, (dict, Mapping))
    if not mapping and not isinstance(value, (list, tuple)):
        return _EMPTY_SHAPE
    effects = []
    keys = set()
    if mapping:
        keys.update(value)
        operation = value.get("op")
        if isinstance(operation, str) and operation:
            effects.append(value)
        children = value.values()
    else:
        children = value
    for child in children:
        if child is None or type(child) in _SCALAR_TYPES:
            continue
        shape = _read_shape(child, shapes)
        effects.extend(shape.effects)
        keys.update(shape.keys)
    # Retain the source and its children so their IDs stay valid in this scope.
    result = _EffectShape(value, tuple(effects), frozenset(keys))
    shapes[key] = result
    return result


def nested_effects(value: Any):
    shapes = _DECODED_SHAPES.get()
    if shapes is not None:
        yield from _read_shape(value, shapes).effects
        return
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
    shapes = _DECODED_SHAPES.get()
    if shapes is not None:
        return key in _read_shape(value, shapes).keys
    if isinstance(value, Mapping):
        return key in value or any(contains_nested_key(child, key) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_nested_key(child, key) for child in value)
    return False
