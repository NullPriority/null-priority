"""Shared parameterized card-reader and battlefield-enumeration helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090


def shared_card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def shared_is_creature_via_type_line(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> bool:
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def shared_card_types_via_type_line(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> frozenset[str]:
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def shared_battlefield_creature_refs_from_cards(
    host_or_query: Any,
    *,
    is_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across state.cards.values()."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and is_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def shared_card_type_line_ann_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``annotations`` then record."""
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_ensure_annotations_list_bucket(
    state: Any,
    bucket_key: str,
    *,
    init_when_none: bool = True,
) -> list[dict[str, Any]]:
    """Return a mutable annotation list, creating or bucketing it on ``state``."""
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None and init_when_none:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault(bucket_key, [])
        if not isinstance(bucket, list):
            bucket = []
            ann[bucket_key] = bucket
        return bucket
    return []


def shared_creature_toughness(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    parse_int_fn: Callable[[Any], int | None],
    counter_delta_fn: Callable[[Any], int],
    temp_delta_fn: Callable[..., int],
) -> int:
    """Compute effective toughness for a creature on the battlefield."""
    if card is None:
        return 0
    on_battlefield = str(getattr(card, "zone", "") or "") == "battlefield"

    if on_battlefield:
        eff_fn = getattr(host_or_query, "effective_toughness", None)
        if callable(eff_fn):
            try:
                parsed = parse_int_fn(eff_fn(card))
                if parsed is not None:
                    return parsed
            except Exception:
                pass
        eff_pt_fn = getattr(host_or_query, "effective_pt", None)
        if callable(eff_pt_fn):
            try:
                pt = eff_pt_fn(card)
                if isinstance(pt, (tuple, list)) and len(pt) == 2:
                    parsed = parse_int_fn(pt[1])
                    if parsed is not None:
                        return parsed
            except Exception:
                pass

    base: int | None = None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("effective_toughness", "toughness", "printed_toughness"):
            if key in ann:
                parsed = parse_int_fn(ann.get(key))
                if parsed is not None:
                    base = parsed
                    break

    if base is None:
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            parsed = parse_int_fn(getattr(rec, "toughness", None))
            if parsed is not None:
                base = parsed

    if base is None:
        parsed = parse_int_fn(getattr(card, "toughness", None))
        if parsed is not None:
            base = parsed

    total = base if base is not None else 0
    if on_battlefield:
        state = shared_resolve_state_87928090(host_or_query)
        turn_seq = parse_int_fn(getattr(state, "turn_sequence", None)) if state is not None else None
        total += counter_delta_fn(card)
        total += temp_delta_fn(card, turn_sequence=turn_seq)
    return total


def shared_player_stats_required(state: Any, seat: str) -> dict[str, Any]:
    """Return mutable ``stats`` dict for ``seat``, raising if seat is unknown."""
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats


def shared_legal_battlefield_creature_refs(
    host_or_query: Any,
    *,
    iter_state_cards_fn: Callable[[Any], Any],
    is_creature_on_bf_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in iter_state_cards_fn(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_creature_on_bf_fn(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def shared_record_stats(
    sink: Any,
    seat: str,
    key: str,
    entry: Mapping[str, Any],
    *,
    player_state_fn: Callable[[Any, str], Any],
    ensure_stats_list_fn: Callable[[Any, str], list[Any]],
) -> None:
    """Append a shallow copy of ``entry`` to ``seat``'s stats list at ``key``."""
    pstate = player_state_fn(sink, seat)
    if pstate is None:
        return
    bucket = ensure_stats_list_fn(pstate, key)
    bucket.append(dict(entry))


def require_non_empty_str_fields(values: tuple[Any, ...], message: str) -> None:
    """Raise SemanticNodeError if any value is not a non-empty str."""
    if any(type(v) is not str or not v for v in values):
        raise SemanticNodeError(message)
