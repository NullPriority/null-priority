"""Root state, database, player, turn-sequence, zone, and identity readers for semantic_runtime.

True leaf module: imports no other ``quorune.semantic_runtime`` modules.
"""
from __future__ import annotations

from typing import Any, Mapping as TypingMapping


def resolve_card_db(host_or_query: Any) -> Any | None:
    """Return ``card_db`` or ``db`` from ``host_or_query`` or its ``.host``."""
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def resolve_state(host_or_query: Any) -> Any:
    """Return ``host_or_query.state`` if present, otherwise ``host_or_query``."""
    return getattr(host_or_query, "state", host_or_query)


def on_battlefield(card: Any) -> bool:
    """Return True when ``card.zone`` equals ``'battlefield'`` case-insensitively."""
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def is_battlefield_permanent(card: Any) -> bool:
    """Return True when ``card`` is not None and ``card.zone == 'battlefield'``."""
    return card is not None and getattr(card, "zone", None) == "battlefield"


def in_graveyard(card: Any) -> bool:
    """Return True when ``card.zone`` equals ``'graveyard'`` case-insensitively."""
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


def in_exile(card: Any) -> bool:
    """Return True when ``card.zone`` equals ``'exile'`` case-insensitively."""
    return str(getattr(card, "zone", "") or "").lower() == "exile"


def in_library(card: Any) -> bool:
    """Return True when ``card.zone`` equals ``'library'`` case-insensitively."""
    return str(getattr(card, "zone", "") or "").lower() == "library"


def card_controller(card: Any) -> str:
    """Return ``card.controller`` falling back to ``card.owner``, or ``''``."""
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def card_owner(card: Any) -> str:
    """Return ``card.owner`` falling back to ``card.controller``, or ``''``."""
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def logical_incarnation(card: Any) -> str:
    """Return non-empty string ``logical_object_id`` or stringified ``object_id``."""
    lid = getattr(card, "logical_object_id", None)
    if isinstance(lid, str) and lid:
        return lid
    oid = getattr(card, "object_id", None)
    return str(oid) if oid is not None else ""


def is_in_game_player(state: Any, seat: str) -> bool:
    """Return True when ``seat`` exists in ``state.players`` and is ``in_game``."""
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def state_cards_list(host_or_query: Any) -> list[Any]:
    """Return ``state.cards`` materialized as a list (mapping values or list/tuple)."""
    state = resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, TypingMapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def player_state(host_or_query: Any, seat: str) -> Any | None:
    """Return ``state.players.get(seat)`` when ``state`` is a mapping host and ``seat`` is truthy."""
    state = resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, TypingMapping):
        return players.get(seat)
    return None


def state_turn_sequence(state: Any) -> int:
    """Return ``int(getattr(state, 'turn_sequence', 0))`` directly without state unwrapping."""
    return int(getattr(state, "turn_sequence", 0))


def current_turn_sequence(host_or_query: Any) -> int:
    """Return first non-bool int from ``turn_sequence``, ``turn_number``, or ``turn_history.turn_sequence``, else ``0``."""
    state = resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def current_turn_sequence_strict(host_or_query: Any) -> int:
    """Return non-bool int from ``turn_sequence`` or ``turn_history.turn_sequence``, else ``0``."""
    state = resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def current_turn_sequence_direct(host_or_query: Any) -> int:
    """Return non-bool int from ``state.turn_sequence`` only, else ``0``."""
    state = resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return 0


def current_turn_sequence_with_default(host_or_query: Any, explicit: int | None = None) -> int:
    """Return ``int(explicit)`` or first positive non-bool int turn counter, defaulting to ``1``."""
    if explicit is not None:
        return int(explicit)
    state = resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


__all__ = [
    "card_controller",
    "card_owner",
    "current_turn_sequence",
    "current_turn_sequence_direct",
    "current_turn_sequence_strict",
    "current_turn_sequence_with_default",
    "in_exile",
    "in_graveyard",
    "in_library",
    "is_battlefield_permanent",
    "is_in_game_player",
    "logical_incarnation",
    "on_battlefield",
    "player_state",
    "resolve_card_db",
    "resolve_state",
    "state_cards_list",
    "state_turn_sequence",
]
