from __future__ import annotations

"""Read-only traversal shared by nested capability-shaped effect programs."""

from abc import get_cache_token
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ..native_rules import native as _native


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
_STOCK_MAPPING = Mapping
_STOCK_SCALAR_TYPES = _SCALAR_TYPES
_NATIVE_READ_SHAPE = _native.read_decoded_effect_shape
_NATIVE_CONTAINS_SHAPE = _native.contains_effect_shape
_abc_get_cache_token = get_cache_token
_POLICY_TOKEN = -1
_POLICY_RESULT = False


@lru_cache(maxsize=1)
def _builtin_mapping_policy(_token):
    # A Mapping virtual registration can change which operation Python chooses
    # first even for a builtin list, tuple, or scalar.
    return issubclass(dict, _STOCK_MAPPING) and not any(
        issubclass(kind, _STOCK_MAPPING) for kind in (list, tuple, type(None), *_STOCK_SCALAR_TYPES)
    )


def _uses_builtin_mapping_policy():
    global _POLICY_TOKEN, _POLICY_RESULT
    if Mapping is not _STOCK_MAPPING:
        return False
    token = _abc_get_cache_token()
    if token == _POLICY_TOKEN:
        return _POLICY_RESULT
    result = _builtin_mapping_policy(token)
    _POLICY_TOKEN = token
    _POLICY_RESULT = result
    return result


@contextmanager
def decoded_effect_shapes():
    """Share shape reads during one immutable-in-analysis CardProgram decode."""
    token = _DECODED_SHAPES.set({})
    try:
        yield
    finally:
        _DECODED_SHAPES.reset(token)


def _read_shape(value: Any, shapes: dict[_ShapeKey, _EffectShape]):
    shape = _NATIVE_READ_SHAPE(value, shapes)
    if shape is not None:
        return shape
    if value is None or type(value) in _STOCK_SCALAR_TYPES:
        return _EMPTY_SHAPE
    raise TypeError(
        f"Unsupported decoded effect shape for native reader: {type(value).__name__}"
    )


def nested_effects(value: Any):
    shapes = _DECODED_SHAPES.get()
    if shapes is not None:
        shape = _NATIVE_READ_SHAPE(value, shapes)
        if shape is not None:
            yield from shape.effects
            return
        if value is None or type(value) in _STOCK_SCALAR_TYPES:
            return
    if _uses_builtin_mapping_policy():
        yield from _nested_effects_builtin(value)
    else:
        yield from _nested_effects_in((value,))


def _nested_effects_builtin(value: Any):
    """Traverse decoded containers with exact-type checks when Mapping is stock."""
    vtype = type(value)
    if vtype is dict:
        operation = value.get("op")
        if type(operation) is str:
            if operation:
                yield value
        elif isinstance(operation, str) and operation:
            yield value
        for child in value.values():
            if child is None or type(child) in _STOCK_SCALAR_TYPES:
                continue
            yield from _nested_effects_builtin(child)
    elif vtype is list or vtype is tuple:
        for child in value:
            if child is None or type(child) in _STOCK_SCALAR_TYPES:
                continue
            yield from _nested_effects_builtin(child)
    elif value is None or vtype in _STOCK_SCALAR_TYPES:
        return
    elif isinstance(value, Mapping):
        operation = value.get("op")
        if isinstance(operation, str) and operation:
            yield value
        yield from _nested_effects_in(value.values())
    elif isinstance(value, (list, tuple)):
        yield from _nested_effects_in(value)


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
    if type(kind) is str and _uses_builtin_mapping_policy():
        found = _NATIVE_CONTAINS_SHAPE(value, kind, True)
        if found is not None:
            return found
    return _contains_aftermath_kind_python(value, kind)


def _contains_aftermath_kind_python(value: Any, kind: str) -> bool:
    if _uses_builtin_mapping_policy():
        return _contains_aftermath_kind_builtin(value, kind)
    if isinstance(value, Mapping):
        if value.get("kind") == kind:
            return True
        return any(_contains_aftermath_kind_python(child, kind) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_aftermath_kind_python(child, kind) for child in value)
    return False


def _contains_aftermath_kind_builtin(value: Any, kind: str) -> bool:
    vtype = type(value)
    if vtype is dict:
        if value.get("kind") == kind:
            return True
        for child in value.values():
            if child is None or type(child) in _STOCK_SCALAR_TYPES:
                continue
            if _contains_aftermath_kind_builtin(child, kind):
                return True
        return False
    if vtype is list or vtype is tuple:
        for child in value:
            if child is None or type(child) in _STOCK_SCALAR_TYPES:
                continue
            if _contains_aftermath_kind_builtin(child, kind):
                return True
        return False
    if value is None or vtype in _STOCK_SCALAR_TYPES:
        return False
    if isinstance(value, Mapping):
        if value.get("kind") == kind:
            return True
        return any(_contains_aftermath_kind_python(child, kind) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_aftermath_kind_python(child, kind) for child in value)
    return False


def contains_nested_key(value: Any, key: str) -> bool:
    shapes = _DECODED_SHAPES.get()
    if shapes is not None:
        shape = _NATIVE_READ_SHAPE(value, shapes)
        if shape is not None:
            return key in shape.keys
    if type(key) is str and _uses_builtin_mapping_policy():
        found = _NATIVE_CONTAINS_SHAPE(value, key, False)
        if found is not None:
            return found
    return _contains_nested_key_python(value, key)


def _contains_nested_key_python(value: Any, key: str) -> bool:
    if _uses_builtin_mapping_policy():
        return _contains_nested_key_builtin(value, key)
    if isinstance(value, Mapping):
        return key in value or any(_contains_nested_key_python(child, key) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_nested_key_python(child, key) for child in value)
    return False


def _contains_nested_key_builtin(value: Any, key: str) -> bool:
    vtype = type(value)
    if vtype is dict:
        if key in value:
            return True
        for child in value.values():
            if child is None or type(child) in _STOCK_SCALAR_TYPES:
                continue
            if _contains_nested_key_builtin(child, key):
                return True
        return False
    if vtype is list or vtype is tuple:
        for child in value:
            if child is None or type(child) in _STOCK_SCALAR_TYPES:
                continue
            if _contains_nested_key_builtin(child, key):
                return True
        return False
    if value is None or vtype in _STOCK_SCALAR_TYPES:
        return False
    if isinstance(value, Mapping):
        return key in value or any(_contains_nested_key_python(child, key) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_nested_key_python(child, key) for child in value)
    return False
