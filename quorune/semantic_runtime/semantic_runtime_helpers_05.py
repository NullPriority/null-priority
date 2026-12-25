"""Shared parameterized cleanup and legal-target enumeration helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090


def shared_cleanup_stats_riders_and_annotations(
    host_or_query: Any,
    *,
    stats_key: str,
    annotation_kind: str,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired player stats rider entries and matching state annotations."""
    state = shared_resolve_state_87928090(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(stats_key)
        if not isinstance(entries, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[stats_key] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") == annotation_kind
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


def shared_zone_seat_matching_refs(
    host_or_query: Any,
    seat: str,
    *,
    in_zone_fn: Callable[[Any], bool],
    seat_fn: Callable[[Any], str],
    predicate_fn: Callable[[Any, Any], bool],
    sort: bool = False,
) -> tuple[str, ...]:
    """Return unique refs of cards in a zone for ``seat`` matching ``predicate_fn``."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for card in cards.values():
        if not in_zone_fn(card):
            continue
        if seat_fn(card) != seat:
            continue
        if predicate_fn(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in seen:
                seen.add(ref)
                refs.append(ref)
    if sort:
        refs.sort()
    return tuple(refs)


def shared_player_zone_matching_refs_sorted(
    host_or_query: Any,
    seat: str,
    zone: str,
    *,
    predicate_fn: Callable[[Any, Any], bool],
    require_controller: bool = False,
) -> tuple[str, ...]:
    """Return sorted unique refs from ``seat``'s ``zone`` list matching ``predicate_fn``."""
    state = shared_resolve_state_87928090(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get(zone, ()):
        card = cards.get(oid)
        if card is None:
            continue
        if require_controller and getattr(card, "controller", None) != seat:
            continue
        if predicate_fn(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def shared_iter_card_refs_for_seat_sorted(
    host_or_query: Any,
    seat: str,
    *,
    iter_state_cards_fn: Callable[[Any], Any],
    predicate_fn: Callable[[Any, Any, str], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs from ``iter_state_cards_fn`` matching ``predicate_fn``."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in iter_state_cards_fn(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if predicate_fn(host_or_query, card, seat):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def shared_sorted_oid_battlefield_target_refs(
    host_or_query: Any,
    actor: str,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    kind_fn: Callable[[Any, Any], bool],
    targetable_fn: Callable[[Any, Any, str], bool],
) -> tuple[str, ...]:
    """Return refs of targetable battlefield cards ordered by sorted object id."""
    state = shared_resolve_state_87928090(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not on_battlefield_fn(card):
            continue
        if not kind_fn(host_or_query, card):
            continue
        if not targetable_fn(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)
