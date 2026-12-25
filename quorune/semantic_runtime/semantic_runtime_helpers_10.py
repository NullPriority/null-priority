"""Shared state, zone, counter, and card-lookup helpers (Wave 18).

Extracted from ``quorune/semantic_runtime/`` modules to eliminate duplicate
turn-sequence, active-seat, zone-list, stats/annotations-list, counter,
permanent-type, token-id, and card-ref lookup helpers while preserving exact
fallback order, return types, and edge-case semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from ..characteristic_evaluation import type_parts
from .semantic_runtime_helpers_09 import (
    _MANA_SYMBOL_RE,
    _counter_net,
    _parse_int_stat,
    shared_card_by_ref,
    shared_lookup_card_record,
)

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


def shared_filtered_active_seats(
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


def shared_mana_value_from_cost(
    mana_cost: str | None,
    *,
    zero_symbols: frozenset[str] = frozenset({"X"}),
    hybrid_take_max: bool = True,
) -> int:
    """Compute mana value from a mana cost string (CR 202.3e: X is 0)."""
    if not mana_cost:
        return 0
    total = 0
    for token in _MANA_SYMBOL_RE.findall(str(mana_cost)):
        sym = token.strip().upper()
        if not sym or sym in zero_symbols:
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            if hybrid_take_max:
                numeric = [int(p) for p in parts if p.isdigit()]
                total += max(numeric) if numeric else 1
            else:
                first_num = next((int(p) for p in parts if p.isdigit()), None)
                total += first_num if first_num is not None else 1
        else:
            total += 1
    return total


def _coerce_mana_value(
    raw: Any,
    *,
    clamp_nonneg: bool = False,
    return_float: bool = False,
    parse_str: bool = False,
    require_int_float: bool = False,
    exact_int_float_type: bool = False,
) -> tuple[bool, int | float]:
    """Coerce a raw mana_value candidate; returns ``(ok, value)``."""
    if raw is None or isinstance(raw, bool):
        return False, 0
    if return_float:
        if isinstance(raw, (int, float)):
            return True, float(raw)
        return False, 0
    if exact_int_float_type:
        if type(raw) is int:
            return True, max(0, raw) if clamp_nonneg else raw
        if type(raw) is float:
            return True, max(0, int(raw)) if clamp_nonneg else int(raw)
        return False, 0
    if require_int_float:
        if isinstance(raw, (int, float)):
            val = int(raw)
            return True, max(0, val) if clamp_nonneg else val
        return False, 0
    if parse_str:
        if isinstance(raw, int):
            return True, max(0, raw) if clamp_nonneg else raw
        if isinstance(raw, float):
            if raw.is_integer():
                val = int(raw)
                return True, max(0, val) if clamp_nonneg else val
            return False, 0
        s = str(raw).strip()
        if s.isdigit():
            val = int(s)
            return True, max(0, val) if clamp_nonneg else val
        try:
            f = float(s)
            if f.is_integer():
                val = int(f)
                return True, max(0, val) if clamp_nonneg else val
        except ValueError:
            pass
        return False, 0
    try:
        val = int(raw)
        return True, max(0, val) if clamp_nonneg else val
    except (TypeError, ValueError):
        return False, 0


def _mv_from_cost_safe(
    raw_cost: Any,
    mv_fn: Callable[..., int],
    *,
    hybrid_max: bool = False,
    clamp_nonneg: bool = False,
    catch_all: bool = False,
) -> tuple[bool, int]:
    """Compute mana value from a cost string with optional guards."""
    if not isinstance(raw_cost, str) or not raw_cost.strip():
        return False, 0
    if catch_all:
        try:
            val = int(mv_fn(raw_cost, hybrid_max=True) if hybrid_max else mv_fn(raw_cost))
            return True, max(0, val) if clamp_nonneg else val
        except Exception:
            return False, 0
    val = mv_fn(raw_cost, hybrid_max=True) if hybrid_max else mv_fn(raw_cost)
    return True, max(0, int(val)) if clamp_nonneg else int(val)


def _mv_from_db_source(
    host_or_query: Any,
    card: Any,
    src: str,
    mv_fn: Callable[..., int],
    coerce_kw: dict[str, Any],
    cost_kw: dict[str, Any],
) -> tuple[bool, int | float]:
    """Resolve mana value from ``card_db`` / ``db`` lookup by oracle_id or printed_name."""
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None and src == "db_by_oid":
        card_db = getattr(host_or_query, "db", None)
    if card_db is None:
        return False, 0
    rec = None
    if src == "db_by_oid":
        oid = getattr(card, "oracle_id", None)
        if oid:
            for lname in ("by_oracle_id", "lookup_by_oracle_id"):
                fn = getattr(card_db, lname, None)
                if callable(fn):
                    try:
                        rec = fn(oid)
                        if rec is not None:
                            break
                    except Exception:
                        pass
    else:
        pname = getattr(card, "printed_name", None)
        if pname and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(pname)
            except Exception:
                rec = None
    if rec is None:
        return False, 0
    ok, val = _coerce_mana_value(getattr(rec, "mana_value", None), **coerce_kw)
    if ok:
        return True, val
    return _mv_from_cost_safe(getattr(rec, "mana_cost", None), mv_fn, **cost_kw)


def _mv_from_source(
    src: str,
    host_or_query: Any,
    card: Any,
    ann_map: Mapping[str, Any] | None,
    mv_fn: Callable[..., int],
    coerce_kw: dict[str, Any],
    cost_kw: dict[str, Any],
    get_eff: Callable[[], Any],
    get_rec: Callable[[], Any],
) -> tuple[bool, int | float]:
    """Resolve mana value from a single named source key."""
    if src == "public_query_bf":
        pq = getattr(host_or_query, "_public_object_query_result", None)
        if callable(pq) and getattr(card, "zone", None) == "battlefield":
            try:
                return _coerce_mana_value(getattr(pq(card), "mana_value", None), **coerce_kw)
            except Exception:
                return False, 0
        return False, 0
    if src == "chars_mv":
        chars = getattr(card, "characteristics", None) or {}
        if isinstance(chars, Mapping) and chars.get("mana_value") is not None:
            val = int(chars["mana_value"])
            return True, max(0, val) if coerce_kw["clamp_nonneg"] else val
        return False, 0
    if src == "ann_mv" and ann_map is not None:
        return _coerce_mana_value(ann_map.get("mana_value"), **coerce_kw)
    if src == "ann_cmc" and ann_map is not None:
        return _coerce_mana_value(ann_map.get("cmc"), **coerce_kw)
    if src == "ann_cost" and ann_map is not None:
        return _mv_from_cost_safe(ann_map.get("mana_cost"), mv_fn, **cost_kw)
    if src == "card_mv":
        return _coerce_mana_value(getattr(card, "mana_value", None), **coerce_kw)
    if src == "card_cost":
        return _mv_from_cost_safe(getattr(card, "mana_cost", None), mv_fn, **cost_kw)
    if src == "printed_cost":
        return _mv_from_cost_safe(str(getattr(card, "printed_mana_cost", "") or ""), mv_fn, **cost_kw)
    if src == "eff_cost":
        return _mv_from_cost_safe(get_eff().get("mana_cost"), mv_fn, **cost_kw)
    if src == "eff_mv":
        return _coerce_mana_value(get_eff().get("mana_value"), **coerce_kw)
    if src in ("rec_cost", "rec_mv", "rec_cmc"):
        rec = get_rec()
        if rec is None:
            return False, 0
        if src == "rec_cost":
            return _mv_from_cost_safe(str(getattr(rec, "mana_cost", "") or ""), mv_fn, **cost_kw)
        attr = "mana_value" if src == "rec_mv" else "cmc"
        return _coerce_mana_value(getattr(rec, attr, None), **coerce_kw)
    if src in ("db_by_oid", "db_lookup_name"):
        return _mv_from_db_source(host_or_query, card, src, mv_fn, coerce_kw, cost_kw)
    return False, 0


def shared_card_mana_value(
    host_or_query: Any,
    card: Any,
    *,
    sources: tuple[str, ...],
    mv_from_cost_fn: Callable[..., int] | None = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    effective_data_fn: Callable[[Any, Any], Any] | None = None,
    hybrid_max: bool = False,
    clamp_nonneg: bool = False,
    return_float: bool = False,
    parse_str: bool = False,
    require_int_float: bool = False,
    exact_int_float_type: bool = False,
    catch_all: bool = False,
    missing: int | float | None = 0,
) -> Any:
    """Resolve a card's mana value across ordered ``sources`` (CR 202.3e)."""
    if card is None:
        return missing
    mv_fn = mv_from_cost_fn or shared_mana_value_from_cost
    ann = getattr(card, "annotations", None)
    ann_map = ann if isinstance(ann, Mapping) else None
    coerce_kw = dict(
        clamp_nonneg=clamp_nonneg,
        return_float=return_float,
        parse_str=parse_str,
        require_int_float=require_int_float,
        exact_int_float_type=exact_int_float_type,
    )
    cost_kw = dict(hybrid_max=hybrid_max, clamp_nonneg=clamp_nonneg, catch_all=catch_all)
    eff_cache: list[Any] = []
    rec_cache: list[Any] = []

    def _get_eff() -> Any:
        if not eff_cache:
            eff_cache.append(
                effective_data_fn(host_or_query, card)
                if effective_data_fn is not None
                else host_or_query._effective_card_data(card)
            )
        return eff_cache[0]

    def _get_rec() -> Any:
        if not rec_cache:
            rec: Any = None
            if record_for_fn is not None:
                try:
                    rec = record_for_fn(host_or_query, card)
                except Exception:
                    rec = None
            else:
                fn = getattr(host_or_query, "card_record", None)
                if callable(fn):
                    try:
                        rec = fn(card)
                    except Exception:
                        rec = None
            rec_cache.append(rec)
        return rec_cache[0]

    for src in sources:
        ok, val = _mv_from_source(
            src, host_or_query, card, ann_map, mv_fn, coerce_kw, cost_kw, _get_eff, _get_rec
        )
        if ok:
            return val
    return missing


def shared_card_power(
    host_or_query: Any,
    card: Any,
    *,
    effect: Mapping[str, Any] | None = None,
    item: Any = None,
    explicit_power: int | None = None,
    db_entry_fn: Callable[[Any, Any], Any] | None = None,
    check_base_power_mod: bool = False,
    strip_str: bool = False,
    check_mapping_entry: bool = False,
    add_counters: bool = False,
    clamp_nonneg: bool = False,
    missing: int | None = None,
) -> int | None:
    """Resolve a card's power from explicit overrides, annotations, DB, and counters."""
    if isinstance(explicit_power, int) and not isinstance(explicit_power, bool):
        return explicit_power
    if effect is not None:
        for key in ("attacker_power", "power_override", "power"):
            raw = effect.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
    if item is not None:
        context = getattr(item, "context", None)
        if isinstance(context, Mapping):
            for key in ("attacker_power", "power_override", "power"):
                raw = context.get(key)
                if isinstance(raw, int) and not isinstance(raw, bool):
                    return raw
    if card is None:
        return missing
    base: int | None = None
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        base = _parse_int_stat(annotations.get("power"), strip_str=strip_str)
        if base is None and check_base_power_mod:
            base_p = annotations.get("base_power")
            mod_p = annotations.get("power_mod", 0)
            if isinstance(base_p, int) and not isinstance(base_p, bool):
                base = base_p + (
                    mod_p if isinstance(mod_p, int) and not isinstance(mod_p, bool) else 0
                )
    if base is None:
        entry: Any = None
        if db_entry_fn is not None:
            entry = db_entry_fn(host_or_query, card)
        else:
            oracle_id = getattr(card, "oracle_id", None)
            card_db = getattr(host_or_query, "card_db", None)
            by_oid = getattr(card_db, "by_oracle_id", None) if card_db is not None else None
            if oracle_id and callable(by_oid):
                try:
                    entry = by_oid(oracle_id)
                except Exception:
                    entry = None
        if entry is not None:
            raw = getattr(entry, "power", None)
            if raw is None and check_mapping_entry and isinstance(entry, Mapping):
                raw = entry.get("power")
            base = _parse_int_stat(raw, strip_str=strip_str)
    if not add_counters:
        return base if base is not None else missing
    power = (base if base is not None else 0) + _counter_net(card)
    return max(0, power) if clamp_nonneg else power


def shared_numeric_power(
    host_or_query: Any,
    card: Any,
    *,
    effective_card_data_fn: Callable[[Any, Any], Mapping[str, Any]],
    parse_int_fn: Callable[[Any], int | None] | None = None,
    fallback: int = 0,
    guard_none_card: bool = False,
    check_effective_power_method: bool = False,
    earthbent_ann_base: bool = False,
    check_base_power_override: bool = False,
) -> int:
    """Return numeric power for ``card`` using host stat hooks, effective data, and counters."""
    if guard_none_card and card is None:
        return fallback
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    if check_effective_power_method:
        eff_fn = getattr(host_or_query, "effective_power", None)
        if callable(eff_fn):
            try:
                return int(eff_fn(card.object_id))
            except Exception:
                pass
    parse = parse_int_fn or (lambda raw: _parse_int_stat(raw, strip_str=True))
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    base: int | None = None
    if earthbent_ann_base and ann_map.get("earthbent"):
        base = parse(ann_map.get("base_power"))
    else:
        if check_base_power_override:
            base = parse(ann_map.get("base_power_override"))
        if base is None:
            data = effective_card_data_fn(host_or_query, card)
            raw = data.get("power")
            if parse_int_fn is None and isinstance(raw, float) and not isinstance(raw, bool):
                base = int(raw)
            else:
                base = parse(raw)
    return (fallback if base is None else base) + _counter_net(card)


def shared_host_card_record(
    host_or_query: Any,
    card: Any,
    *,
    db_attrs: tuple[str, ...] = ("card_db", "db"),
    lookup_order: tuple[tuple[str, str], ...] = (("lookup", "printed_name"),),
    catch_all: bool = True,
    return_none_on_host_error: bool = False,
) -> Any | None:
    """Resolve a card record via ``host_or_query.card_record`` or DB fallback."""
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        try:
            rec = getter(card)
            if rec is not None or return_none_on_host_error:
                return rec
        except Exception:
            if return_none_on_host_error:
                return None
    return shared_lookup_card_record(
        host_or_query,
        card,
        db_attrs=db_attrs,
        lookup_order=lookup_order,
        catch_all=catch_all,
    )


def shared_resolve_effective_type_line(
    host_or_query: Any,
    card: Any,
    *,
    sources: tuple[str, ...],
    eff_data_fn: Callable[[Any, Any], Any] | None = None,
    type_line_fn: Callable[[Any, Any], str] | None = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    check_nested_host: bool = False,
    require_strip: bool = False,
    catch_all: bool = False,
) -> str:
    """Resolve a card's effective type line across ordered ``sources``."""
    if card is None:
        return ""
    candidates: list[Any] = [host_or_query]
    if check_nested_host:
        nested = getattr(host_or_query, "host", None)
        if nested is not None:
            candidates.append(nested)
    for src in sources:
        if src == "eff_fn" and eff_data_fn is not None:
            eff = eff_data_fn(host_or_query, card)
            if eff is not None:
                tl = getattr(eff, "type_line", None)
                if tl is None and isinstance(eff, Mapping):
                    tl = eff.get("type_line")
                if isinstance(tl, str) and (tl.strip() if require_strip else tl):
                    return tl
                if tl and not require_strip:
                    return str(tl)
        elif src == "host_eff":
            for owner in candidates:
                eff_fn = getattr(owner, "_effective_card_data", None)
                if not callable(eff_fn):
                    continue
                try:
                    data = eff_fn(card)
                except Exception:
                    if catch_all:
                        continue
                    raise
                if isinstance(data, Mapping):
                    tl = data.get("type_line")
                    if isinstance(tl, str) and (tl.strip() if require_strip else tl):
                        return tl
        elif src == "tl_fn" and type_line_fn is not None:
            tl = type_line_fn(host_or_query, card)
            if tl:
                return str(tl)
        elif src == "db_lookup":
            card_db = getattr(host_or_query, "card_db", None)
            if card_db is not None:
                try:
                    rec = card_db.lookup(getattr(card, "printed_name", "") or "")
                    if rec is not None and getattr(rec, "type_line", None):
                        return str(rec.type_line)
                except Exception:
                    pass
        elif src == "rec" and record_for_fn is not None:
            for owner in candidates:
                rec = record_for_fn(owner, card)
                if rec is not None:
                    tl = getattr(rec, "type_line", None)
                    if isinstance(tl, str) and (tl.strip() if require_strip else tl):
                        return tl
        elif src == "card":
            tl = getattr(card, "type_line", None)
            if isinstance(tl, str) and (tl.strip() if require_strip else tl):
                return tl
            if tl and not require_strip:
                return str(tl)
        elif src == "ann":
            ann = getattr(card, "annotations", None)
            if isinstance(ann, Mapping):
                tl = ann.get("type_line")
                if isinstance(tl, str) and (tl.strip() if require_strip else tl):
                    return tl
                if tl and not require_strip:
                    return str(tl)
    return ""


def shared_top_library_card(
    host_or_state: Any,
    seat: str,
    *,
    resolve_state_fn: Callable[[Any], Any] | None = None,
    top_index: int = 0,
    lib_attr_fallback: bool = False,
    library_zone_fn: Callable[[Any, str], list[Any] | None] | None = None,
    require_list: bool = False,
    card_lookup_fn: Callable[[Any, str], Any] | None = None,
    lookup_with_host: bool = False,
    state_cards_fallback: bool = False,
    card_owner_fn: Callable[[Any], str] | None = None,
    lowercase_zone: bool = False,
    sort_by_zone_index: bool = False,
) -> Any | None:
    """Return the top card of ``seat``'s library without moving it."""
    state = resolve_state_fn(host_or_state) if resolve_state_fn is not None else host_or_state
    if state is None or (lib_attr_fallback and not seat):
        return None
    cards = getattr(state, "cards", None) or {}
    if library_zone_fn is not None:
        lib = library_zone_fn(state, seat)
        if lib is not None:
            if not lib:
                return None
            top_id = str(lib[top_index])
            if card_lookup_fn is not None:
                return card_lookup_fn(state, top_id)
            return cards.get(top_id)
    else:
        players = getattr(state, "players", None)
        pstate = players.get(seat) if isinstance(players, Mapping) else None
        if pstate is not None:
            if lib_attr_fallback:
                lib = getattr(pstate, "library", None)
                if isinstance(lib, (list, tuple)) and lib:
                    top = lib[top_index]
                    if isinstance(top, str):
                        if card_lookup_fn is not None:
                            return card_lookup_fn(
                                host_or_state if lookup_with_host else state, top
                            )
                        return shared_card_by_ref(host_or_state, top, unwrap_state=True)
                    return top
            else:
                zones = getattr(pstate, "zones", None)
                if require_list and not isinstance(zones, Mapping):
                    return None
                lib = (zones or {}).get("library")
                if require_list:
                    if not isinstance(lib, list) or not lib:
                        return None
                elif not lib:
                    return None
                top_val = lib[top_index]
                top_id = str(top_val) if top_index == 0 else top_val
                if card_lookup_fn is not None:
                    card = cards.get(top_id) if lookup_with_host else card_lookup_fn(state, top_id)
                    if card is None and lookup_with_host:
                        card = card_lookup_fn(host_or_state, top_id)
                    return card
                return cards.get(top_id)
    if not state_cards_fallback:
        return None
    lib_cards = [
        c
        for c in cards.values()
        if (str(getattr(c, "zone", "") or "").lower() if lowercase_zone else str(getattr(c, "zone", "") or "")) == "library"
        and (card_owner_fn(c) if card_owner_fn is not None else getattr(c, "owner", None)) == seat
    ]
    if not lib_cards:
        return None
    if sort_by_zone_index:
        def _lib_key(c: Any) -> tuple[int, str]:
            idx = getattr(c, "zone_index", None)
            if idx is None:
                ann = getattr(c, "annotations", None)
                if isinstance(ann, Mapping):
                    idx = ann.get("library_index")
            return (int(idx) if isinstance(idx, int) else 0, str(getattr(c, "ref", "") or ""))
        lib_cards.sort(key=_lib_key)
    return lib_cards[0]


def shared_legal_hand_cards(
    host_or_query: Any,
    seat: str,
    *,
    resolve_state_fn: Callable[[Any], Any],
    source: str = "zone",
    return_cards: bool = False,
    require_hand_zone: bool = False,
    owner_fn: Callable[[Any], str] | None = None,
    owner_fallback_controller: bool = False,
    sort_unique: bool = True,
    scan_fallback: bool = False,
) -> tuple[Any, ...]:
    """Return legal hand card refs (or card objects) for ``seat``."""
    state = resolve_state_fn(host_or_query)
    if return_cards and not seat:
        return ()
    cards = getattr(state, "cards", None) or {}
    if source == "zone":
        players = getattr(state, "players", None) or {}
        pstate = players.get(seat)
        if pstate is None:
            return ()
        hand = pstate.zones.get("hand") or ()
        if return_cards:
            result: list[Any] = []
            seen: set[str] = set()
            for oid in hand:
                card = cards.get(oid)
                if card is not None and (not require_hand_zone or getattr(card, "zone", None) == "hand") and oid not in seen:
                    seen.add(oid)
                    result.append(card)
            if scan_fallback:
                for oid, card in cards.items():
                    if oid not in seen and getattr(card, "zone", None) == "hand" and str(getattr(card, "owner", "")) == seat:
                        seen.add(oid)
                        result.append(card)
            return tuple(result)
        refs = [
            str(card.ref)
            for oid in hand
            for card in (cards.get(oid),)
            if card is not None
            and (not require_hand_zone or getattr(card, "zone", None) == "hand")
            and getattr(card, "ref", None)
        ]
        return tuple(sorted(set(refs))) if sort_unique else tuple(dict.fromkeys(refs))
    refs = []
    for card in cards.values():
        if getattr(card, "zone", None) != "hand":
            continue
        owner = (
            owner_fn(card)
            if owner_fn is not None
            else str(
                (
                    getattr(card, "owner", getattr(card, "controller", ""))
                    if owner_fallback_controller
                    else getattr(card, "owner", "")
                )
                or ""
            )
        )
        if owner != seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and (sort_unique or ref not in refs):
            refs.append(ref)
    return tuple(sorted(set(refs))) if sort_unique else tuple(refs)


def shared_legal_opponent_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    iter_cards_fn: Callable[[Any], Iterable[Any]] | None = None,
    predicate_fn: Callable[[Any, Any], bool] | None = None,
    ref_fn: Callable[..., str] | None = None,
    controller_fn: Callable[[Any], str] | None = None,
    check_battlefield_zone: bool = False,
    is_creature_fn: Callable[[Any, Any], bool] | None = None,
    targetable_fn: Callable[[Any, str], bool] | None = None,
    require_nonempty_ctrl: bool = True,
    dedup: bool = True,
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by opponents."""
    cards = iter_cards_fn(host_or_query) if iter_cards_fn is not None else host_or_query.state.cards.values()
    refs: list[str] = []
    seen: set[str] = set()
    for idx, card in enumerate(cards):
        if predicate_fn is not None:
            if predicate_fn(host_or_query, card):
                ref = ref_fn(card, idx) if ref_fn is not None else str(card.ref)
                if not dedup or ref not in seen:
                    seen.add(ref)
                    refs.append(ref)
            continue
        ref = ref_fn(card) if ref_fn is not None else str(getattr(card, "ref", "") or "")
        if not ref or (dedup and ref in seen):
            continue
        if check_battlefield_zone and getattr(card, "zone", None) != "battlefield":
            continue
        if is_creature_fn is not None and not is_creature_fn(host_or_query, card):
            continue
        card_ctrl = controller_fn(card) if controller_fn is not None else getattr(card, "controller", None)
        if (require_nonempty_ctrl and not card_ctrl) or card_ctrl == controller:
            continue
        if targetable_fn is not None and not targetable_fn(card, controller):
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def shared_legal_any_target_refs(
    host_or_query: Any,
    *,
    resolve_state_fn: Callable[[Any], Any] | None = None,
    seats_fn: Callable[[Any], Iterable[str]] | None = None,
    sort_seats: bool = False,
    player_filter_fn: Callable[[Any, str, Any], bool] | None = None,
    cards_fn: Callable[[Any], Iterable[Any]] | None = None,
    card_filter_fn: Callable[[Any, Any], bool] | None = None,
    ref_fn: Callable[[Any], str] | None = None,
    sort_perms: bool = False,
    dedup_preserve_order: bool = False,
) -> tuple[str, ...]:
    """Return legal 'any target' refs (in-game players plus damageable permanents)."""
    refs: list[str] = []
    if seats_fn is not None:
        refs.extend(seats_fn(host_or_query))
    else:
        state = resolve_state_fn(host_or_query) if resolve_state_fn is not None else getattr(host_or_query, "state", None)
        if state is None:
            return ()
        players = getattr(state, "players", None)
        if isinstance(players, Mapping):
            keys = sorted(players.keys()) if sort_seats else players.keys()
            for seat in keys:
                if player_filter_fn is None or player_filter_fn(state, str(seat), players[seat]):
                    refs.append(str(seat))
    if cards_fn is not None:
        cards = cards_fn(host_or_query)
    else:
        state = resolve_state_fn(host_or_query) if resolve_state_fn is not None else getattr(host_or_query, "state", None)
        raw_cards = getattr(state, "cards", {}) if state is not None else {}
        cards = raw_cards.values() if isinstance(raw_cards, Mapping) else ()
    perm_refs: list[str] = []
    for card in cards:
        if card_filter_fn is not None and not card_filter_fn(host_or_query, card):
            continue
        ref = ref_fn(card) if ref_fn is not None else getattr(card, "ref", "")
        if isinstance(ref, str) and ref:
            perm_refs.append(ref)
    if sort_perms:
        refs.extend(sorted(set(perm_refs)))
    else:
        refs.extend(perm_refs)
    return tuple(dict.fromkeys(refs)) if dedup_preserve_order else tuple(refs)
