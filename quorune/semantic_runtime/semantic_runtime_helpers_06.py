"""Shared parameterized mana-value, draw, zone-move, shuffle, color, and event helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
import json
import random
import re
from typing import Any

from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


def shared_mana_value_from_cost(
    mana_cost: str | None,
    *,
    skip_phyrexian_and_vars: bool = False,
) -> int:
    """Compute mana value (CR 202.3) from a Scryfall-style mana cost string.

    Unlike ``shared_parse_mana_value_from_cost`` in ``semantic_runtime_helpers_04``,
    this helper takes ``max(nums)`` across hybrid/split components (e.g. ``{R/2}`` -> 2).
    """
    if not mana_cost:
        return 0
    total = 0
    for symbol in _MANA_SYMBOL_RE.findall(mana_cost):
        tok = symbol.strip().upper()
        if not tok or tok in ("X", "Y", "Z"):
            continue
        if tok.isdigit():
            total += int(tok)
        elif "/" in tok:
            if skip_phyrexian_and_vars:
                parts = [p for p in tok.split("/") if p]
                best = 0
                for part in parts:
                    if part.isdigit():
                        best = max(best, int(part))
                    elif part not in ("X", "Y", "Z", "P"):
                        best = max(best, 1)
                total += best
            else:
                parts = tok.split("/")
                nums = [int(p) for p in parts if p.isdigit()]
                total += max(nums) if nums else 1
        else:
            total += 1
    return total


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


def shared_effective_card_mana_value(
    host: Any,
    card: Any,
    *,
    check_hasattr: bool = False,
    check_rec_cmc: bool = False,
    require_nonneg: bool = False,
    require_integer_float: bool = True,
) -> int | None:
    """Resolve exact integer mana value via ``host._effective_card_data`` then ``host.card_record``."""
    if check_hasattr:
        eff = host._effective_card_data(card) if hasattr(host, "_effective_card_data") else {}
    else:
        eff = host._effective_card_data(card)
    raw = eff.get("mana_value")
    if raw is None:
        raw = eff.get("cmc")
    if raw is None:
        rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
            if check_rec_cmc and raw is None:
                raw = getattr(rec, "cmc", None)
    if isinstance(raw, bool):
        return None
    if require_integer_float:
        if isinstance(raw, int):
            return raw if (not require_nonneg or raw >= 0) else None
        if isinstance(raw, float) and raw.is_integer():
            val = int(raw)
            return val if (not require_nonneg or val >= 0) else None
        return None
    if isinstance(raw, (int, float)):
        val = int(raw)
        return val if (not require_nonneg or val >= 0) else None
    return None


def shared_card_mana_value_with_cost_fallback(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    mana_value_from_cost_fn: Callable[[str], int],
    check_card_first: bool = True,
) -> int:
    """Compute mana value using numeric fields with ``mana_cost`` parsing fallback."""
    if check_card_first:
        for attr in ("mana_value", "cmc"):
            raw = getattr(card, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return int(raw)
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            for key in ("mana_value", "cmc"):
                raw = annotations.get(key)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    return int(raw)
            cost = annotations.get("mana_cost")
            if isinstance(cost, str) and cost:
                return mana_value_from_cost_fn(cost)
        cost = getattr(card, "mana_cost", None)
        if isinstance(cost, str) and cost:
            return mana_value_from_cost_fn(cost)
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            for attr in ("mana_value", "cmc"):
                raw = getattr(rec, attr, None)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    return int(raw)
            rec_cost = getattr(rec, "mana_cost", None)
            if isinstance(rec_cost, str) and rec_cost:
                return mana_value_from_cost_fn(rec_cost)
        return 0
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
        cmc = getattr(rec, "cmc", None)
        if isinstance(cmc, (int, float)) and not isinstance(cmc, bool):
            return int(cmc)
        mc = getattr(rec, "mana_cost", None)
        if isinstance(mc, str):
            return mana_value_from_cost_fn(mc)
    mc = getattr(card, "mana_cost", None)
    if isinstance(mc, str):
        return mana_value_from_cost_fn(mc)
    return 0


def shared_draw_one_card_strict(sink: Any, player: str, *, reason: str) -> list[str]:
    """Draw one card strictly via ``sink.draw`` or ``sink._draw_cards``."""
    if hasattr(sink, "draw"):
        return list(sink.draw(player, 1, reason=reason))
    if hasattr(sink, "_draw_cards"):
        sink._draw_cards(player, 1, reason=reason)
        return []
    raise SemanticNodeError(f"Sink {type(sink).__name__!r} does not support drawing cards")


def shared_draw_one_card_via_draw_card(
    sink: Any,
    controller: str,
    *,
    card_by_ref_fn: Callable[[Any, str], Any],
    set_controller: bool = False,
) -> str | None:
    """Draw one card using ``sink.draw_card`` with ``sink.move_card`` / zone-list fallback."""
    draw_fn = getattr(sink, "draw_card", None)
    if callable(draw_fn):
        drawn = draw_fn(controller)
        return str(getattr(drawn, "ref", drawn)) if drawn is not None else None
    state = shared_resolve_state_87928090(sink)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.get("library")
    if not library:
        return None
    card_id = library[0]
    card = state.cards.get(card_id) or card_by_ref_fn(state, card_id)
    if card is None:
        return None
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=controller)
    else:
        library.pop(0)
        hand = zones.setdefault("hand", [])
        hand.append(card.object_id)
        card.zone = "hand"
        if set_controller:
            card.controller = controller
    return str(card.ref)


def shared_draw_one_card_via_draw_cards_end(
    sink: Any,
    seat: str,
    *,
    strict_player_lookup: bool = False,
) -> str | None:
    """Draw the top card (end of library list) using ``sink.draw_cards`` hand-diff or pop()."""
    state = shared_resolve_state_87928090(sink)
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        if strict_player_lookup:
            before_hand = list(state.players[seat].zones.get("hand", ()))
            draw_fn(seat, 1)
            after_hand = list(state.players[seat].zones.get("hand", ()))
        else:
            players = getattr(state, "players", {}) or {}
            pstate = players.get(seat)
            before_hand = list(pstate.zones.get("hand", ())) if pstate is not None else []
            draw_fn(seat, 1)
            after_hand = list(pstate.zones.get("hand", ())) if pstate is not None else []
        new_oids = [oid for oid in after_hand if oid not in before_hand]
        return new_oids[0] if new_oids else None

    players = getattr(state, "players", {}) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    library = pstate.zones.setdefault("library", [])
    if not library:
        return None
    oid = library.pop()
    hand = pstate.zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return oid


def shared_draw_one_card_direct(
    sink: Any,
    seat: str,
    *,
    from_end: bool = False,
    check_types: bool = False,
    dedup_hand: bool = False,
    return_tuple: bool = False,
) -> str | None | tuple[bool, str | None]:
    """Draw one card directly from player's library zone list to hand zone list."""
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return (False, None) if return_tuple else None
    if check_types:
        zones = getattr(player, "zones", None)
        if not isinstance(zones, dict):
            return (False, None) if return_tuple else None
        library = zones.get("library", [])
        if not isinstance(library, list) or not library:
            return (False, None) if return_tuple else None
        hand = zones.setdefault("hand", [])
    else:
        library = player.zones.setdefault("library", []) if from_end else player.zones.get("library", [])
        if not library:
            return (False, None) if return_tuple else None
        hand = player.zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}
    oid = library.pop() if from_end else library.pop(0)
    card = cards.get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
        drawn_ref = str(getattr(card, "ref", oid))
    else:
        drawn_ref = str(oid)
    if (not check_types or isinstance(hand, list)) and (not dedup_hand or oid not in hand):
        hand.append(oid)
    return (True, drawn_ref) if return_tuple else drawn_ref


def shared_draw_one_card_via_move(
    sink: Any,
    seat: str,
    *,
    card_by_id_or_ref_fn: Callable[[Any, str], Any],
    move_card_to_zone_fn: Callable[..., Any],
    return_empty_flag: bool = False,
    append_missing_to_hand: bool = False,
    include_object_id_fallback: bool = False,
) -> str | None | tuple[str | None, bool]:
    """Draw top card (index 0) via ``move_card_to_zone_fn``."""
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return (None, True) if return_empty_flag else None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return (None, True) if return_empty_flag else None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return (None, True) if return_empty_flag else None
    top_id = str(lib[0])
    card = card_by_id_or_ref_fn(state, top_id)
    if card is None:
        lib.pop(0)
        if append_missing_to_hand:
            hand = zones.get("hand")
            if isinstance(hand, list):
                hand.append(top_id)
        return (top_id, False) if return_empty_flag else top_id
    move_card_to_zone_fn(sink, card, "hand")
    if include_object_id_fallback:
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or top_id)
    else:
        ref = str(getattr(card, "ref", "") or top_id)
    return (ref, False) if return_empty_flag else ref


def shared_draw_cards_list(
    sink: Any,
    seat: str,
    count: int,
    *,
    diff_hand_on_draw_fn: bool = False,
    check_zone_types: bool = False,
) -> list[str]:
    """Draw up to ``count`` cards for ``seat``, returning drawn object IDs."""
    if count <= 0:
        return []
    if not diff_hand_on_draw_fn:
        draw_fn = getattr(sink, "draw_cards", None)
        if callable(draw_fn):
            res = draw_fn(seat, count)
            if isinstance(res, (list, tuple)):
                return [str(x) for x in res]
            return []
    state = shared_resolve_state_87928090(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    if diff_hand_on_draw_fn and callable(getattr(sink, "draw_cards", None)):
        try:
            before = list(pstate.zones.get("hand", []))
            sink.draw_cards(seat, count)
            after = list(pstate.zones.get("hand", []))
            return [str(oid) for oid in after if oid not in before]
        except Exception:
            pass
    if check_zone_types:
        zones = getattr(pstate, "zones", None)
        if not isinstance(zones, dict):
            return []
        library = zones.get("library")
        hand = zones.setdefault("hand", [])
        if not isinstance(library, list) or not isinstance(hand, list):
            return []
    else:
        library = pstate.zones.get("library")
        if not isinstance(library, list):
            return []
        hand = pstate.zones.setdefault("hand", [])
    drawn: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
        hand.append(oid)
        drawn.append(str(oid))
    return drawn


def shared_move_card_zone_fallback_ext(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller: str | None = None,
    to_top: bool = False,
    update_battlefield_attrs: bool = True,
    owner_fn: Callable[[Any], str],
    controller_fn: Callable[[Any], str],
    remove_from_zone_list_fn: Callable[[list[Any], Any], None],
) -> bool:
    """Fallback zone move supporting ``to_top`` insertion and optional battlefield attr updates."""
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = owner_fn(card)
    old_ctrl = controller_fn(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            remove_from_zone_list_fn(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    if update_battlefield_attrs and destination == "battlefield" and controller:
        dst_seat = controller
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                remove_from_zone_list_fn(dst_list, card)
                if to_top:
                    dst_list.insert(0, oid)
                else:
                    dst_list.append(oid)
    card.zone = destination
    if update_battlefield_attrs and destination == "battlefield":
        card.controller = controller or old_owner
        card.tapped = False
    return True


def shared_move_card_to_zone_zto_fallback(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    to_top: bool = False,
    handle_exile: bool = False,
    handle_battlefield: bool = False,
    short_circuit_library_top: bool = False,
    pass_controller_to_fallback: bool = True,
    pass_to_top_to_fallback: bool = False,
    owner_fn: Callable[[Any], str],
    fallback_fn: Callable[..., bool],
) -> bool:
    """Move ``card`` to ``destination`` via ``ZoneTransitionOwner`` with fallback."""
    state = shared_resolve_state_87928090(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    if short_circuit_library_top and destination == "library" and to_top:
        return fallback_fn(
            state, card, "library", owner_seat=owner_fn(card), to_top=True
        )
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if handle_exile and destination == "exile":
            owner.move_card(oid, "exile", exiling_controller=exiling_controller)
        elif handle_battlefield and destination == "battlefield":
            owner.move_card(oid, "battlefield", controller=controller or owner_fn(card))
        else:
            owner.move_card(oid, destination)
        return True
    except Exception:
        pass
    kwargs: dict[str, Any] = {"owner_seat": owner_fn(card)}
    if pass_controller_to_fallback:
        kwargs["controller"] = controller
    if pass_to_top_to_fallback:
        kwargs["to_top"] = to_top
    return fallback_fn(state, card, destination, **kwargs)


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


def shared_move_card_to_exile_zto(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str,
    zto_controller_owner: bool = False,
    zto_reason: str | None = None,
    catch_zto_error: bool = False,
    clear_all_seats: bool = False,
) -> None:
    """Move ``card`` to exile via ``ZoneTransitionOwner`` when available, else direct zone mutation."""
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or exiling_controller)
    if catch_zto_error:
        if hasattr(sink, "move_card"):
            try:
                from ..zone_transitions import ZoneTransitionOwner

                kwargs: dict[str, Any] = {"exiling_controller": exiling_controller}
                if zto_controller_owner:
                    kwargs["controller"] = owner
                if zto_reason is not None:
                    kwargs["reason"] = zto_reason
                ZoneTransitionOwner(sink).move_card(oid, "exile", **kwargs)
                return
            except Exception:
                pass
    elif callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        kwargs = {"exiling_controller": exiling_controller}
        if zto_controller_owner:
            kwargs["controller"] = owner
        if zto_reason is not None:
            kwargs["reason"] = zto_reason
        ZoneTransitionOwner(sink).move_card(oid, "exile", **kwargs)
        return

    state = shared_resolve_state_87928090(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)
    players = getattr(state, "players", {}) or {}
    if clear_all_seats:
        for pseat in (old_controller, owner, exiling_controller):
            ps = players.get(pseat)
            if ps is not None and old_zone in ps.zones:
                while oid in ps.zones[old_zone]:
                    ps.zones[old_zone].remove(oid)
    elif old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    card.zone = "exile"
    card.controller = owner
    card.tapped = False
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("exile", [])
        if oid not in dest_zone:
            dest_zone.append(oid)


def shared_shuffle_library(
    sink: Any,
    seat: str,
    *,
    seed_fn: Callable[[Any, Any, list[Any]], Any],
    return_mode: str = "bool",
    rng_source: str = "both",
    require_random_instance: bool = False,
    check_shuffle_callable: bool = False,
    try_sink_method_first: bool = False,
    sink_method_fallback: bool = False,
    zones_mapping_check: bool = False,
    check_zones_dict: bool = False,
    ensure_zone_list_fn: Callable[[Any, str], list[Any]] | None = None,
) -> bool | int | None:
    """Shuffle ``seat``'s library preserving return type (``bool``/``int``/``None``) and seeding."""
    def _empty_ret() -> bool | int | None:
        if return_mode == "int":
            return 0
        if return_mode == "none":
            return None
        return False

    def _ok_ret(length: int) -> bool | int | None:
        if return_mode == "int":
            return length
        if return_mode == "none":
            return None
        return True

    if try_sink_method_first and hasattr(sink, "shuffle_library") and callable(sink.shuffle_library):
        try:
            sink.shuffle_library(seat)
            return _ok_ret(0)
        except Exception:
            pass

    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return _empty_ret()
    if ensure_zone_list_fn is not None:
        lib = ensure_zone_list_fn(pstate, "library")
    else:
        zones = getattr(pstate, "zones", None)
        if zones_mapping_check and not isinstance(zones, Mapping):
            return _empty_ret()
        if check_zones_dict and not isinstance(zones, dict):
            return _empty_ret()
        if not zones_mapping_check and not check_zones_dict:
            zones = zones or {}
        lib = zones.get("library")
        if not isinstance(lib, list):
            return _empty_ret()
    if len(lib) <= 1:
        return _ok_ret(len(lib))

    if rng_source == "sink":
        rng = getattr(sink, "rng", None)
    elif rng_source == "state":
        rng = getattr(state, "rng", None)
    else:
        rng = getattr(sink, "rng", None) or getattr(state, "rng", None)

    has_rng = (
        isinstance(rng, random.Random)
        if require_random_instance
        else (
            rng is not None
            and (callable(getattr(rng, "shuffle", None)) if check_shuffle_callable else hasattr(rng, "shuffle"))
        )
    )
    if has_rng:
        rng.shuffle(lib)
    elif sink_method_fallback and hasattr(sink, "shuffle_library") and callable(getattr(sink, "shuffle_library")):
        sink.shuffle_library(seat)
    else:
        random.Random(seed_fn(sink, state, lib)).shuffle(lib)
    return _ok_ret(len(lib))


def shared_card_colors_from_ann_or_db(
    host_or_query: Any,
    card: Any,
    *,
    normalize_fn: Callable[[Any], frozenset[str]] | None = None,
    check_color_key: bool = False,
) -> frozenset[str]:
    """Return uppercase color symbols from ``card.annotations`` then ``card_db.by_oracle_id``."""
    if card is None:
        return frozenset()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        if "colors" in annotations:
            raw = annotations.get("colors")
            if normalize_fn is not None:
                return normalize_fn(raw)
            if isinstance(raw, (list, tuple, set, frozenset)):
                return frozenset(
                    str(c).strip().upper()
                    for c in raw
                    if isinstance(c, str) and str(c).strip()
                )
        if check_color_key and "color" in annotations and normalize_fn is not None:
            return normalize_fn(annotations.get("color"))
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                if normalize_fn is not None:
                    return normalize_fn(getattr(entry, "colors", ()))
                raw_colors = getattr(entry, "colors", None)
                if isinstance(raw_colors, (list, tuple, set, frozenset)):
                    return frozenset(
                        str(c).strip().upper()
                        for c in raw_colors
                        if isinstance(c, str) and str(c).strip()
                    )
            except Exception:
                pass
    return frozenset()


def shared_card_colors_ordered(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    color_map: Mapping[str, str] | None = None,
    check_card_mana_cost_before_rec: bool = False,
) -> tuple[str, ...]:
    """Return normalized uppercase color letters (W/U/B/R/G) with optional name mapping."""
    def _norm_item(c: Any) -> str:
        s = str(c).strip()
        if color_map is not None:
            return color_map.get(s.lower(), s.upper())
        return str(c).upper()

    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(_norm_item(c) for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(_norm_item(c) for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(_norm_item(c) for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    if check_card_mana_cost_before_rec:
        mana_cost = str(getattr(card, "mana_cost", "") or "")
        if not mana_cost and isinstance(anns, Mapping):
            mana_cost = str(anns.get("mana_cost") or "")
        if not mana_cost:
            rec = record_for_fn(host_or_query, card)
            if rec is not None:
                rec_colors = getattr(rec, "colors", None)
                if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                    return tuple(_norm_item(c) for c in rec_colors if str(c).strip())
                mana_cost = str(getattr(rec, "mana_cost", "") or "")
    else:
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(_norm_item(c) for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
        else:
            mana_cost = str(getattr(card, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def shared_log_event_with_defaults(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    use_callable_check: bool = False,
    revision_mode: str = "state",
    turn_sequence_fn: Callable[[Any], int] | None = None,
    turn_seq_arg: str = "state",
    validate_turn_seq: bool = False,
    active_player_fn: Callable[[Any], Any] | None = None,
    active_player_fallback_actor: bool = True,
    empty_actor_as_none: bool = False,
    default_phase: str = "",
    default_step: str = "",
) -> None:
    """Log an event via ``sink._log`` or append an ``Event`` instance to ``state.events``."""
    payload = dict(details)
    if use_callable_check:
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(actor, code, summary, payload)
            return
    elif hasattr(sink, "_log"):
        sink._log(actor, code, summary, payload)
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    from ..entity_models import Event

    next_id = len(events) + 1
    if revision_mode == "zero":
        revision = 0
    elif revision_mode == "next_id":
        revision = int(getattr(state, "revision", next_id) or next_id)
    else:
        revision = int(getattr(state, "revision", 0) or 0)

    if turn_sequence_fn is not None:
        turn_seq = turn_sequence_fn(sink if turn_seq_arg == "sink" else state)
    else:
        raw_seq = getattr(state, "turn_sequence", 0)
        if validate_turn_seq and (not isinstance(raw_seq, int) or isinstance(raw_seq, bool)):
            turn_seq = 0
        else:
            turn_seq = raw_seq

    if active_player_fn is not None:
        active_player = active_player_fn(sink)
    elif empty_actor_as_none:
        active_player = getattr(state, "active_player", None) or actor or None
    elif active_player_fallback_actor:
        active_player = getattr(state, "active_player", None) or actor
    else:
        active_player = getattr(state, "active_player", None)

    phase = str(getattr(state, "phase", default_phase) or default_phase)
    step = str(getattr(state, "step", default_step) or default_step)
    event_actor = (actor or None) if empty_actor_as_none else actor
    events.append(
        Event(
            event_id=next_id,
            revision=revision,
            turn_sequence=turn_seq,
            active_player=active_player,
            phase=phase,
            step=step,
            actor=event_actor,
            code=code,
            summary=summary,
            details=payload,
        )
    )


def shared_emit_typed_event(
    sink: Any,
    event_type: str,
    payload: dict[str, Any],
    *,
    actor_fallback: str = "system",
    use_sink_actor: bool = False,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    dict_fallback_kind: bool = False,
) -> None:
    """Emit ``(event_type, payload)`` via ``emit_event``/``record_event``, ``_log``, or ``state.events``."""
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        if use_sink_actor:
            actor = str(payload.get("controller") or getattr(sink, "actor", "") or "")
        else:
            actor = str(payload.get("controller") or payload.get("caster") or actor_fallback)
        try:
            log_fn(actor, event_type, event_type, dict(payload))
            return
        except Exception:
            pass
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..entity_models import Event

            if turn_sequence_fn is not None:
                turn_seq = int(payload.get("turn_sequence") or turn_sequence_fn(sink))
            else:
                turn_seq = int(payload.get("turn_sequence", 0) or 0)
            events.append(
                Event(
                    code=event_type,
                    summary=event_type,
                    details=dict(payload),
                    turn_sequence=turn_seq,
                )
            )
            return
        except Exception:
            pass
        if dict_fallback_kind:
            events.append({"kind": event_type, "type": event_type, "payload": payload})
        else:
            events.append({"code": event_type, "summary": event_type, "details": dict(payload)})


def shared_emit_coded_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    turn_sequence_fn: Callable[[Any], int],
    full_event: bool = False,
) -> None:
    """Emit ``(code, summary, details)`` via ``_log``, ``emit_event``/``record_event``, or ``Event``."""
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        actor = str(details.get("controller") or details.get("player") or "")
        try:
            log_fn(actor, code, summary, dict(details))
            return
        except Exception:
            pass
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(code, dict(details))
            return
        except TypeError:
            pass
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        if full_event:
            turn_seq = int(details.get("turn_sequence") or turn_sequence_fn(sink))
            actor = str(details.get("controller") or details.get("player") or "") or None
            from ..entity_models import Event

            events.append(
                Event(
                    event_id=len(events) + 1,
                    revision=int(getattr(state, "revision", 0) or 0),
                    turn_sequence=turn_seq,
                    active_player=getattr(state, "active_player", None),
                    phase=str(getattr(state, "phase", "") or ""),
                    step=str(getattr(state, "step", "") or ""),
                    actor=actor,
                    code=code,
                    summary=summary,
                    details=dict(details),
                )
            )
            return
        try:
            from ..entity_models import Event

            events.append(
                Event(
                    code=code,
                    summary=summary,
                    details=dict(details),
                    turn_sequence=turn_sequence_fn(sink),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": code, "summary": summary, "details": dict(details)})


def _parse_int_opt(val: Any, *, allow_float: bool = False) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int) or (allow_float and isinstance(val, float)):
        return int(val)
    if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
        return int(s)
    return None


def _iter_seq(val: Any) -> tuple[Any, ...]:
    return tuple(val) if isinstance(val, (list, tuple, set, frozenset)) else ()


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
            elif source == "char_eval_power":
                from ..characteristic_evaluation import effective_power
                v = _parse_int_opt(effective_power(obj, card, _maximum_layer=None), allow_float=allow_float)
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


def shared_card_colors_query(
    host_or_query: Any, card: Any, *,
    sources: tuple[str, ...] = ("ann", "card", "rec"), mode: str = "first",
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    db_attr: str = "card_db", skip_db_for_tokens: bool = False,
    case: str = "upper", return_type: str = "frozenset", allowed: Iterable[str] | None = None,
    check_added_colors: bool = False, check_color_override: bool = False,
    check_colors_json: bool = False, normalize_fn: Callable[[Any], str | None] | None = None,
) -> frozenset[str] | set[str]:
    """Collect normalized color symbols for ``card`` across configurable sources."""
    def _finish(items: Iterable[Any]) -> frozenset[str] | set[str]:
        out: set[str] = set()
        for item in items:
            norm = normalize_fn(item) if normalize_fn is not None else str(item).strip()
            if not norm:
                continue
            if normalize_fn is None:
                norm = norm.casefold() if case == "casefold" else norm.upper()
                if allowed is not None and norm not in allowed:
                    continue
            out.add(norm)
        return out if return_type == "set" else frozenset(out)

    if card is None:
        return set() if return_type == "set" else frozenset()
    ann = getattr(card, "annotations", None)
    if check_color_override and isinstance(ann, Mapping) and isinstance((ov := ann.get("color_override")), (list, tuple, set, frozenset)):
        return _finish(ov)
    collected: list[Any] = []
    for src in sources:
        vals: list[Any] | None = None
        if src == "eff" and callable(fn := getattr(host_or_query, "_effective_card_data", None)):
            try:
                data = fn(card)
                if isinstance(data, Mapping) and isinstance(data.get("colors"), (list, tuple, set, frozenset)):
                    vals = list(data["colors"])
            except Exception:
                pass
        elif src == "chars" and isinstance((ch := getattr(card, "characteristics", None)), Mapping) and isinstance(ch.get("colors"), (list, tuple, set, frozenset)):
            vals = list(ch["colors"])
        elif src == "ann" and isinstance(ann, Mapping):
            if isinstance(ann.get("colors"), (list, tuple, set, frozenset)):
                vals = list(ann["colors"]) + (list(ann["added_colors"]) if check_added_colors and isinstance(ann.get("added_colors"), (list, tuple, set, frozenset)) else [])
            elif check_added_colors and isinstance(ann.get("added_colors"), (list, tuple, set, frozenset)):
                collected.extend(ann["added_colors"])
        elif src == "card" and isinstance(getattr(card, "colors", None), (list, tuple, set, frozenset)):
            vals = list(card.colors)
        elif src == "rec" and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
            if isinstance(getattr(rec, "colors", None), (list, tuple, set, frozenset)):
                vals = list(rec.colors)
            elif check_colors_json and isinstance((rj := getattr(rec, "colors_json", None)), str) and rj:
                try:
                    parsed = json.loads(rj)
                    vals = parsed if isinstance(parsed, list) else None
                except Exception:
                    pass
        elif src == "db" and not (skip_db_for_tokens and getattr(card, "is_token", False)):
            db = getattr(host_or_query, db_attr, None)
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            if db is not None and name and hasattr(db, "lookup"):
                try:
                    rec = db.lookup(str(name))
                    if rec is not None and isinstance(getattr(rec, "colors", None), (list, tuple, set, frozenset)):
                        vals = list(rec.colors)
                except Exception:
                    pass
        if vals is not None:
            if mode == "first":
                if vals or src != "card":
                    return _finish(vals)
            else:
                collected.extend(vals)
    return _finish(collected) if collected else (set() if return_type == "set" else frozenset())


def shared_card_keywords_query(
    host_or_query: Any, card: Any, *,
    sources: tuple[str, ...] = ("card", "ann", "rec"),
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    card_attrs: tuple[str, ...] = ("keywords",), ann_keys: tuple[str, ...] = ("keywords",),
    ann_mapping_keys: bool = False, ann_copy_overrides: bool = False,
    flag_keys: tuple[str, ...] = (), flag_strict_true: bool = True,
    case: str = "lower", return_type: str = "frozenset",
) -> frozenset[str] | set[str] | tuple[str, ...]:
    """Collect normalized keywords for ``card`` across configurable sources."""
    norm = (lambda v: str(v).strip().casefold()) if case == "casefold" else (lambda v: str(v).strip().lower())
    finish = (tuple if return_type == "tuple" else (set if return_type == "set" else frozenset))
    if card is None:
        return finish(())
    out: list[str] = []
    ann = getattr(card, "annotations", None)
    for src in sources:
        if src == "eff" and callable(fn := getattr(host_or_query, "_effective_card_data", None)):
            try:
                data = fn(card)
                kws = data.get("keywords") if isinstance(data, Mapping) else None
                if isinstance(kws, (list, tuple, set, frozenset)):
                    vals = [norm(k) for k in kws if k]
                    if ann_copy_overrides:
                        return finish(vals)
                    out.extend(vals)
            except Exception:
                pass
        elif src == "card":
            for attr in card_attrs:
                raw = getattr(card, attr, None)
                if raw is not None and not isinstance(raw, (str, bytes)):
                    out.extend(norm(k) for k in raw if k)
        elif src == "ann" and isinstance(ann, Mapping):
            if ann_copy_overrides and isinstance((ov := ann.get("copy_overrides")), Mapping) and "keywords" in ov:
                return finish(norm(k) for k in (ov.get("keywords") or ()) if k)
            for key in ann_keys:
                vals = ann.get(key)
                if isinstance(vals, Iterable) and not isinstance(vals, (str, bytes, Mapping)):
                    out.extend(norm(k) for k in vals if k)
                elif ann_mapping_keys and isinstance(vals, Mapping):
                    out.extend(norm(k) for k in vals.keys() if k)
            out.extend(f for f in flag_keys if ((ann.get(f) is True) if flag_strict_true else bool(ann.get(f))))
        elif src == "rec" and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
            rk = getattr(rec, "keywords", None)
            if rk is not None and not isinstance(rk, (str, bytes)):
                out.extend(norm(k) for k in rk if k)
        elif src == "public_query" and callable(fn := getattr(host_or_query, "_public_object_query_result", None)):
            try:
                row = fn(card, _maximum_layer=None)
                out.extend(norm(k) for k in _iter_seq(getattr(row, "keywords", None) or getattr(row, "effective_keywords", None)) if k)
            except Exception:
                pass
    return finish(out)


def shared_card_has_keyword(
    host_or_query: Any, card: Any, keyword: str, *,
    sources: tuple[str, ...] = ("card", "ann", "rec"),
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    card_attrs: tuple[str, ...] = ("keywords",), ann_keys: tuple[str, ...] = ("keywords",),
    ann_bool_flags: tuple[str, ...] = (), check_ann_self_flag: bool = False,
    check_ann_has_flag: bool = False, flag_strict_true: bool = True,
    allow_str_ann_kw: bool = False, case: str = "lower",
) -> bool:
    """Return True if ``card`` has ``keyword`` in any configured source."""
    if card is None:
        return False
    norm = (lambda s: str(s).strip().casefold()) if case == "casefold" else (lambda s: str(s).strip().lower())
    target = norm(keyword)
    if not target:
        return False
    ann = getattr(card, "annotations", None)
    for src in sources:
        if src == "chars_of" and host_or_query is not None and callable(fn := getattr(host_or_query, "characteristics_of", None)):
            try:
                if any(norm(k) == target for k in (getattr(fn(card), "keywords", ()) or ())):
                    return True
            except Exception:
                pass
        elif src == "eff" and host_or_query is not None and callable(fn := getattr(host_or_query, "_effective_card_data", None)):
            try:
                if any(norm(k) == target for k in (fn(card).get("keywords") or ())):
                    return True
            except Exception:
                pass
        elif src == "card":
            if any(any(norm(k) == target for k in _iter_seq(getattr(card, a, None))) for a in card_attrs):
                return True
        elif src == "ann" and isinstance(ann, Mapping):
            is_true = (lambda k: ann.get(k) is True) if flag_strict_true else (lambda k: bool(ann.get(k)))
            if any(is_true(f) for f in ann_bool_flags) or (check_ann_self_flag and is_true(target)) or (check_ann_has_flag and ann.get(f"has_{target}") is True):
                return True
            for key in ann_keys:
                vals = ann.get(key)
                if (allow_str_ann_kw and isinstance(vals, str) and norm(vals) == target) or any(norm(k) == target for k in _iter_seq(vals)):
                    return True
        elif src == "rec" and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
            if any(norm(k) == target for k in _iter_seq(getattr(rec, "keywords", None))):
                return True
    return False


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


def shared_battlefield_creature_refs_query(
    host_or_query: Any, *, is_creature_fn: Callable[[Any, Any], bool],
    controller_seat: str | None = None, controller_mode: str = "all",
    allowed_controllers: Iterable[str] | None = None, iterate_player_zones: bool = False,
    check_phased_out: bool = False, require_in_game_opponent: bool = False,
    exclude_ref: str | None = None, sorted_refs: bool = True, dedup: bool = False,
    return_cards: bool = False,
) -> tuple[str, ...] | list[Any]:
    """Query battlefield creatures with configurable filtering, deduplication, and ordering."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    allowed_set = set(allowed_controllers) if allowed_controllers is not None else None
    card_iter = [cards[oid] for p in players.values() for oid in p.zones.get("battlefield", ()) if oid in cards] if iterate_player_zones else [c for c in cards.values() if getattr(c, "zone", None) == "battlefield"]
    results: list[Any] = []
    seen: set[str] = set()
    for card in card_iter:
        if check_phased_out and getattr(card, "phased_out", False):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or (exclude_ref and ref == exclude_ref):
            continue
        ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
        if (controller_mode == "match" and ctrl != controller_seat) or (controller_mode == "in_set" and (allowed_set is None or ctrl not in allowed_set)):
            continue
        if controller_mode == "opponent" and (not ctrl or ctrl == controller_seat or (require_in_game_opponent and not bool(getattr(players.get(ctrl), "in_game", False)))):
            continue
        if not is_creature_fn(host_or_query, card) or (dedup and ref in seen):
            continue
        seen.add(ref)
        results.append(card if return_cards else ref)
    if return_cards:
        if sorted_refs:
            results.sort(key=lambda c: str(c.ref))
        return results
    return tuple(sorted(results)) if sorted_refs else tuple(results)
