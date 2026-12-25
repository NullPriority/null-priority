"""Shared parameterized card-reader and battlefield-enumeration helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..characteristic_evaluation import type_parts
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090


def shared_card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def shared_is_creature_via_type_line(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> bool:
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def shared_card_types_via_type_line(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> frozenset[str]:
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_battlefield_creature_refs_from_zone(
    host_or_query: Any,
    *,
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across all players' battlefield zones."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and is_creature_fn(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def shared_battlefield_creature_refs_from_cards(
    host_or_query: Any,
    *,
    is_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across state.cards.values()."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and is_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def shared_controlled_creature_refs_unsorted(
    host_or_query: Any,
    controller: str,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    controller_fn: Callable[[Any], str],
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return battlefield creature refs controlled by ``controller`` in card-map order."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not on_battlefield_fn(card):
            continue
        if controller_fn(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)
