"""Shared draw, shuffle, and event-logging helpers for semantic_runtime.

Consolidates repeated draw-one-card, library-shuffle, and event emission/logging
implementations while preserving exact RNG source/seeding, return modes,
event payload keys, deterministic ordering, and CR rules.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import random
from typing import Any

from ..entity_models import Event
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090


def shared_draw_one_card_hand_diff(
    sink: Any,
    seat: str,
    *,
    cast_str: bool = False,
) -> str | None:
    """Draw one card via ``sink.draw_cards`` hand-diff, falling back to ``library.pop(0)``."""
    state = shared_resolve_state_87928090(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if hasattr(sink, "draw_cards"):
        try:
            before = list(pstate.zones.get("hand", [])) if pstate is not None else []
            sink.draw_cards(seat, 1)
            after = list(pstate.zones.get("hand", [])) if pstate is not None else []
            new_oids = [oid for oid in after if oid not in before]
            if not new_oids:
                return None
            return str(new_oids[0]) if cast_str else new_oids[0]
        except Exception:
            pass
    if pstate is None:
        return None
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    oid = library.pop(0)
    hand = pstate.zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return str(oid)


def shared_draw_one_card_via_draw_cards_or_pop(
    sink: Any,
    actor: str,
    *,
    reason: str | None = None,
    try_draw_card_fallback: bool = False,
    from_end: bool = False,
    dedup_hand: bool = False,
    setdefault_library: bool = False,
    set_controller: bool = True,
    return_card_ref: bool = True,
    require_card: bool = False,
    resolve_state: bool = True,
    state_override: Any = None,
    require_hand_list: bool = False,
    cast_ref_str: bool = False,
    hand_last_on_draw_cards: bool = False,
    card_by_id_or_ref_fn: Callable[[Any, str], Any] | None = None,
) -> str | None:
    """Draw one card via ``sink.draw_cards`` (or ``draw_card``), else pop from library."""
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            drawn = draw_fn(actor, 1, reason=reason) if reason is not None else draw_fn(actor, 1)
            if hand_last_on_draw_cards:
                state_after = shared_resolve_state_87928090(sink) if resolve_state else sink.state
                pstate_after = (getattr(state_after, "players", None) or {}).get(actor)
                if pstate_after is not None:
                    hand_after = (getattr(pstate_after, "zones", None) or {}).get("hand") or []
                    if hand_after:
                        last_oid = hand_after[-1]
                        if card_by_id_or_ref_fn is not None:
                            last_card = card_by_id_or_ref_fn(sink, last_oid)
                            return (
                                str(getattr(last_card, "ref", last_oid))
                                if last_card is not None
                                else str(last_oid)
                            )
                        return str(last_oid)
                return None
            if isinstance(drawn, (list, tuple)) and drawn:
                return str(drawn[0])
            return None
        except Exception as exc:
            if reason is not None and not isinstance(exc, TypeError):
                raise
    if try_draw_card_fallback:
        draw_one = getattr(sink, "draw_card", None)
        if callable(draw_one):
            try:
                res = draw_one(actor)
                return str(res) if res else None
            except Exception:
                pass
    if state_override is not None:
        state = state_override
    else:
        state = shared_resolve_state_87928090(sink) if resolve_state else sink.state
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.setdefault("library", []) if setdefault_library else zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    hand = zones.setdefault("hand", []) if (dedup_hand or from_end) else zones.get("hand")
    if require_hand_list and not isinstance(hand, list):
        return None
    if hand is None:
        return None
    oid = library.pop() if from_end else library.pop(0)
    if not from_end and not return_card_ref:
        oid = str(oid)
    card = (
        card_by_id_or_ref_fn(sink, oid)
        if card_by_id_or_ref_fn is not None
        else (getattr(state, "cards", None) or {}).get(oid)
    )
    if require_card and card is None:
        return None
    if isinstance(hand, list) and (not dedup_hand or oid not in hand):
        hand.append(oid)
    if card is not None:
        try:
            card.zone = "hand"
        except Exception:
            if not require_hand_list:
                raise
        if set_controller:
            card.controller = actor
        if return_card_ref:
            ref = getattr(card, "ref", oid)
            return str(ref) if (from_end or cast_ref_str) else ref
    return str(oid) if cast_ref_str else oid


def shared_draw_one_card_zto_top(
    sink: Any,
    actor: str,
    *,
    card_by_id_or_ref_fn: Callable[[Any, str], Any] | None = None,
    return_mode: str = "empty_flag",
    untap_on_fallback: bool = False,
    from_front: bool = False,
    mark_empty_stat: bool = False,
) -> tuple[str | None, bool] | tuple[bool, str] | str | None:
    """Draw the top card (``library[-1]`` or ``library[0]`` if ``from_front``) via ``ZoneTransitionOwner`` with pop fallback.

    ``return_mode="empty_flag"`` returns ``(card_ref_or_none, was_empty)``.
    ``return_mode="ok_ref"`` returns ``(drew_ok, card_ref_or_empty)``.
    ``return_mode="object_id"`` returns ``object_id`` or ``None``.
    """
    if return_mode == "object_id":
        empty_ret: tuple[str | None, bool] | tuple[bool, str] | str | None = None
    elif return_mode == "empty_flag":
        empty_ret = (None, True)
    else:
        empty_ret = (False, "")
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return empty_ret
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return empty_ret
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        if mark_empty_stat:
            stats = getattr(pstate, "stats", None)
            if isinstance(stats, dict):
                stats["empty_library_draw_attempted"] = True
        return empty_ret

    raw_top = library[0] if from_front else library[-1]
    top_id = str(raw_top) if return_mode == "ok_ref" else raw_top
    card = (
        card_by_id_or_ref_fn(state, str(top_id))
        if card_by_id_or_ref_fn is not None
        else (getattr(state, "cards", None) or {}).get(top_id)
    )
    if return_mode == "ok_ref" and card is None:
        return False, ""

    object_id = str(getattr(card, "object_id", top_id)) if card is not None else str(top_id)
    card_ref = str(getattr(card, "ref", object_id)) if card is not None else object_id
    success_ret: tuple[str | None, bool] | tuple[bool, str] | str | None
    if return_mode == "object_id":
        success_ret = str(top_id)
    elif return_mode == "empty_flag":
        success_ret = (card_ref, False)
    else:
        success_ret = (True, card_ref)

    if card is not None or return_mode != "object_id":
        try:
            from ..zone_transitions import ZoneTransitionOwner

            owner = ZoneTransitionOwner(sink)
            owner.move_card(top_id if return_mode == "object_id" else object_id, "hand", controller=actor)
            return success_ret
        except Exception:
            pass

    if from_front:
        if return_mode == "object_id":
            if top_id in library:
                library.remove(top_id)
        elif library:
            library.pop(0)
    else:
        library.pop()
    hand = zones.setdefault("hand", []) if return_mode != "object_id" else zones.get("hand")
    if isinstance(hand, list) and (top_id if return_mode == "object_id" else object_id) not in hand:
        hand.append(top_id if return_mode == "object_id" else object_id)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
        if untap_on_fallback:
            card.tapped = False
    return success_ret


def shared_shuffle_library_with_method(
    sink: Any,
    player_id: str,
    reason: str,
    *,
    seed_fn: Callable[[Any, Any, list[Any]], Any],
    rng_source: str = "both",
    skip_if_len_le_one: bool = False,
    resolve_state: bool = True,
) -> bool:
    """Shuffle ``player_id``'s library via ``sink.shuffle_library`` or RNG fallback."""
    shuffle = getattr(sink, "shuffle_library", None)
    if callable(shuffle):
        shuffle(player_id, reason=reason)
        return True
    state = shared_resolve_state_87928090(sink) if resolve_state else sink.state
    player = state.players.get(player_id)
    if player is None:
        return False
    lib = list(player.zones.get("library", ()))
    if skip_if_len_le_one and len(lib) <= 1:
        return True
    if rng_source == "sink":
        rng = getattr(sink, "rng", None)
    elif rng_source == "state":
        rng = getattr(state, "rng", None)
    else:
        rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        random.Random(seed_fn(sink, state, lib)).shuffle(lib)
    player.zones["library"] = lib
    return True


def shared_log_event_minimal(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] | None = None,
    require_events_list: bool = True,
    cast_turn_sequence: bool = False,
    use_sink_state: bool = False,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    increment_event_sequence: bool = False,
    default_turn_sequence: int = 0,
) -> None:
    """Log via ``sink._log`` or append a minimal ``Event`` to ``state.events``."""
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        if changed_objects is not None:
            try:
                log_fn(actor, code, summary, payload, changed_objects=list(changed_objects))
                return
            except TypeError:
                pass
        log_fn(actor, code, summary, payload)
        return
    state = sink.state if use_sink_state else shared_resolve_state_87928090(sink)
    if increment_event_sequence and hasattr(state, "event_sequence"):
        state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    events = getattr(state, "events", None)
    if require_events_list and not isinstance(events, list):
        return
    if turn_sequence_fn is not None:
        turn_seq = turn_sequence_fn(state)
    else:
        raw_turn_seq = getattr(state, "turn_sequence", default_turn_sequence)
        turn_seq = int(raw_turn_seq) if cast_turn_sequence else raw_turn_seq
    events.append(
        Event(
            code=code,
            summary=summary,
            details=payload,
            turn_sequence=turn_seq,
        )
    )


def shared_log_event_custom_id(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    event_id_mode: str = "code_dash",
    revision_from_next_id: bool = False,
    check_log_event: bool = False,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    turn_seq_arg: str = "state",
    default_phase: str = "main",
    default_step: str = "main",
    revision_default_next_id: bool = False,
    active_player_mode: str = "or_actor",
) -> None:
    """Log via ``sink._log`` (and optionally ``log_event``) or append a custom-ID ``Event``."""
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, payload)
        return
    if check_log_event and hasattr(sink, "log_event"):
        sink.log_event(actor, code, summary, payload)
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    next_id = len(events) + 1
    if event_id_mode == "evt_underscore":
        event_id: int | str = f"evt_{next_id}"
    elif event_id_mode == "code_dash":
        event_id = f"{code}-{next_id}"
    else:
        event_id = next_id
    if revision_from_next_id:
        revision = next_id
    elif revision_default_next_id:
        revision = int(getattr(state, "revision", next_id) or next_id)
    else:
        revision = int(getattr(state, "revision", 0) or 0)
    if turn_sequence_fn is not None:
        turn_seq = turn_sequence_fn(sink if turn_seq_arg == "sink" else state)
    else:
        turn_seq = int(getattr(state, "turn_sequence", 0) or 0)
    if active_player_mode == "raw":
        active_player: Any = getattr(state, "active_player", None)
    elif active_player_mode == "or_active_seat_or_actor":
        active_player = str(
            getattr(state, "active_player", "")
            or getattr(state, "active_seat", "")
            or actor
        )
    else:
        active_player = str(getattr(state, "active_player", None) or actor)
    events.append(
        Event(
            event_id=event_id,
            revision=revision,
            turn_sequence=turn_seq,
            active_player=active_player,
            phase=str(getattr(state, "phase", None) or default_phase),
            step=str(getattr(state, "step", None) or default_step),
            actor=actor,
            code=code,
            summary=summary,
            details=payload,
        )
    )


def shared_emit_log_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    changed_objects: Sequence[str] | None = None,
    changed_players: Sequence[str] | None = None,
    importance: int | None = None,
    pass_changed_objects: bool = False,
    pass_changed_players: bool = False,
    omit_none_changed_kwargs: bool = False,
    fallback_on_type_error: bool = False,
    actor_from_details_keys: tuple[str, ...] = (),
    cast_actor_str: bool = False,
    fallback_record_event: bool = False,
    fallback_annotations: bool = False,
    annotation_include_summary: bool = False,
    annotation_include_players: bool = False,
    always_append_annotations: bool = False,
) -> None:
    """Emit an event via ``sink._log`` with optional record_event / annotations fallbacks."""
    resolved_actor: str | None = actor
    if resolved_actor is None and actor_from_details_keys:
        found: Any = None
        for key in actor_from_details_keys:
            found = details.get(key)
            if found:
                break
        if cast_actor_str:
            resolved_actor = str(found) if found is not None else None
        else:
            resolved_actor = str(found or "")
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    logged = False
    if callable(log_fn):
        kwargs: dict[str, Any] = {}
        if importance is not None:
            kwargs["importance"] = importance
        if pass_changed_objects and (not omit_none_changed_kwargs or changed_objects is not None):
            kwargs["changed_objects"] = list(changed_objects) if changed_objects is not None else []
        if pass_changed_players and (not omit_none_changed_kwargs or changed_players is not None):
            kwargs["changed_players"] = list(changed_players) if changed_players is not None else []
        if fallback_on_type_error and kwargs:
            try:
                log_fn(resolved_actor, code, summary, payload, **kwargs)
            except TypeError:
                log_fn(resolved_actor, code, summary, payload)
        else:
            log_fn(resolved_actor, code, summary, payload, **kwargs)
        logged = True
    if not logged and fallback_record_event:
        record = getattr(sink, "record_event", None)
        if callable(record):
            record(code, summary, details, changed_players=list(changed_players or ()))
            return
    if fallback_annotations and (always_append_annotations or not logged):
        state = shared_resolve_state_87928090(sink)
        annotations = getattr(state, "annotations", None)
        if isinstance(annotations, list):
            entry: dict[str, Any] = {
                "code": code,
                "actor": resolved_actor,
                "details": payload,
            }
            if annotation_include_summary:
                entry["summary"] = summary
            if annotation_include_players:
                entry["changed_players"] = list(changed_players or ())
            annotations.append(entry)


def shared_build_and_append_event(
    sink: Any,
    actor: str | None,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: Sequence[str] = (),
    changed_players: Sequence[str] = (),
    visibility: str = "public",
    importance: int | None = None,
    try_sink_log_first: bool = False,
    update_yield_epochs: bool = False,
) -> Event:
    """Build and append an ``Event`` using ``state.event_sequence`` (optionally via ``_log`` first)."""
    payload = dict(details)
    if try_sink_log_first:
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            try:
                return log_fn(
                    actor,
                    code,
                    summary,
                    payload,
                    importance=importance if importance is not None else 2,
                    changed_objects=list(changed_objects),
                    changed_players=list(changed_players),
                )
            except TypeError:
                pass
    state = sink.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    kwargs: dict[str, Any] = {
        "event_id": state.event_sequence,
        "revision": int(getattr(state, "revision", 0)),
        "turn_sequence": int(getattr(state, "turn_sequence", 0)),
        "active_player": getattr(state, "active_player", None),
        "phase": str(getattr(state, "phase", "")),
        "step": str(getattr(state, "step", "")),
        "actor": actor,
        "code": code,
        "summary": summary,
        "details": payload,
        "changed_objects": list(changed_objects),
        "changed_players": list(changed_players),
        "visibility": visibility,
    }
    if importance is not None:
        kwargs["importance"] = importance
    event = Event(**kwargs)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(event)
    if update_yield_epochs:
        updater = getattr(sink, "_update_yield_change_epochs", None)
        if callable(updater):
            updater(event)
    return event


def shared_emit_event_with_fallback(
    sink: Any,
    actor: str | None,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    full_event: bool = True,
) -> None:
    """Emit via ``sink._log`` or append an ``Event`` (full or compact) to ``state.events``."""
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    if full_event:
        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )
        return
    events.append(
        Event(
            code=code,
            summary=summary,
            details=details,
            turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
        )
    )


def shared_log_event_dict_fallback(
    sink: Any,
    actor: str,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    log_method: str = "_log",
) -> None:
    """Log via ``sink._log`` or ``sink.log_event``, falling back to a dict entry in ``state.events``."""
    payload = dict(details)
    if log_method == "log_event":
        log_fn = getattr(sink, "log_event", None)
        if callable(log_fn):
            log_fn(kind, message, actor=actor, **payload)
            return
    else:
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(actor, kind, message, payload)
            return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            {
                "kind": kind,
                "actor": actor,
                "message": message,
                "details": payload,
            }
        )


def shared_emit_event_safe_log_or_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    actor_keys: tuple[str, ...] = (),
    try_emit_or_record: bool = False,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    read_turn_sequence_from_details: bool = False,
) -> None:
    """Emit an event trying ``emit_event``/``record_event``, ``_log``, ``Event``, then dict fallback."""
    payload = dict(details)
    if try_emit_or_record:
        emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
        if callable(emit):
            try:
                emit(code, payload)
                return
            except TypeError:
                pass
    resolved_actor = actor
    if resolved_actor is None:
        val: Any = ""
        for key in actor_keys:
            val = payload.get(key)
            if val:
                break
        resolved_actor = str(val or "")
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        try:
            log_fn(resolved_actor, code, summary, payload)
            return
        except Exception:
            pass
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    try:
        if read_turn_sequence_from_details:
            fallback_ts = turn_sequence_fn(sink) if turn_sequence_fn is not None else 0
            turn_seq = int(payload.get("turn_sequence") or fallback_ts)
        elif turn_sequence_fn is not None:
            turn_seq = turn_sequence_fn(sink)
        else:
            turn_seq = 0
        events.append(
            Event(
                code=code,
                summary=summary,
                details=payload,
                turn_sequence=turn_seq,
            )
        )
        return
    except Exception:
        pass
    events.append({"code": code, "summary": summary, "details": payload})


def shared_shuffle_library_in_place(
    sink: Any,
    seat: str,
    *,
    seed_fn: Callable[[Any, list[Any]], Any],
    pstate_override: Any = None,
    skip_if_len_le_one: bool = False,
    try_engine_or_sink_method: bool = False,
    rng_order: str = "sink_then_state",
) -> bool:
    """Shuffle ``seat``'s library list in place, preserving RNG lookup order and list identity."""
    state = shared_resolve_state_87928090(sink)
    pstate = pstate_override if pstate_override is not None else (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return False
    library = zones.get("library")
    if not isinstance(library, list):
        return False
    if skip_if_len_le_one and len(library) <= 1:
        return True
    if try_engine_or_sink_method:
        engine = getattr(sink, "engine", None)
        shuffle_fn = (
            getattr(engine, "shuffle_library", None)
            if engine is not None
            else getattr(sink, "shuffle_library", None)
        )
        if callable(shuffle_fn):
            try:
                shuffle_fn(seat)
                return True
            except Exception:
                pass
    if rng_order == "state":
        rng = getattr(state, "rng", None)
    elif rng_order == "sink":
        rng = getattr(sink, "rng", None)
    elif rng_order == "sink_then_engine":
        rng = getattr(sink, "rng", None)
        if rng is None:
            engine = getattr(sink, "engine", None)
            rng = getattr(engine, "rng", None) if engine is not None else None
    else:
        rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and callable(getattr(rng, "shuffle", None)):
        rng.shuffle(library)
        return True
    random.Random(seed_fn(state, library)).shuffle(library)
    return True


def shared_draw_one_card_top_via_move(
    sink: Any,
    player_id: str,
    move_fn: Callable[[Any, Any], Any],
    *,
    resolve_state: bool = True,
) -> str | None:
    """Draw the top card (``library[-1]``) by delegating its transition to ``move_fn(sink, card)``."""
    state = shared_resolve_state_87928090(sink) if resolve_state else sink.state
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return None
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    oid = library[-1]
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is None:
        return None
    move_fn(sink, card)
    return str(card.ref)


def shared_next_token_object_id_from_len(state: Any, prefix: str) -> str:
    """Return the next unused ``{prefix}_{seq}`` id starting at ``len(state.cards) + 1``."""
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    while f"{prefix}_{seq}" in cards:
        seq += 1
    return f"{prefix}_{seq}"


def shared_append_state_event(
    state: Any,
    *,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    actor: str | None,
    active_player: str | None,
    phase: str,
    step: str,
    turn_sequence: int,
    visibility: list[str] | None = None,
    changed_objects: list[str] | None = None,
) -> None:
    """Append a typed ``Event`` with ``event_id = len(state.events) + 1`` directly to ``state.events``."""
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    kwargs: dict[str, Any] = {
        "event_id": len(events) + 1,
        "revision": int(getattr(state, "revision", 0) or 0),
        "turn_sequence": turn_sequence,
        "active_player": active_player,
        "phase": phase,
        "step": step,
        "actor": actor,
        "code": code,
        "summary": summary,
        "details": dict(details),
    }
    if visibility is not None:
        kwargs["visibility"] = visibility
    if changed_objects is not None:
        kwargs["changed_objects"] = changed_objects
    events.append(Event(**kwargs))


def shared_draw_cards_from_library(
    sink: Any,
    seat: str,
    count: int,
    *,
    try_sink_draw_cards: bool = False,
    resolve_state: bool = True,
    set_zone: bool = True,
    set_controller: bool = True,
    setdefault_hand: bool = False,
    add_to_hand_fn: Callable[[Any, str, Any], Any] | None = None,
    return_refs_tuple: bool = False,
) -> int | tuple[str, ...]:
    """Draw up to ``count`` cards from the front of ``seat``'s library (``pop(0)``)."""
    empty: int | tuple[str, ...] = () if return_refs_tuple else 0
    if count <= 0:
        return empty
    if try_sink_draw_cards:
        draw_fn = getattr(sink, "draw_cards", None)
        if callable(draw_fn):
            try:
                draw_fn(seat, count)
                return count
            except Exception:
                pass
    state = shared_resolve_state_87928090(sink) if resolve_state else sink.state
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return empty
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") if set_zone or not try_sink_draw_cards else zones.get("library", [])
    if not isinstance(library, list):
        return empty
    hand = zones.setdefault("hand", []) if setdefault_hand else zones.get("hand", [])
    cards = getattr(state, "cards", None) or {}
    drawn_refs: list[str] = []
    drawn_count = 0
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid) if set_zone else None
        if card is not None:
            card.zone = "hand"
            if set_controller:
                card.controller = seat
            drawn_refs.append(str(getattr(card, "ref", oid)))
        elif return_refs_tuple:
            drawn_refs.append(str(oid))
        if add_to_hand_fn is not None:
            add_to_hand_fn(pstate, "hand", oid)
        else:
            hand.append(oid)
        drawn_count += 1
    return tuple(drawn_refs) if return_refs_tuple else drawn_count


def shared_draw_cards_via_move(
    sink: Any,
    seat: str,
    count: int,
    *,
    move_fn: Callable[[Any, Any], Any],
    from_end: bool = True,
    card_lookup_fn: Callable[[Any, str], Any] | None = None,
    resolve_state: bool = True,
    return_refs_list: bool = False,
    break_on_falsy_move: bool = False,
) -> int | list[str]:
    """Draw up to ``count`` cards by delegating each transition to ``move_fn(sink, card)``."""
    empty: int | list[str] = [] if return_refs_list else 0
    if count <= 0:
        return empty
    state = shared_resolve_state_87928090(sink) if resolve_state else sink.state
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return empty
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return empty
    library = zones.get("library")
    if not isinstance(library, list):
        return empty
    cards = getattr(state, "cards", None) or {}
    drawn_refs: list[str] = []
    drawn_count = 0
    for _ in range(count):
        if not library:
            break
        oid = library[-1] if from_end else library[0]
        card = cards.get(oid)
        if card is None and card_lookup_fn is not None:
            card = card_lookup_fn(state, str(oid))
        if card is None:
            library.pop() if from_end else library.pop(0)
            continue
        moved = move_fn(sink, card)
        if break_on_falsy_move and not moved:
            break
        if return_refs_list:
            drawn_refs.append(str(getattr(card, "ref", oid)))
        drawn_count += 1
    return drawn_refs if return_refs_list else drawn_count
