from __future__ import annotations

from collections.abc import Iterator, Mapping
from copy import deepcopy
import hashlib
from typing import Any

from ..native_rules import native as _native


class ImmutableValueError(ValueError):
    pass


class FrozenMap(Mapping[str, Any]):
    """Small hashable mapping whose complete value tree is immutable."""

    __slots__ = ("_lookup", "_hash")

    def __init__(self, values: Mapping[str, Any] | None = None):
        _native.initialize_frozen_map(self, values, _FREEZE_TYPES)

    def __getitem__(self, key: str) -> Any:
        return self._lookup[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._lookup)

    def __len__(self) -> int:
        return len(self._lookup)

    def __hash__(self) -> int:
        return self._hash

    def __repr__(self) -> str:
        return f"FrozenMap({self._lookup!r})"

    def __eq__(self, other: object) -> bool:
        if type(self) is FrozenMap and type(other) is FrozenMap:
            return self._lookup == other._lookup
        if isinstance(other, Mapping):
            return dict(self.items()) == dict(other.items())
        return False

    def __deepcopy__(self, memo: dict[int, Any]) -> FrozenMap:
        if type(self) is FrozenMap:
            return self
        return type(self)(deepcopy(dict(self._lookup), memo))


_FREEZE_TYPES = (FrozenMap, Mapping, ImmutableValueError)
_NATIVE_FROZEN_BYTES = _native.canonical_frozen_bytes


def freeze_value(value: Any, *, field: str = "value") -> Any:
    """Deep-freeze one canonical JSON-compatible value."""
    return _native.freeze_rules_value(value, field, _FREEZE_TYPES)


def thaw_value(value: Any) -> Any:
    """Return a fresh JSON-compatible representation of a frozen value."""
    if isinstance(value, (FrozenMap, tuple)):
        return _native.thaw_frozen_value(value, FrozenMap)
    return value


def immutable_fingerprint(value: Any) -> str:
    frozen = freeze_value(value)
    encoded = _NATIVE_FROZEN_BYTES(frozen, FrozenMap)
    if encoded is None:
        raise ImmutableValueError(
            f"Native canonical_frozen_bytes could not encode frozen value of type {type(frozen).__name__}"
        )
    return hashlib.sha256(encoded).hexdigest()
