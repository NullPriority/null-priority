"""Shared state, zone, counter, and card-lookup helpers (Wave 18).

Extracted from ``quorune/semantic_runtime/`` modules to eliminate duplicate
turn-sequence, active-seat, zone-list, stats/annotations-list, counter,
permanent-type, token-id, and card-ref lookup helpers while preserving exact
fallback order, return types, and edge-case semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..characteristic_evaluation import type_parts

_PERMANENT_ANNOTATION_FLAGS: tuple[str, ...] = (
    "is_artifact",
    "is_battle",
    "is_creature",
    "is_enchantment",
    "is_land",
    "is_planeswalker",
    "is_permanent",
)


def shared_active_seat(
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


def shared_active_seats(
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


def shared_add_plus_one_counter(
    card: Any,
    amount: int = 1,
    *,
    coerce_none: bool = False,
) -> int:
    """Increment ``card.counters['+1/+1']`` by ``amount`` and return the new total."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    current = counters.get("+1/+1", 0)
    new_val = (int(current or 0) if coerce_none else int(current)) + amount
    counters["+1/+1"] = new_val
    return new_val


def shared_current_turn_sequence(
    host_or_state: Any,
    fallback: int | None = None,
    *,
    resolve_state_fn: Callable[[Any], Any] | None = None,
    attrs: tuple[str, ...] = ("turn_sequence", "turn_number"),
    check_nested_turn_objs: bool = False,
    default: int | None = 0,
) -> int | None:
    """Return the integer turn sequence from ``host_or_state`` or ``fallback``."""
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = resolve_state_fn(host_or_state) if resolve_state_fn is not None else host_or_state
    if state is None:
        return default
    for attr in attrs:
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    if check_nested_turn_objs:
        for obj_attr in ("current_turn", "turn_history"):
            nested = getattr(state, obj_attr, None)
            seq = getattr(nested, "turn_sequence", None)
            if isinstance(seq, int) and not isinstance(seq, bool):
                return seq
    return default


def shared_ensure_annotations_list(
    state: Any,
    *,
    suppress_setattr_errors: bool = False,
) -> list[dict[str, Any]]:
    """Ensure ``state.annotations`` is a mutable list and return it."""
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    new_anns: list[dict[str, Any]] = []
    if suppress_setattr_errors:
        try:
            setattr(state, "annotations", new_anns)
        except Exception:
            pass
    else:
        setattr(state, "annotations", new_anns)
    return new_anns


def shared_ensure_stats_list(
    player_state: Any,
    key: str,
    *,
    check_is_dict: bool = True,
    copy_mapping: bool = False,
    copy_tuple_bucket: bool = False,
    create_stats_dict: bool = True,
) -> list[Any]:
    """Ensure ``player_state.stats[key]`` is a mutable list and return it."""
    if player_state is None:
        return []
    stats = getattr(player_state, "stats", None)
    invalid = (not isinstance(stats, dict)) if check_is_dict else (stats is None)
    if invalid:
        if not create_stats_dict:
            return []
        stats = dict(stats) if (copy_mapping and isinstance(stats, Mapping)) else {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = list(bucket) if (copy_tuple_bucket and isinstance(bucket, (tuple, list))) else []
        stats[key] = bucket
    return bucket


def shared_ensure_zone_list(
    pstate: Any,
    zone_name: str,
    *,
    create_zones_dict: bool = False,
    coerce_iterables: bool = False,
    coerce_tuple_set_only: bool = False,
    fallback_attr: bool = False,
    missing_zones_error: type[Exception] | None = None,
) -> list[str]:
    """Ensure ``pstate.zones[zone_name]`` is a mutable list and return it."""
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        if coerce_iterables:
            if zone_name not in zones or not isinstance(zones[zone_name], list):
                zones[zone_name] = list(zones.get(zone_name) or ())
            return zones[zone_name]
        zlist = zones.get(zone_name)
        if not isinstance(zlist, list):
            if coerce_tuple_set_only:
                zlist = list(zlist) if isinstance(zlist, (tuple, set)) else []
                zones[zone_name] = zlist
                return zlist
            bucket = zones.setdefault(zone_name, [])
            if isinstance(bucket, list):
                return bucket
        else:
            return zlist
    elif missing_zones_error is not None:
        raise missing_zones_error(
            f"PlayerState for {getattr(pstate, 'seat', '?')!r} lacks mutable zones dict"
        )
    elif create_zones_dict:
        zones = {}
        setattr(pstate, "zones", zones)
        zlist = []
        zones[zone_name] = zlist
        return zlist
    if fallback_attr:
        attr = getattr(pstate, zone_name, None)
        if isinstance(attr, list):
            return attr
    return []


def shared_find_card_by_ref(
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
    """Find a card in ``state.cards`` matching ``ref`` with exact fallback rules."""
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


def shared_is_permanent_card(
    host_or_query: Any,
    card: Any,
    permanent_types: frozenset[str] | set[str],
    *,
    type_line_fn: Callable[..., str] | None = None,
    type_parts_fn: Callable[[Any, Any], tuple[Any, Any, Any]] | None = None,
    check_annotations: bool = False,
    lowercase_types: bool = False,
) -> bool:
    """Return True if ``card`` is a permanent according to its types or annotations."""
    if type_parts_fn is not None:
        types, _sub, _sup = type_parts_fn(host_or_query, card)
    else:
        tl = type_line_fn(host_or_query, card) if type_line_fn is not None else ""
        if not tl:
            types = ()
        else:
            types, _sub, _sup = type_parts(tl)
    if types:
        if lowercase_types:
            if any(str(t).lower() in permanent_types for t in types):
                return True
        elif any(t in permanent_types for t in types):
            return True
    if check_annotations:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            if any(annotations.get(flag) is True for flag in _PERMANENT_ANNOTATION_FLAGS):
                return True
    return False


def shared_next_token_object_id(
    state: Any,
    prefix: str,
    *,
    index: int = 0,
    start_at_len: bool = False,
    template: str = "{prefix}_{idx}",
) -> str:
    """Return the next unused token object id matching ``template``."""
    cards = getattr(state, "cards", None) or {}
    idx = (len(cards) + index + 1) if start_at_len else 1
    while True:
        candidate = template.format(prefix=prefix, idx=idx)
        if candidate not in cards:
            return candidate
        idx += 1


def shared_zone_list(
    pstate: Any,
    zone_name: str,
    *,
    mapping_ok: bool = False,
    require_key_in_zones: bool = False,
    fallback_attr: bool = False,
    create: bool = False,
    create_only_if_none: bool = False,
    default_empty_list: bool = False,
) -> list[Any] | None:
    """Return the mutable zone list for ``zone_name`` on ``pstate``."""
    if pstate is None:
        return [] if default_empty_list else None
    zones = getattr(pstate, "zones", None)
    zones_ok = isinstance(zones, Mapping) if mapping_ok else isinstance(zones, dict)
    if zones_ok:
        if not require_key_in_zones or zone_name in zones:
            z = zones.get(zone_name)
            if isinstance(z, list):
                return z
            if isinstance(zones, dict):
                if create or (create_only_if_none and z is None):
                    new_list: list[Any] = []
                    zones[zone_name] = new_list
                    return new_list
    if fallback_attr:
        attr = getattr(pstate, zone_name, None)
        if isinstance(attr, list):
            return attr
    return [] if default_empty_list else None
