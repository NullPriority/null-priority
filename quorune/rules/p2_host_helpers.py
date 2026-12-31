"""Shared host-coupled seat and card-reference helpers for ``quorune.rules.p2_*`` modules."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..errors import GameRuleError

__all__ = [
    "active_seat",
    "active_seats",
    "filtered_active_seats",
    "find_card_by_ref",
    "host_card_record",
    "lookup_card_by_ref",
    "require_active_seat",
    "require_seat",
]


def active_seats(host: Any) -> tuple[str, ...]:
    """Return active player seats in host/state order, filtering out lost/eliminated players."""
    host_active = getattr(host, "active_seats", None)
    if host_active is not None:
        return tuple(host_active() if callable(host_active) else host_active)
    state_active = getattr(host.state, "active_seats", None)
    if callable(state_active):
        return tuple(state_active())
    return tuple(
        seat
        for seat, player in host.state.players.items()
        if not getattr(player, "lost", False) and not getattr(player, "eliminated", False)
    )


def require_seat(
    host: Any,
    seat: str,
    *,
    label: str | None = None,
    active: bool = False,
) -> str:
    """Validate that ``seat`` is a known player seat (and optionally still active via APNAP order)."""
    if type(seat) is not str or not seat or seat not in host.state.players:
        if label is not None:
            raise GameRuleError(f"Unknown {label} seat: {seat!r}")
        raise GameRuleError(f"Unknown seat: {seat!r}")
    if active and seat not in host.apnap_order():
        raise GameRuleError(f"Seat {seat!r} is no longer active in the game")
    return seat


def require_active_seat(host: Any, seat: str, *, label: str = "actor") -> str:
    """Validate that ``seat`` is known and still active per :func:`active_seats`."""
    require_seat(host, seat, label=label)
    if seat not in active_seats(host):
        raise GameRuleError(f"{label.capitalize()} seat {seat!r} is no longer active")
    return seat


def find_card_by_ref(host: Any, ref: str, *, strict: bool = False) -> Any | None:
    """Look up a card object in ``host.state.cards`` by its exact ``ref``.

    When ``strict=True``, non-string or empty ``ref`` values raise ``GameRuleError``;
    otherwise they return ``None``.
    """
    if type(ref) is not str or not ref:
        if strict:
            raise GameRuleError("Object reference must be a non-empty string")
        return None
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None


def active_seat(
    host_or_state: Any,
    *,
    resolve_state_fn: Callable[[Any], Any] | None = None,
    attrs: tuple[str, ...] = ("active_player", "active_seat"),
    check_current_turn: bool = False,
    require_str: bool = False,
    use_turn_order: bool = True,
    use_players_fallback: bool = False,
    fallback: str = "",
) -> str:
    """Resolve the active seat identifier from a host, query, or state object."""
    state = resolve_state_fn(host_or_state) if resolve_state_fn is not None else host_or_state
    if check_current_turn:
        current_turn = getattr(state, "current_turn", None)
        active = getattr(current_turn, "active_player", None)
        if isinstance(active, str) and active:
            return active
    else:
        for attr in attrs:
            val = getattr(state, attr, None)
            if require_str:
                if isinstance(val, str) and val:
                    return val
            elif val:
                return str(val)
    if use_turn_order:
        turn_order = getattr(state, "turn_order", None) or ()
        if turn_order:
            return str(turn_order[0])
    if use_players_fallback:
        players = getattr(state, "players", None) or {}
        if players:
            return str(next(iter(players.keys())))
    return fallback


def filtered_active_seats(
    host_or_state: Any,
    state: Any | None = None,
    *,
    resolve_state_fn: Callable[[Any], Any] | None = None,
    direct_if_not_none: bool = True,
    source: str = "players",
    filter_in_game: bool = False,
    filter_eliminated: bool = False,
    filter_not_lost: bool = False,
    require_in_players: bool = False,
    stringify: bool = True,
    skip_empty: bool = False,
    return_type: type[Any] = tuple,
    allow_non_mapping_players: bool = False,
    check_direct: bool = True,
) -> Any:
    """Return active seats from ``host_or_state`` or ``state`` with exact filtering."""
    if check_direct:
        direct = getattr(host_or_state, "active_seats", None)
        if (direct is not None) if direct_if_not_none else bool(direct):
            items = (str(s) for s in direct) if stringify else iter(direct)
            if skip_empty:
                items = (s for s in items if s)
            return return_type(items)
    target_state = (
        state
        if state is not None
        else (
            resolve_state_fn(host_or_state)
            if resolve_state_fn is not None
            else host_or_state
        )
    )
    if target_state is None:
        return return_type()
    eliminated = (
        set(getattr(target_state, "eliminated_players", ()) or ())
        if filter_eliminated
        else set()
    )
    players = getattr(target_state, "players", None)
    if source == "turn_order":
        raw_seats: Any = getattr(target_state, "turn_order", ())
    elif source == "turn_order_or_players":
        raw_seats = tuple(getattr(target_state, "turn_order", ())) or tuple(
            players.keys() if isinstance(players, Mapping) else ()
        )
    else:
        if isinstance(players, Mapping):
            raw_seats = players.keys()
        elif allow_non_mapping_players and players is not None:
            raw_seats = players
        else:
            return return_type()
    result: list[Any] = []
    for seat in raw_seats:
        if filter_eliminated and seat in eliminated:
            continue
        if require_in_players and (not isinstance(players, Mapping) or seat not in players):
            continue
        if (filter_in_game or filter_not_lost) and isinstance(players, Mapping):
            pstate = players.get(seat)
            if filter_in_game and not bool(getattr(pstate, "in_game", True)):
                continue
            if filter_not_lost and getattr(pstate, "lost", False):
                continue
        val = str(seat) if stringify else seat
        if skip_empty and not val:
            continue
        result.append(val)
    return return_type(result)


def lookup_card_by_ref(
    host_or_state: Any,
    ref: str | None,
    *,
    unwrap_state: bool = False,
    guard_empty_ref: bool = True,
    require_mapping: bool = False,
    direct_lookup: bool = False,
    verify_direct_ref: bool = False,
    match_object_id: bool = False,
    stringify_ref: bool = False,
) -> Any | None:
    """Find a card in ``state.cards`` matching ``ref`` with configurable fallback rules."""
    if guard_empty_ref and not ref:
        return None
    state = getattr(host_or_state, "state", host_or_state) if unwrap_state else host_or_state
    cards = getattr(state, "cards", None) if require_mapping else state.cards
    if require_mapping and not isinstance(cards, Mapping):
        return None
    if direct_lookup:
        if verify_direct_ref:
            card = cards.get(ref)
            if card is not None and getattr(card, "ref", None) == ref:
                return card
        elif ref in cards:
            return cards[ref]
    target = str(ref) if stringify_ref else ref
    for card in cards.values():
        c_ref = getattr(card, "ref", None)
        if c_ref == target:
            return card
        if match_object_id and getattr(card, "object_id", None) == target:
            return card
    return None


def host_card_record(
    host_or_query: Any,
    card: Any,
    *,
    db_attrs: tuple[str, ...] = ("card_db", "db"),
    lookup_order: tuple[tuple[str, str], ...] = (("lookup", "printed_name"),),
    catch_all: bool = True,
    return_none_on_host_error: bool = False,
) -> Any | None:
    """Resolve a card record via ``host_or_query.card_record`` or DB attribute fallback."""
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        try:
            rec = getter(card)
            if rec is not None or return_none_on_host_error:
                return rec
        except Exception:
            if return_none_on_host_error:
                return None
    if card is None:
        return None
    db = None
    for attr in db_attrs:
        db = getattr(host_or_query, attr, None)
        if db is not None:
            break
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    args = {
        "oracle_id": str(oracle_id) if oracle_id else "",
        "oracle_id_raw": oracle_id,
        "name": str(name) if name else "",
        "printed_name": getattr(card, "printed_name", None) or "",
    }
    for method_name, key_name in lookup_order:
        arg = args.get(key_name)
        if not arg:
            continue
        fn = getattr(db, method_name, None)
        if not callable(fn):
            continue
        if catch_all:
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
        else:
            rec = fn(arg)
            if rec is not None:
                return rec
    return None
