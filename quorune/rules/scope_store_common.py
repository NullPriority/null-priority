"""Shared turn-bound scope-window and card/source lookup helpers for ``quorune.rules``."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Protocol, TypeVar


class _StoredScope(Protocol):
    @property
    def value(self) -> str: ...


ScopeT = TypeVar("ScopeT", bound=_StoredScope)

__all__ = [
    "card_by_id_or_ref",
    "decode_enum_scopes",
    "load_turn_scopes",
    "resolving_stack_item",
    "source_card_from_item",
    "store_turn_scopes",
]


def decode_enum_scopes(
    raw: Any,
    scope_type: Callable[[str], ScopeT],
    *,
    error_message: str,
    require_sorted: bool = False,
    require_unique: bool = False,
) -> tuple[ScopeT, ...]:
    """Validate and decode a non-empty sequence of serialized scope names."""
    if not isinstance(raw, (list, tuple)) or not raw or any(type(value) is not str for value in raw):
        raise ValueError(error_message)
    if require_sorted:
        expected = tuple(sorted(set(raw))) if require_unique else tuple(sorted(raw))
        if tuple(raw) != expected:
            raise ValueError(error_message)
    return tuple(scope_type(value) for value in raw)


def load_turn_scopes(
    stats: Mapping[str, Any],
    turn_sequence: int,
    *,
    field: str,
    window_error: str,
    decode_scopes: Callable[[Any], tuple[ScopeT, ...]],
) -> tuple[ScopeT, ...]:
    """Read and validate a turn-bound scope window stored in ``stats[field]``."""
    if field not in stats:
        return ()
    value = stats[field]
    if (
        not isinstance(value, Mapping)
        or set(value) != {"schema_version", "turn_sequence", "scopes"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or type(value["turn_sequence"]) is not int
        or not 0 <= value["turn_sequence"] <= turn_sequence
    ):
        raise ValueError(window_error)
    scopes = decode_scopes(value["scopes"])
    return scopes if value["turn_sequence"] == turn_sequence else ()


def store_turn_scopes(
    stats: dict[str, Any],
    turn_sequence: int,
    scopes: Iterable[_StoredScope],
    *,
    field: str,
    sort: bool = False,
    deduplicate: bool = False,
) -> None:
    """Persist a turn-bound scope window in ``stats[field]``, or clear it when empty."""
    values = [scope.value for scope in scopes]
    if values:
        if deduplicate:
            values = sorted(set(values))
        elif sort:
            values = sorted(values)
        stats[field] = {
            "schema_version": 1,
            "turn_sequence": turn_sequence,
            "scopes": values,
        }
    else:
        stats.pop(field, None)


def card_by_id_or_ref(host: Any, ref: str | None) -> Any | None:
    """Look up a card in ``host.state.cards`` by exact object-id key or ``card.ref``."""
    if type(ref) is not str or not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


def source_card_from_item(host: Any, item: Any) -> Any | None:
    """Resolve the source card for a stack item via context ids, ``card_object_id``, or source ref."""
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    for key in ("source_object_id", "source_id"):
        oid = ctx.get(key)
        if type(oid) is str and oid:
            card = host.state.cards.get(oid)
            if card is not None:
                return card
    item_oid = getattr(item, "card_object_id", None)
    if type(item_oid) is str and item_oid:
        card = host.state.cards.get(item_oid)
        if card is not None:
            return card
    source_ref = getattr(item, "source", None) or ctx.get("source_ref") or ctx.get("source")
    return card_by_id_or_ref(host, source_ref)


def resolving_stack_item(host: Any, effect: Mapping[str, Any]) -> tuple[Any, Any | None]:
    """Decode ``ResolutionEffectSource`` from ``effect`` and find its live stack item."""
    from ..continuous_effect_state import ResolutionEffectSource

    source = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    return source, item
