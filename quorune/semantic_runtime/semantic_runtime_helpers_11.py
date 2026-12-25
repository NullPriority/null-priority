"""Shared action, damage, mana, library, and event helpers (Wave 20).

Extracted from ``quorune/semantic_runtime/`` modules to consolidate repeated
permanent damage, top-library lookup, generic mana spend,
player damage, life gain, counter mutation, deterministic shuffle, source
identity, event logging, X-value extraction, and direct owner-zone movement
helpers while preserving exact CR semantics, error messages, ordering, and
return types.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable, Mapping, Sequence
from types import SimpleNamespace
from typing import Any


def _reduce_permanent_counter(
    card: Any,
    amount: int,
    key: str,
    *,
    check_attr: bool = False,
    create_dict: bool = False,
    check_annotations: bool = False,
) -> tuple[int, int, int] | None:
    """Reduce ``key`` (loyalty/defense) on ``card`` by ``amount``.

    Returns ``(before, after, removed)`` when storage exists, else ``None``.
    """
    if check_attr and hasattr(card, key) and isinstance(getattr(card, key, None), int):
        before = int(getattr(card, key))
        after = max(0, before - amount)
        setattr(card, key, after)
        return before, after, min(before, amount)
    counters = getattr(card, "counters", None)
    if create_dict and not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    if isinstance(counters, dict) and (not check_annotations or key in counters):
        before = int(counters.get(key, 0) or 0)
        after = max(0, before - amount)
        counters[key] = after
        return before, after, min(before, amount)
    if check_annotations:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict) and key in ann:
            before = int(ann.get(key, 0) or 0)
            after = max(0, before - amount)
            ann[key] = after
            return before, after, min(before, amount)
    return None


def shared_apply_damage_to_permanent(
    card: Any,
    amount: int,
    types: Sequence[str] | set[str] | frozenset[str],
    *,
    has_deathtouch: bool = False,
    check_attr: bool = False,
    create_dict: bool = False,
    result_mode: str = "after",
    stop_after_planeswalker: bool = False,
) -> dict[str, int] | None:
    """Apply noncombat damage to a creature, planeswalker, and/or battle."""
    if result_mode == "none":
        if amount <= 0:
            return None
        if stop_after_planeswalker and "planeswalker" in types:
            if _reduce_permanent_counter(card, amount, "loyalty") is not None:
                return None
        if hasattr(card, "marked_damage"):
            cur = getattr(card, "marked_damage", 0)
            card.marked_damage = (cur if isinstance(cur, int) else 0) + amount
        return None
    results: dict[str, int] = {}
    if amount <= 0 or card is None:
        return results
    if "creature" in types and (result_mode == "removed" or hasattr(card, "marked_damage")):
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        if has_deathtouch:
            card.deathtouch_damage = True
        results["marked_damage"] = amount if result_mode == "removed" else int(card.marked_damage)
    for ptype, ckey in (("planeswalker", "loyalty"), ("battle", "defense")):
        if ptype not in types:
            continue
        reduced = _reduce_permanent_counter(
            card,
            amount,
            ckey,
            check_attr=check_attr,
            create_dict=create_dict,
        )
        if reduced is not None:
            _, after, removed = reduced
            out_key = f"{ckey}_removed" if result_mode == "removed" else ckey
            results[out_key] = removed if result_mode == "removed" else after
    return results


def shared_deal_damage_to_permanent_record(
    card: Any,
    amount: int,
    types: Sequence[str] | set[str] | frozenset[str],
    *,
    record_mode: str = "summary",
) -> dict[str, Any]:
    """Deal ``amount`` damage to a permanent and return a structured record."""
    if record_mode == "kind":
        ref = str(getattr(card, "ref", ""))
        if amount <= 0:
            return {"ref": ref, "amount": 0, "kind": "none"}
        if "planeswalker" in types:
            reduced = _reduce_permanent_counter(card, amount, "loyalty", check_annotations=True)
            if reduced is not None:
                before, after, _ = reduced
                return {
                    "ref": ref,
                    "amount": amount,
                    "kind": "planeswalker_loyalty",
                    "loyalty_before": before,
                    "loyalty_after": after,
                }
        before_dmg = int(getattr(card, "marked_damage", 0) or 0)
        card.marked_damage = before_dmg + amount
        return {
            "ref": ref,
            "amount": amount,
            "kind": "marked_damage",
            "marked_damage_before": before_dmg,
            "marked_damage_after": card.marked_damage,
        }
    ref = str(getattr(card, "ref", getattr(card, "object_id", "")))
    record: dict[str, Any] = {"ref": ref, "damage": amount}
    if "creature" in types:
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        record["marked_damage"] = card.marked_damage
    for ptype, ckey in (("planeswalker", "loyalty"), ("battle", "defense")):
        if ptype not in types:
            continue
        reduced = _reduce_permanent_counter(card, amount, ckey, create_dict=True)
        if reduced is not None:
            before, after, _ = reduced
            record[f"{ckey}_before"] = before
            record[f"{ckey}_after"] = after
    return record


def shared_top_library_cards(
    state: Any,
    seat: str,
    count: int,
    *,
    card_lookup: Callable[[Any, str], Any] | None = None,
    require_library_zone: bool = False,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``seat``'s library (top-first)."""
    if count <= 0:
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or ()
    if not library:
        return ()
    cards = getattr(state, "cards", None) or {}
    out: list[Any] = []
    for oid in reversed(library[-count:]):
        card = card_lookup(state, str(oid)) if card_lookup is not None else cards.get(oid)
        if card is None and card_lookup is None:
            card = cards.get(str(oid))
        if card is None:
            continue
        if require_library_zone and getattr(card, "zone", None) != "library":
            continue
        out.append(card)
    return tuple(out)


def shared_top_library_refs(
    state: Any,
    seat: str,
    count: int,
    *,
    card_lookup: Callable[[Any, str], Any] | None = None,
    ref_getter: Callable[[Any], str] | None = None,
    require_library_zone: bool = False,
) -> tuple[str, ...]:
    """Return refs for up to ``count`` cards from the top of ``seat``'s library."""
    top_cards = shared_top_library_cards(
        state,
        seat,
        count,
        card_lookup=card_lookup,
        require_library_zone=require_library_zone,
    )
    refs: list[str] = []
    for card in top_cards:
        ref = ref_getter(card) if ref_getter is not None else str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def shared_spend_generic_mana(
    pstate: Any,
    amount: int,
    *,
    total_fn: Callable[[Any], int],
    key_order: Sequence[str] | None = None,
    strict_int: bool = False,
    return_mode: str = "bool",
) -> str | bool | None:
    """Spend ``amount`` generic mana from ``pstate.mana_pool``."""
    if amount <= 0:
        return "" if return_mode == "keys" else True
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict) or total_fn(pstate) < amount:
        return None if return_mode == "keys" else False
    if key_order is not None:
        ordered_keys = list(key_order) + [
            str(k) for k in sorted(pool.keys()) if k not in key_order
        ]
    else:
        ordered_keys = ["C"] + [k for k in pool.keys() if k != "C"]
    remaining = amount
    spent_keys: list[str] = []
    for key in ordered_keys:
        if remaining <= 0:
            break
        raw = pool.get(key, 0)
        if strict_int:
            if not isinstance(raw, int) or isinstance(raw, bool) or raw <= 0:
                continue
            avail = raw
        else:
            avail = int(raw or 0)
            if avail <= 0:
                continue
        take = min(avail, remaining)
        pool[key] = avail - take
        remaining -= take
        spent_keys.append(key)
    if return_mode == "keys":
        return ",".join(spent_keys) if remaining == 0 else None
    return remaining == 0


def shared_deal_damage_to_player(
    pstate: Any,
    amount: int,
    *,
    check_prevention: bool = False,
    strict_int_life: bool = False,
    return_mode: str = "int",
) -> int | bool:
    """Apply ``amount`` damage directly to ``pstate.life``."""
    if pstate is None or amount <= 0:
        return 0 if return_mode == "int" else False
    if check_prevention:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            if stats.get("damage_prevention_all") or stats.get("cant_lose_life"):
                return 0 if return_mode == "int" else False
    if strict_int_life:
        cur_life = getattr(pstate, "life", 0)
        if isinstance(cur_life, int) and not isinstance(cur_life, bool):
            pstate.life = cur_life - amount
    else:
        life_before = int(getattr(pstate, "life", 0) or 0)
        pstate.life = life_before - amount
    return amount if return_mode == "int" else True


def shared_gain_life(
    sink: Any,
    player_id: str,
    amount: int,
    *,
    reason: str = "",
    emit_fn: Callable[..., Any] | None = None,
    state: Any | None = None,
    require_in_game: bool = False,
) -> int:
    """Gain ``amount`` life for ``player_id`` via ``sink.gain_life`` or state."""
    if amount <= 0:
        return 0
    if state is None:
        gain = getattr(sink, "gain_life", None)
        if callable(gain):
            try:
                gain(player_id, amount, reason=reason)
                return amount
            except TypeError:
                pass
        state = getattr(sink, "state", None)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return 0
    if require_in_game and not bool(getattr(pstate, "in_game", True)):
        return 0
    current = int(getattr(pstate, "life", 0) or 0)
    pstate.life = current + amount
    if emit_fn is not None:
        emit_fn(
            sink,
            "life.gain",
            f"{player_id} gained {amount} life.",
            {"player": player_id, "amount": amount, "life": pstate.life, "reason": reason},
            importance=1,
            changed_players=[player_id],
        )
    return amount


def shared_add_counters(
    card: Any,
    amount: int,
    *,
    counter_name: str = "+1/+1",
    return_current_on_nonpositive: bool = False,
    copy_mapping: bool = False,
) -> int:
    """Add ``amount`` ``counter_name`` counters to ``card`` and return the new total."""
    if amount <= 0:
        if return_current_on_nonpositive:
            return int((getattr(card, "counters", None) or {}).get(counter_name, 0))
        return 0
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        new_total = int(counters.get(counter_name, 0) or 0) + amount
        counters[counter_name] = new_total
        return new_total
    new_counters = dict(counters) if (copy_mapping and isinstance(counters, Mapping)) else {}
    new_total = int(new_counters.get(counter_name, 0) or 0) + amount
    new_counters[counter_name] = new_total
    card.counters = new_counters
    return new_total


def shared_deterministic_shuffle(
    items: list[str],
    *,
    material: str | None = None,
    seed_str: str | None = None,
    in_place: bool = False,
) -> list[str] | None:
    """Deterministically shuffle ``items`` using SHA-256 material or a seed string."""
    if len(items) <= 1:
        return None if in_place else list(items)
    if material is not None:
        digest = hashlib.sha256(material.encode("utf-8")).digest()
        rng = random.Random(int.from_bytes(digest[:8], "big"))
    else:
        rng = random.Random(seed_str or "")
    if in_place:
        rng.shuffle(items)
        return None
    out = list(items)
    rng.shuffle(out)
    return out


def shared_source_identity_for_item(
    host: Any,
    item: Any,
    *,
    scan_by_ref: bool = False,
    context_ref_key: str = "source_ref",
    require_label: str | None = None,
) -> tuple[str, str, str]:
    """Resolve ``(object_id, logical_object_id, card_ref)`` for a stack item."""
    ctx = getattr(item, "context", None)
    ctx_map = ctx if isinstance(ctx, Mapping) else {}
    source_oid = getattr(item, "source_object_id", None)
    if scan_by_ref:
        source_oid = source_oid or getattr(item, "card_object_id", None)
        if type(source_oid) is not str or not source_oid:
            source_ref = ctx_map.get("source")
            if isinstance(source_ref, str) and source_ref:
                found = next((c for c in host.state.cards.values() if c.ref == source_ref), None)
                if found is not None:
                    source_oid = found.object_id
        if require_label and (type(source_oid) is not str or not source_oid):
            raise ValueError(f"{require_label} requires source object identity")
    else:
        source_oid = str(source_oid or "")
    card = host.state.cards.get(source_oid) if source_oid else None
    if scan_by_ref:
        logical = (
            getattr(item, "source_logical_object_id", None)
            or ctx_map.get("source_logical_object_id")
            or (card.logical_object_id if card is not None else None)
        )
        ref = card.ref if card is not None else (ctx_map.get("source") or source_oid)
        if require_label and (type(logical) is not str or not logical):
            raise ValueError(f"{require_label} requires source logical identity")
        return source_oid, logical, str(ref)
    source_logical = str(ctx_map.get("source_logical_object_id") or "")
    source_ref = str(ctx_map.get(context_ref_key) or "")
    if card is not None:
        if not source_logical:
            source_logical = str(card.logical_object_id or "")
        if not source_ref:
            source_ref = str(card.ref or "")
    return source_oid, source_logical, source_ref


def shared_emit_log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    importance: int | None = None,
    as_namespace: bool = False,
) -> None:
    """Emit an event via ``sink._log`` or append to ``sink.state.events``."""
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        if importance is not None:
            log_fn(actor, code, summary, dict(details), importance=importance)
        else:
            log_fn(actor, code, summary, dict(details))
        return
    events = getattr(getattr(sink, "state", None), "events", None)
    if isinstance(events, list):
        if as_namespace:
            events.append(
                SimpleNamespace(
                    actor=actor,
                    code=code,
                    summary=summary,
                    details=dict(details),
                )
            )
        else:
            events.append({"event": code, "actor": actor, **details})


def shared_extract_x_value(
    item: Any,
    effect: Mapping[str, Any] | None = None,
    *,
    effect_keys: Sequence[str] = ("x_value", "x"),
    context_keys: Sequence[str] = ("x_value", "x"),
    item_attrs: Sequence[str] = (),
    context_first: bool = False,
    strict_int: bool = False,
    coerce_fn: Callable[[Any, int], int] | None = None,
    error_label: str | None = None,
) -> int:
    """Extract a nonnegative integer X value from a stack item and/or effect."""
    ctx = getattr(item, "context", None)
    ctx_map = ctx if isinstance(ctx, Mapping) else None
    eff_map = effect if isinstance(effect, Mapping) else None
    candidates: list[Any] = []

    def _collect_mapping(mapping: Mapping[str, Any] | None, keys: Sequence[str]) -> None:
        if mapping is None:
            return
        for key in keys:
            if key in mapping and mapping.get(key) is not None:
                candidates.append(mapping.get(key))

    if context_first:
        _collect_mapping(ctx_map, context_keys)
        for attr in item_attrs:
            val = getattr(item, attr, None)
            if val is not None:
                candidates.append(val)
        _collect_mapping(eff_map, effect_keys)
    else:
        _collect_mapping(eff_map, effect_keys)
        _collect_mapping(ctx_map, context_keys)
        for attr in item_attrs:
            val = getattr(item, attr, None)
            if val is not None:
                candidates.append(val)
    if coerce_fn is not None:
        return coerce_fn(candidates[0], 0) if candidates else 0
    if error_label is not None:
        if not candidates:
            return 0
        raw = candidates[0]
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"{error_label} requires an integer X value, got {raw!r}")
        if raw < 0:
            raise ValueError(f"{error_label} requires nonnegative X, got {raw}")
        return raw
    if strict_int:
        for val in candidates:
            if type(val) is int and val >= 0:
                return val
    return 0


def shared_move_card_to_owner_zone(
    state: Any,
    card: Any,
    zone_name: str,
    *,
    remove_from_all_zones_fn: Callable[[Any, str], Any],
    owner_fn: Callable[[Any], str],
    player_state_fn: Callable[[Any, str], Any],
    token_fn: Callable[[Any], str],
    append_fn: Callable[[Any, str, str, bool], Any] | None = None,
    ensure_zone_list_fn: Callable[[Any, str], list[str]] | None = None,
    ref_fn: Callable[[Any], str] | None = None,
    destination_seat: str = "",
    at_bottom: bool = False,
    reset_permanent_state: bool = False,
) -> str:
    """Move ``card`` directly to its owner's ``zone_name`` on ``state``."""
    if state is None or card is None:
        return ""
    oid = token_fn(card)
    ref = ref_fn(card) if ref_fn is not None else ""
    if not oid and not reset_permanent_state:
        return ""
    if oid:
        remove_from_all_zones_fn(state, oid)
    if ref and ref != oid:
        remove_from_all_zones_fn(state, ref)
    owner = owner_fn(card) or destination_seat
    owner_pstate = player_state_fn(state, owner)
    if owner_pstate is not None:
        token = oid or ref
        if append_fn is not None:
            append_fn(owner_pstate, zone_name, oid, at_bottom)
        elif ensure_zone_list_fn is not None and token:
            zlist = ensure_zone_list_fn(owner_pstate, zone_name)
            if token not in zlist:
                zlist.append(token)
    if not reset_permanent_state or hasattr(card, "zone"):
        card.zone = zone_name
    if reset_permanent_state:
        if owner and hasattr(card, "controller"):
            card.controller = owner
        if hasattr(card, "tapped"):
            card.tapped = False
        if hasattr(card, "marked_damage"):
            card.marked_damage = 0
        if hasattr(card, "phased_out"):
            card.phased_out = False
    return ref or oid
