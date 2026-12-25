"""Shared action, damage, mana, library, and event helpers (Wave 20).

Extracted from ``quorune/semantic_runtime/`` modules to consolidate repeated
permanent damage, top-library lookup, generic mana spend,
player damage, life gain, counter mutation, deterministic shuffle, source
identity, event logging, X-value extraction, and direct owner-zone movement
helpers while preserving exact CR semantics, error messages, ordering, and
return types.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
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


def shared_other_seats_in_order(
    active_seat_order: Sequence[str],
    controller: str,
) -> tuple[str, ...]:
    """Return active seats other than ``controller`` in turn order."""
    return tuple(seat for seat in active_seat_order if seat and seat != controller)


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



