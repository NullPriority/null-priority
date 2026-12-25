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


def shared_apply_noncombat_damage_to_permanent(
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


def shared_resolve_item_source_identity(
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


def shared_log_or_append_state_event(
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
    clamp_negative: bool = False,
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
            if type(val) is int and (clamp_negative or val >= 0):
                return max(0, val) if clamp_negative else val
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


def shared_parse_int(
    value: Any,
    *,
    default: int | None = None,
    allow_float: bool = False,
    coerce_str: bool = False,
    digit_check_only: bool = False,
) -> int | None:
    """Parse ``value`` as an ``int`` (rejecting ``bool``), returning ``default`` on failure."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if allow_float and isinstance(value, float):
        return int(value)
    if coerce_str or isinstance(value, str):
        text = (str(value) if coerce_str else value).strip()
        if not text:
            return default
        if digit_check_only:
            return int(text) if text.lstrip("-").isdigit() else default
        try:
            return int(text)
        except ValueError:
            return default
    return default


def shared_counter_toughness_delta(card: Any) -> int:
    """Return net toughness delta from ``+1/+1`` and ``-1/-1`` counters on ``card``."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    plus = shared_parse_int(counters.get("+1/+1", 0), coerce_str=True) or 0
    minus = shared_parse_int(counters.get("-1/-1", 0), coerce_str=True) or 0
    return plus - minus


def shared_is_tapped(card: Any) -> bool:
    """Return True if ``card`` is tapped via attribute or ``annotations``."""
    if card is None:
        return False
    if bool(getattr(card, "tapped", False)):
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("tapped", False))


def shared_is_token_card(card: Any) -> bool:
    """Return True if ``card`` is a token via attribute, definition, or ``annotations``."""
    if bool(getattr(card, "is_token", False)):
        return True
    if getattr(card, "token_definition", None) is not None:
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("is_token", False))


def shared_card_ref_of(card: Any, fallback_idx: int = 0) -> str:
    """Return the first truthy identifier on ``card``, else ``card-{fallback_idx}``."""
    for attr in ("ref", "object_id", "id", "logical_object_id"):
        val = getattr(card, attr, None)
        if val:
            return str(val)
    return f"card-{fallback_idx}"


def shared_card_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    """Return ``host_or_query._effective_card_data(card)`` mapping or ``{}``."""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                return data
        except Exception:
            pass
    return {}


def shared_ensure_card_annotations(card: Any) -> dict[str, Any]:
    """Ensure ``card.annotations`` is a mutable dict and return it."""
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(card, "annotations", ann)
    return ann


def shared_ensure_counters(card: Any) -> dict[str, int]:
    """Ensure ``card.counters`` is a mutable dict and return it."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        card.counters = counters
    return counters


def shared_player_is_in_game(state: Any, seat: str) -> bool:
    """Return True if ``seat`` exists on ``state.players`` and is still in the game."""
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return bool(getattr(pstate, "in_game", True))


def shared_other_seats_in_order(
    active_seat_order: Sequence[str],
    controller: str,
) -> tuple[str, ...]:
    """Return active seats other than ``controller`` in turn order."""
    return tuple(seat for seat in active_seat_order if seat and seat != controller)


def shared_is_historic_type_line(
    type_line: str | None,
    *,
    type_parts_fn: Callable[[str], Any] | None = None,
    casefold: bool = True,
    require_strip: bool = False,
) -> bool:
    """Return True iff ``type_line`` is historic (CR 700.6: artifact, legendary, or Saga)."""
    if require_strip:
        if not isinstance(type_line, str) or not type_line.strip():
            return False
    elif not type_line:
        return False
    if type_parts_fn is None:
        from ..characteristic_evaluation import type_parts

        type_parts_fn = type_parts
    card_types, subtypes, supertypes = type_parts_fn(str(type_line))
    if casefold:
        return (
            "artifact" in {v.casefold() for v in card_types}
            or "legendary" in {v.casefold() for v in supertypes}
            or "saga" in {v.casefold() for v in subtypes}
        )
    return "artifact" in card_types or "legendary" in supertypes or "saga" in subtypes


def shared_find_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    *,
    error_cls: type[Exception],
    error_message: str | None = None,
    top_only: bool = False,
    require_currently_resolving: bool = True,
    allowed_kinds: frozenset[str] | None = None,
    per_field_errors: bool = False,
) -> Any:
    """Find and validate a resolving stack item on ``sink.state.stack``."""
    stack = sink.state.stack
    if top_only:
        item = stack[-1] if stack else None
        if (
            item is None
            or item.ref != stack_ref
            or item.controller != actor
            or (allowed_kinds is not None and item.kind not in allowed_kinds)
            or (
                require_currently_resolving
                and item.context.get("currently_resolving") is not True
            )
        ):
            raise error_cls(error_message or f"Expected resolving stack item {stack_ref!r}")
        return item
    for item in reversed(stack):
        if item.ref == stack_ref:
            if per_field_errors:
                if item.controller != actor:
                    raise error_cls("Stack item controller does not match actor")
                if allowed_kinds is not None and item.kind not in allowed_kinds:
                    raise error_cls(f"Unexpected stack item kind {item.kind!r}")
                return item
            if item.controller != actor or (
                require_currently_resolving
                and item.context.get("currently_resolving") is not True
            ):
                raise error_cls(error_message or f"Expected resolving stack item {stack_ref!r}")
            return item
    raise error_cls(
        error_message
        or (
            f"Resolving stack item {stack_ref!r} not found"
            if per_field_errors
            else f"Expected resolving stack item {stack_ref!r}"
        )
    )


def shared_deduct_generic_mana_pool(
    pool: dict[str, Any],
    amount: int,
    *,
    payment_order: Sequence[str] = ("C",),
    strict_type_int: bool = False,
    coerce_int: bool = False,
    allow_shortfall: bool = False,
    rollback_on_shortfall: bool = False,
    error_cls: type[Exception] | None = None,
    insufficient_message: str | None = None,
    settle_message: str | None = None,
) -> dict[str, int]:
    """Deterministically deduct ``amount`` generic mana from ``pool``."""
    if amount <= 0:
        return {}
    if not allow_shortfall and not rollback_on_shortfall:
        if strict_type_int:
            available = sum(v for v in pool.values() if type(v) is int and v > 0)
        else:
            available = sum(
                v for v in pool.values() if isinstance(v, int) and not isinstance(v, bool) and v > 0
            )
        if available < amount:
            raise (error_cls or ValueError)(
                insufficient_message or f"Insufficient mana to pay {{{amount}}} (have {available})"
            )
    ordered_keys = [k for k in payment_order if (not rollback_on_shortfall or k in pool)] + sorted(
        k for k in pool if k not in payment_order
    )
    remaining = amount
    spent: dict[str, int] = {}
    for key in ordered_keys:
        if remaining <= 0:
            break
        raw = pool.get(key, 0)
        if coerce_int:
            try:
                have = int(raw)
            except (TypeError, ValueError):
                have = 0
        elif strict_type_int:
            have = raw if type(raw) is int else 0
        elif isinstance(raw, int) and not isinstance(raw, bool):
            have = raw
        else:
            have = 0
        if have <= 0:
            continue
        take = min(have, remaining)
        pool[key] = have - take
        spent[key] = spent.get(key, 0) + take
        remaining -= take
    if remaining > 0:
        if rollback_on_shortfall:
            for sym, taken in spent.items():
                pool[sym] = int(pool.get(sym, 0)) + taken
            raise (error_cls or ValueError)(
                insufficient_message or f"Insufficient mana to pay {{{amount}}}"
            )
        if not allow_shortfall:
            raise (error_cls or ValueError)(
                settle_message or f"Failed to settle generic mana cost {{{amount}}}"
            )
    return spent


def _first_target_ref_from_mapping(
    mapping: Mapping[str, Any],
    keys: Sequence[str],
    *,
    inspect_target_mapping: bool = True,
) -> str:
    for key in keys:
        raw = mapping.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = mapping.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if inspect_target_mapping and isinstance(first, Mapping):
            for key in ("ref", "target_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    return ""


def shared_resolve_target_ref(
    effect: Mapping[str, Any],
    item: Any,
    *,
    keys: Sequence[str],
    inspect_ctx_target_mapping: bool = True,
) -> str:
    """Resolve the first non-empty target reference from ``effect`` or ``item.context``."""
    found = _first_target_ref_from_mapping(effect, keys, inspect_target_mapping=True)
    if found:
        return found
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        return _first_target_ref_from_mapping(
            context,
            keys,
            inspect_target_mapping=inspect_ctx_target_mapping,
        )
    return ""


def shared_extract_target_ref_from_item(
    item: Any,
    *,
    mapping_keys: Sequence[str] = ("ref", "id", "object_id"),
    missing_message: str,
    empty_message: str,
) -> str:
    """Extract and validate the first target reference from ``item.targets``."""
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError(missing_message)
    raw = targets[0]
    if isinstance(raw, Mapping):
        val = ""
        for key in mapping_keys:
            cand = raw.get(key)
            if cand:
                val = str(cand).strip()
                break
    else:
        val = str(raw).strip()
    if not val:
        raise ValueError(empty_message)
    return val


def shared_apply_eot_pt_mod(
    card: Any,
    *,
    power_delta: int,
    toughness_delta: int,
    source_ref: str,
    turn_sequence: int,
    mods_key: str = "temporary_modifiers",
    source_tag: str | None = None,
    update_pt_totals: bool = False,
) -> dict[str, Any]:
    """Append an until-end-of-turn P/T modifier entry to ``card.annotations``."""
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        setattr(card, "annotations", anns)
    if update_pt_totals:
        anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
        anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta
    mods = anns.get(mods_key)
    if not isinstance(mods, list):
        mods = []
        anns[mods_key] = mods
    entry: dict[str, Any] = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "duration": "until_end_of_turn",
        "source_ref": source_ref,
        "turn_sequence": int(turn_sequence),
    }
    if source_tag is not None:
        entry["source_tag"] = source_tag
    mods.append(entry)
    return entry


def shared_move_card_safely(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
    token_check_fn: Callable[[Any], bool] | None = None,
    non_battlefield_to_owner: bool = False,
) -> Any:
    """Move ``card`` via ZTO/``sink.move_card`` with minimal stub-state fallback."""
    if destination == "exile" and exiling_controller is not None:
        zto = getattr(sink, "_zone_transition_owner", None)
        if zto is not None and callable(getattr(zto, "move_card", None)):
            return zto.move_card(
                card.object_id,
                destination,
                controller=controller,
                exiling_controller=exiling_controller,
                reason=reason,
            )
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        kwargs: dict[str, Any] = {"reason": reason}
        if controller is not None:
            kwargs["controller"] = controller
        return move_fn(card.object_id, destination, **kwargs)
    state = getattr(sink, "state", None)
    if state is not None:
        old_ctrl = getattr(card, "controller", None) or getattr(card, "owner", None)
        old_zone = getattr(card, "zone", None)
        if old_ctrl in state.players and old_zone in state.players[old_ctrl].zones:
            zlist = state.players[old_ctrl].zones[old_zone]
            if card.object_id in zlist:
                zlist.remove(card.object_id)
        new_ctrl = controller if controller is not None else getattr(card, "owner", old_ctrl)
        if non_battlefield_to_owner:
            target_player = new_ctrl if destination == "battlefield" else getattr(card, "owner", new_ctrl)
            if destination == "battlefield":
                card.controller = new_ctrl
            card.zone = destination
            state.players[target_player].zones.setdefault(destination, []).append(card.object_id)
        else:
            if new_ctrl in state.players and destination in state.players[new_ctrl].zones:
                if not (destination == "hand" and token_check_fn is not None and token_check_fn(card)):
                    state.players[new_ctrl].zones[destination].append(card.object_id)
            card.zone = destination
            if destination == "battlefield":
                card.controller = new_ctrl
    return card


def shared_draw_cards_for_player(
    sink: Any,
    state: Any,
    seat: str,
    count: int,
    *,
    reason: str | None = None,
    return_refs: bool = False,
    set_controller: bool = False,
    dedup_hand: bool = False,
) -> int | list[str]:
    """Draw ``count`` cards for ``seat`` via ``sink.draw_cards`` or library fallback."""
    if count <= 0:
        return [] if return_refs else 0
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        if reason is not None:
            try:
                result = draw_fn(seat, count, reason=reason)
            except TypeError:
                result = draw_fn(seat, count)
            if isinstance(result, int):
                return result
            if isinstance(result, (list, tuple)):
                return len(result)
            return count
        draw_fn(seat, count)
        return [] if return_refs else count
    player = state.players.get(seat)
    if player is None:
        return [] if return_refs else 0
    lib = player.zones.setdefault("library", [])
    hand = player.zones.setdefault("hand", [])
    drawn_refs: list[str] = []
    drawn_count = 0
    for _ in range(count):
        if not lib:
            break
        oid = lib.pop(0)
        card = state.cards.get(oid)
        if card is not None:
            card.zone = "hand"
            if set_controller:
                card.controller = seat
        if not dedup_hand or oid not in hand:
            hand.append(oid)
        if return_refs:
            drawn_refs.append(str(getattr(card, "ref", oid) if card is not None else oid))
        drawn_count += 1
    return drawn_refs if return_refs else drawn_count


def shared_card_mana_value_lookup(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    check_card_attrs: bool = False,
    keys: Sequence[str] = ("mana_value",),
    return_float: bool = False,
    missing: int | float | None = 0,
) -> int | float | None:
    """Resolve mana value from card attrs (optional), annotations, and card record."""
    if card is None:
        return missing
    if check_card_attrs:
        for attr in keys:
            val = getattr(card, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val) if return_float else int(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in keys:
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val) if return_float else int(val)
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        for attr in keys:
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val) if return_float else int(val)
    return missing
