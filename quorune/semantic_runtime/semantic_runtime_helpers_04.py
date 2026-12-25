"""Shared parameterized card-reader and battlefield-enumeration helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..characteristic_evaluation import type_parts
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


def shared_battlefield_creature_refs_from_zone(
    host_or_query: Any,
    *,
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across all players' battlefield zones."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and is_creature_fn(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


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


def shared_controlled_creature_refs_unsorted(
    host_or_query: Any,
    controller: str,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    controller_fn: Callable[[Any], str],
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return battlefield creature refs controlled by ``controller`` in card-map order."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not on_battlefield_fn(card):
            continue
        if controller_fn(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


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


def shared_card_type_line_card_ann_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``card``, ``annotations``, then record."""
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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


def shared_card_type_line_copied_ann_card_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking copied characteristics, ``annotations``, ``card``, then record."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = record_for_fn(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def shared_card_type_line_ann_card_rec(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``annotations``, ``card``, then record."""
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def shared_card_type_line_ann_rec_card(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
) -> str:
    """Resolve a card's type line checking ``annotations``, record, then ``card``."""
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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
