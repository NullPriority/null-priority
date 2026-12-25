"""Shared parameterized card-reader and battlefield-enumeration helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090
# Re-exported while unowned callers finish migrating to zone_move_intent.
from .zone_move_intent import (
    shared_move_card_to_graveyard,
    shared_move_card_to_zone,
)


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


def shared_card_type_parts_casefold(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
    record_for_fn: Callable[[Any, Any], Any],
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` frozensets for ``card``."""
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = type_line_fn(host_or_query, card)
    if not type_line:
        rec = record_for_fn(host_or_query, card)
        type_line = (
            str(getattr(rec, "type_line", "") or "") if rec is not None else ""
        )
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    return frozenset(), frozenset(), frozenset()


def shared_card_keywords_lower(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    current_turn_sequence_fn: Callable[[Any], Any],
) -> set[str]:
    """Collect lowercased keywords for ``card`` including granted end-of-turn keywords."""
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = record_for_fn(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = current_turn_sequence_fn(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


def shared_require_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    label: str,
) -> Any:
    """Require that the top stack item is currently resolving for ``actor``."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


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


def shared_card_type_parts_lower(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return lowercase ``(types, subtypes, supertypes)`` for ``card``."""
    tl = type_line_fn(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def shared_legal_opponent_seats(
    host_or_query: Any,
    controller: str,
    *,
    player_in_game_fn: Callable[[Any, str], bool],
    player_is_targetable_by_fn: Callable[[Any, str, str], bool],
) -> tuple[str, ...]:
    """Return in-game, targetable opponent seats in turn order."""
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return ()
    raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()) if str(s))
    if not raw_order:
        players = getattr(state, "players", None) or {}
        raw_order = tuple(str(s) for s in players.keys() if str(s))
    if controller and controller in raw_order:
        idx = raw_order.index(controller)
        ordered = raw_order[idx:] + raw_order[:idx]
    else:
        ordered = raw_order
    out: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        if not player_in_game_fn(host_or_query, seat):
            continue
        if not player_is_targetable_by_fn(host_or_query, controller, seat):
            continue
        out.append(seat)
    return tuple(out)


def shared_has_targeting_block(card: Any, controller: str) -> bool:
    """Return True if shroud, illegal_target, or opponent-side hexproof blocks targeting."""
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if ann.get("shroud") is True or ann.get("illegal_target") is True:
        return True
    if ann.get("hexproof") is True:
        card_ctrl = str(getattr(card, "controller", "") or "")
        if card_ctrl and controller and card_ctrl != controller:
            return True
    return False


def shared_is_creature_row(row: Any) -> bool:
    """Return True if ``row``'s type line or annotation type line contains ``creature``."""
    tl = getattr(row, "type_line", None)
    if not isinstance(tl, str) or not tl.strip():
        ann = getattr(row, "annotations", None)
        if isinstance(ann, Mapping):
            tl = ann.get("type_line")
    if not isinstance(tl, str) or not tl.strip():
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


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
