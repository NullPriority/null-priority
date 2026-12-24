"""CR 120.1a permanent recipient types. Players are handled separately."""

from collections.abc import Iterable

_DAMAGEABLE_TYPES = frozenset({"battle", "creature", "planeswalker"})


def damageable_types(types: Iterable[str]) -> frozenset[str]:
    """Keep every applicable result for a multitype permanent."""
    return _DAMAGEABLE_TYPES.intersection(types)


def guarantees_damageable(*, types_all: Iterable[str], types_any: Iterable[str]) -> bool:
    """One required damageable type suffices, or every alternative must qualify."""
    alternatives = frozenset(types_any)
    return bool(damageable_types(types_all)) or (
        bool(alternatives) and alternatives <= _DAMAGEABLE_TYPES
    )
