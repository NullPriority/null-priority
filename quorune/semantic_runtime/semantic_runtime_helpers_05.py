"""Shared parameterized cleanup, targetability, zone-read, power, and log helpers for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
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


def shared_is_targetable_by_keywords_and_protections(
    host_or_query: Any,
    card: Any,
    actor: str | None = None,
    *,
    keywords_fn: Callable[[Any, Any], Any],
    blocked_keywords: Collection[str],
    blocked_protection_tokens: Collection[str],
    controller_fn: Callable[[Any], Any] | None = None,
    check_hexproof: bool = True,
) -> bool:
    """Return whether ``card`` can be targeted respecting shroud, optional hexproof, and protections."""
    kws = keywords_fn(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = None
    if check_hexproof and controller_fn is not None:
        controller = controller_fn(card)
        if controller != actor and "hexproof" in kws:
            return False
    for blocked_kw in blocked_keywords:
        if blocked_kw in kws:
            return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if check_hexproof and controller_fn is not None and controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & set(blocked_protection_tokens):
                return False
    return True


def shared_is_player_targetable_by_protections(
    host_or_query: Any,
    seat: str,
    actor: str,
    *,
    blocked_protection_tokens: Collection[str],
    in_game_fn: Callable[[Any], bool] | None = None,
) -> bool:
    """Return whether player ``seat`` can be targeted respecting shroud, hexproof, and protections."""
    state = shared_resolve_state_87928090(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    in_game = in_game_fn(pstate) if in_game_fn is not None else bool(getattr(pstate, "in_game", True))
    if not in_game:
        return False
    stats = getattr(pstate, "stats", None) or {}
    if isinstance(stats, Mapping):
        if stats.get("shroud") is True:
            return False
        if seat != actor and stats.get("hexproof") is True:
            return False
        prot = stats.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & set(blocked_protection_tokens):
                return False
    return True


def shared_top_n_library_cards(
    host_or_query: Any,
    player: str,
    count: int,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``player``'s library, top-first."""
    if count <= 0:
        return ()
    state = shared_resolve_state_87928090(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return ()
    library = tuple(player_state.zones.get("library", ()))
    if not library:
        return ()
    top_oids = list(reversed(library[-count:]))
    return tuple(card for oid in top_oids if (card := state.cards.get(oid)) is not None)


def shared_card_effective_power_with_fallback(host_or_query: Any, card: Any) -> int:
    """Return effective power (Layer 7c) with fallback to annotations+counters and printed power."""
    ann = getattr(card, "annotations", None)
    temp_bonus = 0
    if isinstance(ann, Mapping):
        try:
            temp_bonus = int(ann.get("temp_power_bonus", 0))
        except (TypeError, ValueError):
            temp_bonus = 0
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_p = getattr(row, "effective_power", None)
            if eff_p is not None:
                return int(eff_p) + temp_bonus
        except Exception:
            pass
    if isinstance(ann, Mapping):
        base = ann.get("power")
        if base is not None:
            try:
                counters = getattr(card, "counters", {}) or {}
                c_delta = int(counters.get("+1/+1", 0)) - int(counters.get("-1/-1", 0))
                return int(base) + temp_bonus + c_delta
            except (TypeError, ValueError):
                pass
    printed_p = getattr(card, "power", None)
    if printed_p is not None:
        try:
            return int(printed_p) + temp_bonus
        except (TypeError, ValueError):
            pass
    return temp_bonus


def shared_log_event_or_append(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    turn_sequence_fn: Callable[[Any], int],
    default_phase: str = "main1",
    default_step: str = "main",
) -> None:
    """Delegate logging to ``sink._log`` or append an ``Event`` to ``state.events``."""
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=turn_sequence_fn(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", default_phase) or default_phase),
                step=str(getattr(state, "step", default_step) or default_step),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def shared_card_has_type_via_parts(
    host: Any,
    card: Any,
    card_type: str,
    *,
    card_type_line_fn: Callable[[Any, Any], str],
    type_parts_fn: Callable[[str], tuple[Any, Any, Any]],
) -> bool:
    """Return whether ``card`` has ``card_type`` using ``card_type_line_fn`` and ``type_parts_fn``."""
    if card is None:
        return False
    tl = card_type_line_fn(host, card)
    if tl:
        types, _, _ = type_parts_fn(tl)
        return card_type in types
    return False


def shared_player_state_direct(state: Any, seat: str) -> Any | None:
    """Return ``state.players.get(seat)`` when ``state.players`` is a Mapping."""
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def shared_mana_value_from_effective_data(
    host_or_query: Any,
    card: Any,
    *,
    effective_card_data_fn: Callable[[Any, Any], Mapping[str, Any]],
    parse_mana_value_fn: Callable[[str], int],
) -> int:
    """Return integer mana value from effective card data or its parsed ``mana_cost``."""
    data = effective_card_data_fn(host_or_query, card)
    raw_mv = data.get("mana_value")
    if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
        return int(raw_mv)
    cost = str(data.get("mana_cost") or "")
    if cost:
        return parse_mana_value_fn(cost)
    return 0


def shared_source_identity_for_item(
    host: Any,
    item: Any,
    *,
    card_by_ref_fn: Callable[[Any, str], Any],
) -> tuple[str, str, str]:
    """Return ``(source_oid, source_logical, source_ref)`` for a stack/trigger ``item``."""
    source_oid = str(item.source_object_id or "")
    source_logical = str(item.context.get("source_logical_object_id") or "")
    source_ref = str(item.context.get("source_ref") or "")
    if source_oid:
        card = host.state.cards.get(source_oid)
        if card is not None:
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
            if not source_ref:
                source_ref = str(card.ref or "")
    if not source_oid and source_ref:
        card = card_by_ref_fn(host, source_ref)
        if card is not None:
            source_oid = str(card.object_id or "")
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
    return source_oid, source_logical, source_ref


def shared_relation_predicate(
    relation: str,
    source_controller: str,
) -> Mapping[str, Any] | None:
    """Return a filter predicate mapping for ``relation`` relative to ``source_controller``."""
    if relation == "any":
        return None
    if relation == "source_controller":
        return {"eq": source_controller}
    return {"not_in": [source_controller, None]}


def shared_temporary_toughness_delta(
    card: Any,
    *,
    modifiers_key: str,
    parse_int_fn: Callable[[Any], int | None],
    turn_sequence: int | None = None,
) -> int:
    """Sum temporary toughness deltas on ``card`` optionally filtered by ``turn_sequence``."""
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    mods = ann.get(modifiers_key)
    if not isinstance(mods, list):
        return 0
    total = 0
    for entry in mods:
        if not isinstance(entry, Mapping):
            continue
        if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
            continue
        parsed = parse_int_fn(entry.get("toughness_delta", 0))
        if parsed is not None:
            total += parsed
    return total


def shared_legal_creature_target_refs(
    host_or_query: Any,
    *,
    iter_state_cards_fn: Callable[[Any], Any],
    is_legal_target_fn: Callable[..., bool],
    controller: str = "",
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted unique refs of cards matching ``is_legal_target_fn``."""
    refs: list[str] = []
    for card in iter_state_cards_fn(host_or_query):
        if is_legal_target_fn(
            host_or_query,
            card,
            controller=controller,
            source_ref=source_ref,
        ):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def shared_parse_int_or_none(value: Any) -> int | None:
    """Parse ``value`` as an ``int`` (excluding ``bool``), returning ``None`` on failure."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def shared_apply_damage_to_permanent(
    host_or_query: Any,
    card: Any,
    amount: int,
    *,
    card_type_parts_fn: Callable[[Any, Any], tuple[Any, Any, Any]],
) -> None:
    """Apply ``amount`` damage to a creature (marked damage) or planeswalker (loyalty)."""
    if amount <= 0:
        return
    types, _subtypes, _supertypes = card_type_parts_fn(host_or_query, card)
    if "creature" in types:
        current = getattr(card, "marked_damage", 0)
        if not isinstance(current, int) or isinstance(current, bool):
            current = 0
        card.marked_damage = current + amount
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            loyalty = counters.get("loyalty", 0)
            if isinstance(loyalty, int) and not isinstance(loyalty, bool):
                counters["loyalty"] = max(0, loyalty - amount)


def shared_effective_type_line(
    host_or_query: Any,
    card: Any,
    *,
    card_type_line_fn: Callable[[Any, Any], str],
) -> str:
    """Return effective ``type_line`` via ``_effective_card_data`` with fallback."""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    tl = card_type_line_fn(host_or_query, card)
    if tl:
        return str(tl)
    return str(getattr(card, "type_line", "") or "")


def shared_player_is_targetable_by_shroud_hexproof(
    host_or_query: Any,
    controller: str,
    seat: str,
) -> bool:
    """Return whether player ``seat`` is targetable by ``controller`` checking shroud/hexproof."""
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None) or {}
    if bool(stats.get("shroud")) or bool(getattr(pstate, "shroud", False)):
        return False
    if seat != controller and (
        bool(stats.get("hexproof")) or bool(getattr(pstate, "hexproof", False))
    ):
        return False
    return True


def shared_is_land_controlled_by(
    host_or_query: Any,
    card: Any | None,
    controller: str,
    *,
    card_types_and_subtypes_fn: Callable[[Any, Any], tuple[Any, Any]],
) -> bool:
    """Return True iff ``card`` is a land on the battlefield controlled by ``controller``."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    types, _ = card_types_and_subtypes_fn(host_or_query, card)
    return "land" in types


def shared_iter_player_riders(state: Any, stats_key: str) -> list[Mapping[str, Any]]:
    """Collect mapping entries stored under ``player.stats[stats_key]`` across all players."""
    riders: list[Mapping[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        bucket = stats.get(stats_key)
        if isinstance(bucket, list):
            for entry in bucket:
                if isinstance(entry, Mapping):
                    riders.append(entry)
    return riders


def shared_current_combat_id(
    host_or_query: Any,
    fallback: str = "",
    *,
    turn_sequence_fn: Callable[[Any], int],
) -> str:
    """Return a deterministic combat identifier for the current turn and phase/combat index."""
    if fallback:
        return str(fallback)
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return "combat-0"
    turn_seq = turn_sequence_fn(host_or_query)
    phase = str(getattr(state, "phase", "") or "combat")
    combat_index = getattr(state, "combat_index", None)
    if isinstance(combat_index, int) and not isinstance(combat_index, bool):
        return f"t{turn_seq}-c{combat_index}"
    return f"t{turn_seq}-{phase}"
