"""Shared parameterized mana-value, draw, zone-move, color, and event helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090


def _coerce_numeric_mv(
    val: Any,
    *,
    return_type: str,
    clamp_nonneg: bool,
    round_decimals: int | None,
) -> int | float | None:
    if not (isinstance(val, (int, float)) and not isinstance(val, bool)):
        return None
    if return_type == "float":
        return float(val)
    if return_type == "int_or_round":
        fval = float(val)
        if fval.is_integer():
            return int(fval)
        return round(fval, round_decimals) if round_decimals is not None else fval
    out = int(val)
    return max(0, out) if clamp_nonneg else out


def _extract_mv_value(
    val: Any,
    *,
    return_type: str,
    clamp_nonneg: bool,
    allow_str_float: bool,
    round_decimals: int | None,
    default: int | float | None,
) -> tuple[bool, int | float | None]:
    coerced = _coerce_numeric_mv(
        val, return_type=return_type, clamp_nonneg=clamp_nonneg, round_decimals=round_decimals
    )
    if coerced is not None:
        return True, coerced
    if allow_str_float and isinstance(val, str):
        try:
            parsed = int(float(val.strip()))
            return True, (max(0, parsed) if clamp_nonneg else parsed)
        except ValueError:
            return True, default
    return False, default


def shared_card_mana_value_lookup(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    sources: tuple[str, ...] = ("card", "ann", "rec"),
    keys: tuple[str, ...] = ("mana_value",),
    return_type: str = "int",
    default: int | float | None = 0,
    clamp_nonneg: bool = False,
    allow_str_float: bool = False,
    first_non_none: bool = False,
    check_none: bool = False,
    require_key_in_ann: bool = False,
    token_zero: bool = False,
    round_decimals: int | None = None,
) -> int | float | None:
    """Resolve a card's mana value across ``card``, ``annotations``, and card record."""
    if check_none and card is None:
        return default
    for source in sources:
        if source == "card":
            obj: Any = card
            is_map = False
        elif source == "ann":
            obj = getattr(card, "annotations", None)
            if not isinstance(obj, Mapping):
                continue
            is_map = True
        elif source == "rec":
            obj = record_for_fn(host_or_query, card)
            if obj is None:
                continue
            is_map = False
        else:
            continue
        for key in keys:
            if is_map:
                if require_key_in_ann and key not in obj:
                    continue
                val = obj.get(key)
            else:
                val = getattr(obj, key, None)
            if first_non_none and val is None:
                continue
            matched, out = _extract_mv_value(
                val,
                return_type=return_type,
                clamp_nonneg=clamp_nonneg,
                allow_str_float=allow_str_float,
                round_decimals=round_decimals,
                default=default,
            )
            if matched or first_non_none:
                return out
    if token_zero and getattr(card, "is_token", False):
        return 0.0 if return_type == "float" else 0
    return default


def shared_move_card_to_state_zone(
    state: Any,
    card: Any,
    zone: str,
    *,
    owner_zone: bool = True,
    include_zones_dict: bool = False,
    remove_from_all_zones_fn: Callable[[Any, str], None],
    owner_fn: Callable[[Any], str],
    controller_fn: Callable[[Any], str],
) -> None:
    """Move ``card`` directly on a lightweight state object (no ``ZoneTransitionOwner``)."""
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        remove_from_all_zones_fn(state, oid)
    card.zone = zone
    if zone == "battlefield":
        ctrl = controller_fn(card)
        pstate = (getattr(state, "players", None) or {}).get(ctrl)
        if pstate is not None:
            if include_zones_dict:
                zones = getattr(pstate, "zones", None)
                if isinstance(zones, dict):
                    zlist = zones.setdefault("battlefield", [])
                    if isinstance(zlist, list) and oid and oid not in zlist:
                        zlist.append(oid)
            zone_list = getattr(pstate, "battlefield", None)
            if isinstance(zone_list, list) and oid and oid not in zone_list:
                zone_list.append(oid)
        bf_list = getattr(state, "battlefield", None)
        if isinstance(bf_list, list) and oid and oid not in bf_list:
            bf_list.append(oid)
    elif owner_zone:
        owner = owner_fn(card)
        pstate = (getattr(state, "players", None) or {}).get(owner)
        if pstate is not None:
            if include_zones_dict:
                zones = getattr(pstate, "zones", None)
                if isinstance(zones, dict):
                    zlist = zones.setdefault(zone, [])
                    if isinstance(zlist, list) and oid and oid not in zlist:
                        zlist.append(oid)
            zone_list = getattr(pstate, zone, None)
            if isinstance(zone_list, list) and oid and oid not in zone_list:
                zone_list.append(oid)
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list) and oid and oid not in global_list:
            global_list.append(oid)
    else:
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list) and oid and oid not in global_list:
            global_list.append(oid)


def _parse_int_opt(val: Any, *, allow_float: bool = False) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int) or (allow_float and isinstance(val, float)):
        return int(val)
    if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
        return int(s)
    return None


def _try_host_power(
    host_or_query: Any, card: Any, source: str, *,
    try_host_attr: bool = False, pass_max_layer_none: bool = False, allow_float: bool = False,
) -> int | None:
    oid = getattr(card, "object_id", None)
    hosts = (host_or_query, getattr(host_or_query, "host", None)) if try_host_attr else (host_or_query,)
    for obj in hosts:
        if obj is None:
            continue
        try:
            if source == "numeric_stat" and oid is not None and callable(fn := getattr(obj, "_numeric_stat", None)):
                v = _parse_int_opt(fn(oid, "power"), allow_float=allow_float)
            elif source == "effective_power_fn" and oid and callable(fn := getattr(obj, "effective_power", None)):
                if pass_max_layer_none:
                    try:
                        v = _parse_int_opt(fn(str(oid), _maximum_layer=None), allow_float=allow_float)
                    except TypeError:
                        v = _parse_int_opt(fn(str(oid)), allow_float=allow_float)
                else:
                    v = _parse_int_opt(fn(str(oid)), allow_float=allow_float)
            elif source == "public_query" and callable(fn := getattr(obj, "_public_object_query_result", None)):
                v = _parse_int_opt(getattr(fn(card, _maximum_layer=None), "effective_power", None), allow_float=allow_float)
            elif source == "effective_data" and callable(fn := getattr(obj, "_effective_card_data", None)):
                eff = fn(card)
                v = _parse_int_opt(eff.get("power"), allow_float=allow_float) if isinstance(eff, Mapping) else None
            else:
                v = None
            if v is not None:
                return v
        except Exception:
            continue
    return None


def shared_card_power_query(
    host_or_query: Any, card: Any, *,
    host_sources: tuple[str, ...] = (), base_sources: tuple[str, ...] = ("ann", "card", "rec"),
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    db_attr: str = "card_db", db_lookup: str = "by_oracle_id",
    try_host_attr: bool = False, pass_max_layer_none: bool = False, allow_float: bool = False,
    ann_keys: tuple[str, ...] = ("power",), copy_meta_key: str | None = None,
    add_counters: bool = False, add_counters_on_host: bool = False, ann_counters: bool = False,
    ann_mod_keys: tuple[str, ...] = (), card_bonus_attr: str | None = None,
    clamp_nonneg: bool = False, default: int | None = 0,
) -> int | None:
    """Resolve a card's power using configurable host/layer queries and fallbacks."""
    if card is None:
        return default
    base: int | None = None
    for src in host_sources:
        val = _try_host_power(host_or_query, card, src, try_host_attr=try_host_attr, pass_max_layer_none=pass_max_layer_none, allow_float=allow_float)
        if val is not None:
            if not add_counters_on_host:
                return max(0, val) if clamp_nonneg else val
            base = val
            break
    ann = getattr(card, "annotations", None)
    if base is None:
        for src in base_sources:
            if src == "ann" and isinstance(ann, Mapping):
                if copy_meta_key and isinstance((meta := ann.get(copy_meta_key)), Mapping) and "power" in meta:
                    base = _parse_int_opt(meta.get("power"), allow_float=allow_float)
                if base is None:
                    for k in ann_keys:
                        if (v := _parse_int_opt(ann.get(k), allow_float=allow_float)) is not None:
                            base = v
                            break
            elif src == "card":
                base = _parse_int_opt(getattr(card, "power", None), allow_float=allow_float)
            elif src == "rec" and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
                base = _parse_int_opt(getattr(rec, "power", None), allow_float=allow_float)
            elif src == "db" and (db := getattr(host_or_query, db_attr, None)) is not None:
                try:
                    key = getattr(card, "oracle_id", None) if db_lookup == "by_oracle_id" else getattr(card, "printed_name", None)
                    row = (db.by_oracle_id(key) if db_lookup == "by_oracle_id" else db.lookup(key)) if key else None
                    base = _parse_int_opt(getattr(row, "power", None), allow_float=allow_float) if row is not None else None
                except Exception:
                    pass
            if base is not None:
                break
    if base is None:
        if default is None:
            return None
        base = default
    total = base
    for cmap in ((getattr(card, "counters", None) if add_counters else None), (ann.get("counters") if ann_counters and isinstance(ann, Mapping) else None)):
        if isinstance(cmap, Mapping):
            total += (_parse_int_opt(cmap.get("+1/+1")) or 0) - (_parse_int_opt(cmap.get("-1/-1")) or 0)
    if ann_mod_keys and isinstance(ann, Mapping):
        total += sum(_parse_int_opt(ann.get(k)) or 0 for k in ann_mod_keys)
    if card_bonus_attr:
        total += _parse_int_opt(getattr(card, card_bonus_attr, 0)) or 0
    return max(0, total) if clamp_nonneg else total


def shared_resolve_mana_value(
    host_or_query: Any, card: Any, *,
    sources: tuple[str, ...] = ("eff", "ann", "card", "db"), keys: tuple[str, ...] = ("mana_value", "cmc"),
    cost_fallback: Callable[[str], int] | None = None, record_for_fn: Callable[[Any, Any], Any] | None = None,
    db_attrs: tuple[str, ...] = ("card_db", "db"), clamp_nonneg: bool = True,
    allow_str_float: bool = False, check_state_db: bool = False,
) -> int:
    """Resolve integer mana value (CR 202.3) across host, card, annotations, and DB."""
    def _num(val: Any) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, (int, float)):
            return max(0, int(val)) if clamp_nonneg else int(val)
        if allow_str_float:
            try:
                out = int(float(val))
                return max(0, out) if clamp_nonneg else out
            except (TypeError, ValueError):
                return None
        return None

    def _extract(obj: Any) -> int | None:
        get = obj.get if isinstance(obj, Mapping) else (lambda k: getattr(obj, k, None))
        for k in keys:
            if (n := _num(get(k))) is not None:
                return n
        if cost_fallback is not None and isinstance((mc := get("mana_cost")), str) and mc.strip():
            return cost_fallback(mc)
        return None

    if card is None:
        return 0
    for src in sources:
        res: int | None = None
        if src == "public_query" and getattr(card, "zone", None) == "battlefield" and callable(fn := getattr(host_or_query, "_public_object_query_result", None)):
            try:
                res = _num(getattr(fn(card), "mana_value", None))
            except Exception:
                pass
        elif src == "eff" and callable(fn := getattr(host_or_query, "_effective_card_data", None)):
            try:
                res = _extract(data) if isinstance((data := fn(card)), Mapping) else None
            except Exception:
                pass
        elif src == "chars" and isinstance((ch := getattr(card, "characteristics", None)), Mapping):
            res = _extract(ch)
        elif src == "ann" and isinstance((ann := getattr(card, "annotations", None)), Mapping):
            res = _extract(ann)
        elif src == "card":
            res = _extract(card)
        elif src == "rec" and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
            res = _extract(rec)
        elif src == "db":
            db = next((getattr(host_or_query, a, None) for a in db_attrs if getattr(host_or_query, a, None) is not None), None)
            if db is None and check_state_db:
                db = getattr(getattr(host_or_query, "engine", None), "card_db", None) or getattr(shared_resolve_state_87928090(host_or_query), "card_db", None)
            if db is not None:
                oid = getattr(card, "oracle_id", None)
                for mname, arg in (("by_oracle_id", oid), ("lookup_oracle_id", oid), ("lookup", getattr(card, "printed_name", None))):
                    if arg and callable(lfn := getattr(db, mname, None)):
                        try:
                            if (row := lfn(str(arg))) is not None and (res := _extract(row)) is not None:
                                break
                        except Exception:
                            pass
        if res is not None:
            return res
    return 0
