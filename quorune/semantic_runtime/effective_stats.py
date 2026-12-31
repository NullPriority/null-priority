"""Shared Layer-7c effective power/toughness query helpers for semantic runtimes.

This module intentionally exposes distinct functions for the five distinct
contracts found in semantic runtime callers rather than collapsing differing
fallback rules behind flags:

- ``effective_int_stat``: host ``effective_<stat>(oid)`` -> ``card.<stat>`` ->
  ``card.annotations[<stat>]`` -> ``card_db`` record ``<stat>`` (first
  parseable int wins), plus ``+1/+1``/``-1/-1`` counters, plus matching
  ``state.annotations`` ``<stat>_delta`` entries (respecting ``end_of_turn``).
- ``effective_int_stat_from_annotations``: same Layer-7c contract as
  ``effective_int_stat``, except it intentionally skips direct
  ``getattr(card, stat, None)`` and resolves ``end_of_turn`` expiry using
  ``state.turn_sequence`` / ``state.turn_history.turn_sequence`` without
  falling back to ``state.turn_number``.
- ``effective_int_stat_mapping_safe``: same Layer-7c lookup/delta contract as
  ``effective_int_stat``, additionally accepting ``Mapping`` card/record
  sources, stripping numeric strings, and ignoring non-``Mapping`` or boolean
  counter values.
- ``effective_power_raw``: battlefield ``_public_object_query_result``
  (returning immediately without re-adding counters); otherwise first
  non-``None`` raw value among ``card.power``, ``card.annotations["power"]``,
  and card-record ``power`` (coerced via ``str(...).strip()``), plus
  ``+1/+1``/``-1/-1`` counters (no ``state.annotations`` deltas).
- ``effective_power_from_card_data``: ``None``-card short-circuit, then
  ``_effective_card_data(card)["power"]`` -> ``card.annotations["power"]`` ->
  ``host.db.lookup(card.printed_name).power`` (no direct ``card.power``,
  counters, or ``state.annotations`` deltas).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .card_type_queries import card_record_for_name_lookup as shared_card_record_for_371592cf
from .state_access import (
    on_battlefield as shared_on_battlefield_b40dc9a3,
    resolve_state as shared_resolve_state_87928090,
)
from .state_access import (
    current_turn_sequence_strict as shared_current_turn_sequence_3606e6e2,
    current_turn_sequence as shared_current_turn_sequence_d6fcaa9f,
)
from .card_type_queries import lookup_card_record_with_attr as shared_lookup_card_record_f7917812


def _parse_int_stat(raw: Any, *, strip: bool = False) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        text = raw.strip() if strip else raw
        if text.lstrip("-").isdigit():
            return int(text)
    return None


def _resolve_host_effective_stat(host_or_query: Any, card: Any, stat: str) -> int | None:
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        except Exception:
            return None
    return None


def _counter_delta(
    card: Any,
    *,
    require_mapping: bool = True,
    ignore_bool: bool = False,
) -> int:
    counters = getattr(card, "counters", None)
    if not counters:
        return 0
    if require_mapping and not isinstance(counters, Mapping):
        return 0
    plus = counters.get("+1/+1", 0)
    minus = counters.get("-1/-1", 0)
    plus_val = 0 if (ignore_bool and isinstance(plus, bool)) else int(plus or 0)
    minus_val = 0 if (ignore_bool and isinstance(minus, bool)) else int(minus or 0)
    return plus_val - minus_val


def _sum_state_annotation_delta(
    host_or_query: Any,
    card: Any,
    stat: str,
    turn_sequence_fn: Callable[[Any], int],
) -> int:
    delta = 0
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = turn_sequence_fn(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            entry_delta = entry.get(delta_key)
            if isinstance(entry_delta, int) and not isinstance(entry_delta, bool):
                delta += entry_delta
    return delta


def _state_annotation_delta(host_or_query: Any, card: Any, stat: str) -> int:
    return _sum_state_annotation_delta(
        host_or_query,
        card,
        stat,
        shared_current_turn_sequence_d6fcaa9f,
    )


def effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
    base = _resolve_host_effective_stat(host_or_query, card, stat)
    if base is None:
        base = _parse_int_stat(getattr(card, stat, None), strip=False)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            base = _parse_int_stat(ann.get(stat), strip=False)
    if base is None:
        rec = shared_card_record_for_371592cf(host_or_query, card)
        if rec is not None:
            base = _parse_int_stat(getattr(rec, stat, None), strip=False)
    if base is None:
        base = 0
    return (
        base
        + _counter_delta(card, require_mapping=False, ignore_bool=False)
        + _state_annotation_delta(host_or_query, card, stat)
    )


def effective_int_stat_from_annotations(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness from host hook, annotations, or card_db."""
    base = _resolve_host_effective_stat(host_or_query, card, stat)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            base = _parse_int_stat(ann.get(stat), strip=False)
    if base is None:
        rec = shared_card_record_for_371592cf(host_or_query, card)
        if rec is not None:
            base = _parse_int_stat(getattr(rec, stat, None), strip=False)
    if base is None:
        base = 0
    return (
        base
        + _counter_delta(card, require_mapping=False, ignore_bool=False)
        + _sum_state_annotation_delta(
            host_or_query,
            card,
            stat,
            shared_current_turn_sequence_3606e6e2,
        )
    )


def effective_int_stat_mapping_safe(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness with mapping-safe source and counter guards."""
    base = _resolve_host_effective_stat(host_or_query, card, stat)
    if base is None:
        for src in (
            card,
            getattr(card, "annotations", None),
            shared_card_record_for_371592cf(host_or_query, card),
        ):
            if src is None:
                continue
            raw = src.get(stat) if isinstance(src, Mapping) else getattr(src, stat, None)
            parsed = _parse_int_stat(raw, strip=True)
            if parsed is not None:
                base = parsed
                break
    return (
        (base if base is not None else 0)
        + _counter_delta(card, require_mapping=True, ignore_bool=True)
        + _state_annotation_delta(host_or_query, card, stat)
    )


def effective_power_raw(host_or_query: Any, card: Any) -> int:
    """Compute a creature's effective power without applying Serene Master swaps."""
    if shared_on_battlefield_b40dc9a3(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = shared_lookup_card_record_f7917812(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        base = 0
    elif isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    else:
        text = str(raw).strip()
        base = int(text) if text.lstrip("-").isdigit() else 0
    return base + _counter_delta(card, require_mapping=True, ignore_bool=False)


def effective_power_from_card_data(host_or_query: Any, card: Any) -> int:
    """Read effective power from ``_effective_card_data``, annotations, or ``host.db``."""
    if card is None:
        return 0
    if host_or_query is not None and callable(
        fn := getattr(host_or_query, "_effective_card_data", None)
    ):
        try:
            eff = fn(card)
            if isinstance(eff, Mapping):
                parsed = _parse_int_stat(eff.get("power"), strip=True)
                if parsed is not None:
                    return parsed
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        parsed = _parse_int_stat(ann.get("power"), strip=True)
        if parsed is not None:
            return parsed
    if (db := getattr(host_or_query, "db", None)) is not None:
        try:
            key = getattr(card, "printed_name", None)
            row = db.lookup(key) if key else None
            if row is not None:
                parsed = _parse_int_stat(getattr(row, "power", None), strip=True)
                if parsed is not None:
                    return parsed
        except Exception:
            pass
    return 0


__all__ = [
    "effective_int_stat",
    "effective_int_stat_from_annotations",
    "effective_int_stat_mapping_safe",
    "effective_power_from_card_data",
    "effective_power_raw",
]
