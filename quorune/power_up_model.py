from __future__ import annotations

"""Typed CR702.193 pricing and usage marker with ordinary mana reductions."""

from dataclasses import dataclass
from typing import Any, Mapping
from .printed_mana_cost_model import phyrexian_mana_choices
from .replacement.immutable import FrozenMap
from .util import parse_mana_symbols
from quorune.native_rules import native as _native, translated_wire as _generated_decode


POWER_UP_CAPABILITY = 'activation.power_up.entered_turn_cost'
POWER_UP_UNCOMPILED = 'power-up activation price and usage are unrepresented'
MANA_KEYS = ('GENERIC', 'W', 'U', 'B', 'R', 'G', 'C')
_NATIVE_REDUCTION = getattr(_native, 'reduce_ordinary_mana_dict', None)


def _frozen_mana_member(name: str):
    for owner in FrozenMap.__mro__:
        namespace = vars(owner)
        if name in namespace:
            return namespace[name]
    return None


_FROZEN_MANA_READS = tuple(
    (name, member, getattr(member, '__code__', None))
    for name in ('_lookup', '__getattribute__', '__getattr__', '__getitem__', '__iter__', '__len__', 'get', 'values')
    for member in (_frozen_mana_member(name),)
)


def stock_frozen_mana_reads() -> bool:
    return all((member := _frozen_mana_member(name)) is original
        and getattr(member, '__code__', None) is code for name, original, code in _FROZEN_MANA_READS)


def stock_mana_fields(value):
    if type(value) is dict:
        return value
    if type(value) is FrozenMap and stock_frozen_mana_reads():
        return getattr(value, '_lookup', None)
    return None


@dataclass(frozen=True, slots=True)
class PowerUpSpec:
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('Unsupported Power-up descriptor version')

    def to_dict(self):
        return {'schema_version': self.schema_version}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        if cls is PowerUpSpec:
            native = _generated_decode("decode_power_up_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {'schema_version'}:
            raise ValueError('Power-up descriptors have a closed schema')
        return cls(**dict(value))


_COLORED = frozenset("WUBRG")
_MANA_TYPES = _COLORED | {"C"}


def _symbol_reductions(symbol: str) -> tuple[tuple[str, int], ...]:
    if symbol in _MANA_TYPES:
        return ((symbol, 1),)
    if symbol in {"X", "Y", "Z"}:
        return (("GENERIC", 0),)
    if symbol == "S":
        return (("GENERIC", 1),)
    if symbol.isascii() and symbol.isdecimal():
        return (("GENERIC", int(symbol)),)

    parts = symbol.split("/")
    if parts[-1] == "P" and symbol == symbol.upper():
        # CR 118.7f grants only mana credit, never a payment in life.
        normalized = (
            f"{parts[1]}/{parts[0]}/P"
            if len(parts) == 3 and not phyrexian_mana_choices(symbol)
            else symbol
        )
        colors = tuple((value, 1) for kind, value in phyrexian_mana_choices(normalized)
                       if kind == "mana" and isinstance(value, str))
        if colors:
            return colors
    if len(parts) == len(set(parts)) == 2:
        if set(parts) <= _MANA_TYPES:
            return tuple((part, 1) for part in parts)
        if "2" in parts:
            color = next(part for part in parts if part != "2")
            if color in _COLORED:
                return ((color, 1), ("GENERIC", 2))
    raise ValueError("Unsupported mana reduction symbol")


def reduction_vectors(
    mana_cost: str, *, limit: int | None = None, allow_yz: bool = False,
) -> tuple[FrozenMap, ...]:
    """Expand one choice per symbol and collapse equivalent credits in replay order."""
    symbols = parse_mana_symbols(mana_cost)
    if "".join("{" + symbol + "}" for symbol in symbols) != mana_cost:
        raise ValueError("Malformed mana reduction cost")
    if not allow_yz and any(symbol in {"Y", "Z"} for symbol in symbols):
        raise ValueError("Unsupported variable in mana reduction")
    vectors = {FrozenMap(dict.fromkeys(MANA_KEYS, 0))}
    for symbol in symbols:
        alternatives = _symbol_reductions(symbol)
        vectors = {
            FrozenMap({**dict(vector), key: vector[key] + amount})
            for vector in vectors for key, amount in alternatives
        }
        if limit is not None and len(vectors) > limit:
            raise ValueError('Power-up reduction alternatives exceed the closed bound')
    return tuple(sorted(vectors, key=lambda vector: tuple(vector[key] for key in MANA_KEYS)))


def power_up_reduction_options(mana_cost: str) -> tuple[FrozenMap, ...]:
    if not isinstance(mana_cost, str):
        raise ValueError('Power-up requires a mana cost')
    return reduction_vectors(mana_cost, limit=128, allow_yz=True)


def reduce_ordinary_requirements(
    requirements: Mapping[str, int], reduction: Mapping[str, int],
) -> FrozenMap:
    if _NATIVE_REDUCTION is not None:
        base_fields = stock_mana_fields(requirements)
        discount_fields = stock_mana_fields(reduction)
        if base_fields is not None and discount_fields is not None:
            native = _NATIVE_REDUCTION(base_fields, discount_fields)
            if native is not None:
                return FrozenMap(native)
    if not isinstance(requirements,Mapping) or not isinstance(reduction,Mapping) or (set(requirements)|set(reduction))-set(MANA_KEYS):
        raise ValueError('Power-up reductions require ordinary mana components')
    if any(type(value) is not int or value<0 for value in (*requirements.values(),*reduction.values())):
        raise ValueError('Power-up mana amounts must be nonnegative integers')
    result = {key: requirements.get(key, 0) for key in MANA_KEYS}
    apply_ordinary_mana_reduction(result, reduction)
    return FrozenMap(result)


# Keep the existing import surface for Power-up callers.
reduce_power_up_requirements = reduce_ordinary_requirements


def apply_ordinary_mana_reduction(
    requirements: dict[str, int], reduction: Mapping[str, int],
) -> None:
    """Apply admitted mana components to an owned, complete price."""
    generic = reduction.get('GENERIC', 0)
    for key in MANA_KEYS[1:]:
        amount = reduction.get(key, 0)
        matched = min(requirements[key], amount)
        requirements[key] -= matched
        generic += amount - matched
    requirements['GENERIC'] = max(0, requirements['GENERIC'] - generic)
