"""Card object lookup helpers by ref, object_id, or object_id-or-ref.

Leaf lookup module: depends only on ``.state_access``.
"""
from __future__ import annotations

from typing import Any

from .state_access import resolve_state


def card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    """Return the first card whose ``ref`` attribute equals ``ref`` (empty ref -> ``None``)."""
    if not ref:
        return None
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def card_by_ref_strict(sink: Any, ref: str) -> Any | None:
    """Return card matching ``card.ref == ref`` directly on ``sink.state.cards``."""
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def card_by_ref_state_strict(host_or_query: Any, ref: str) -> Any | None:
    """Unwrap state then return card matching ``card.ref == ref`` directly on ``state.cards``."""
    if not ref:
        return None
    state = resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def card_by_ref_str(host_or_query: Any, ref: str) -> Any | None:
    """Return the first card with ``str(getattr(card, 'ref', '')) == ref`` (empty ref -> ``None``)."""
    if not ref:
        return None
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def card_by_ref_str_unchecked(host_or_query: Any, ref: str) -> Any | None:
    """Return the first card with ``str(getattr(card, 'ref', '')) == ref`` without empty-ref guard."""
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def card_by_key_or_ref_str(host_or_query: Any, ref: str) -> Any | None:
    """Look up ``ref`` as key in ``cards`` first (using ``in``), then by stringified ``card.ref``."""
    if not ref:
        return None
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    """Return ``state.cards.get(oid)`` (empty oid -> ``None``)."""
    if not oid:
        return None
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    """Return card by ``cards.get(identifier)`` if non-None, else by ``getattr(card, 'ref', None)``."""
    if not identifier:
        return None
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return next(
        (c for c in cards.values() if getattr(c, "ref", None) == identifier),
        None,
    )


def card_by_key_or_ref(host_or_query: Any, ident: str) -> Any | None:
    """Return ``cards[ident]`` if ``ident in cards``, else fall back to :func:`card_by_ref`."""
    if not ident:
        return None
    state = resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return card_by_ref(host_or_query, ident)


def card_by_object_id_or_ref_strict(host_or_query: Any, identifier: str) -> Any | None:
    """Return ``state.cards.get(identifier)`` if non-None, else strict ``card.ref`` scan."""
    if not identifier:
        return None
    state = resolve_state(host_or_query)
    card = state.cards.get(identifier)
    if card is not None:
        return card
    return card_by_ref_state_strict(host_or_query, identifier)


__all__ = [
    "card_by_key_or_ref",
    "card_by_key_or_ref_str",
    "card_by_object_id_or_ref",
    "card_by_object_id_or_ref_strict",
    "card_by_oid",
    "card_by_ref",
    "card_by_ref_state_strict",
    "card_by_ref_str",
    "card_by_ref_str_unchecked",
    "card_by_ref_strict",
]
