"""Canonical event emission and logging helpers for ``quorune.semantic_runtime``.

Replaces the retired event/logging helper bucket with cohesive,
mechanic-named helpers that preserve exact ``Event`` vs dict fallback
contracts, ``importance``, ``visibility``, ``changed_objects``,
``changed_players``, and ``event_sequence`` increments.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from ..entity_models import Event
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

_OMIT: Any = object()


def _resolve_event_actor(
    actor: str | None,
    details: Mapping[str, Any],
    actor_keys: tuple[str, ...],
    *,
    cast_str: bool = False,
) -> str | None:
    if actor is not None or not actor_keys:
        return actor
    found: Any = None
    for key in actor_keys:
        found = details.get(key)
        if found:
            break
    if cast_str:
        return str(found) if found is not None else None
    return str(found or "")


def _append_minimal_event(
    state: Any,
    code: str,
    summary: str,
    payload: dict[str, Any],
    *,
    require_events_list: bool = True,
    cast_turn_sequence: bool = False,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    increment_event_sequence: bool = False,
    default_turn_sequence: int = 0,
) -> None:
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


def log_minimal_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    cast_turn_sequence: bool = False,
    require_events_list: bool = True,
) -> None:
    """Log via ``sink._log`` or append a minimal ``Event`` to the resolved state."""
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, payload)
        return
    state = shared_resolve_state_87928090(sink)
    _append_minimal_event(
        state,
        code,
        summary,
        payload,
        require_events_list=require_events_list,
        cast_turn_sequence=cast_turn_sequence,
        turn_sequence_fn=turn_sequence_fn,
    )


def log_sink_state_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] | None = None,
    cast_turn_sequence: bool = False,
    increment_event_sequence: bool = False,
    default_turn_sequence: int = 0,
) -> None:
    """Log via ``sink._log`` or append a minimal ``Event`` directly to ``sink.state``."""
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
    _append_minimal_event(
        sink.state,
        code,
        summary,
        payload,
        require_events_list=True,
        cast_turn_sequence=cast_turn_sequence,
        increment_event_sequence=increment_event_sequence,
        default_turn_sequence=default_turn_sequence,
    )


def log_event_with_id(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    event_id_mode: Literal["int", "code_dash", "evt_underscore"] = "code_dash",
    revision_mode: Literal["state", "next_id", "state_or_next_id"] = "state",
    active_player_mode: Literal["or_actor", "or_active_seat_or_actor", "raw"] = "or_actor",
    turn_sequence_fn: Callable[[Any], int] | None = None,
    turn_seq_arg: Literal["state", "sink"] = "state",
    default_phase: str = "main",
    default_step: str = "main",
    check_log_event: bool = False,
) -> None:
    """Log via ``sink._log`` (and optionally ``log_event``) or append a numbered ``Event``."""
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
    if revision_mode == "next_id":
        revision = next_id
    elif revision_mode == "state_or_next_id":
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


def emit_log_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    actor_from_details_keys: tuple[str, ...] = (),
    cast_actor_str: bool = False,
    changed_objects: Sequence[str] | None = _OMIT,
    changed_players: Sequence[str] | None = _OMIT,
    importance: int | None = None,
    omit_none_changed: bool = False,
    fallback_on_type_error: bool = False,
) -> None:
    """Emit an event via ``sink._log``, forwarding only requested metadata kwargs."""
    log_fn = getattr(sink, "_log", None)
    if not callable(log_fn):
        return
    resolved_actor = _resolve_event_actor(actor, details, actor_from_details_keys, cast_str=cast_actor_str)
    payload = dict(details)
    kwargs: dict[str, Any] = {}
    if importance is not None:
        kwargs["importance"] = importance
    if changed_objects is not _OMIT and (not omit_none_changed or changed_objects is not None):
        kwargs["changed_objects"] = list(changed_objects) if changed_objects is not None else []
    if changed_players is not _OMIT and (not omit_none_changed or changed_players is not None):
        kwargs["changed_players"] = list(changed_players) if changed_players is not None else []
    if fallback_on_type_error and kwargs:
        try:
            log_fn(resolved_actor, code, summary, payload, **kwargs)
        except TypeError:
            log_fn(resolved_actor, code, summary, payload)
    else:
        log_fn(resolved_actor, code, summary, payload, **kwargs)


def emit_log_or_record_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    actor_from_details_keys: tuple[str, ...] = (),
    changed_players: Sequence[str] | None = None,
) -> None:
    """Emit via ``sink._log``, falling back to ``sink.record_event`` when absent."""
    resolved_actor = _resolve_event_actor(actor, details, actor_from_details_keys)
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(resolved_actor, code, summary, payload)
        return
    record = getattr(sink, "record_event", None)
    if callable(record):
        record(code, summary, details, changed_players=list(changed_players or ()))


def emit_log_with_annotation(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    changed_players: Sequence[str] | None = None,
    include_summary: bool = False,
    include_players: bool = False,
    always_annotate: bool = False,
) -> None:
    """Emit via ``sink._log`` and append a structured entry to ``state.annotations``."""
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    logged = False
    if callable(log_fn):
        log_fn(actor, code, summary, payload)
        logged = True
    if always_annotate or not logged:
        state = shared_resolve_state_87928090(sink)
        annotations = getattr(state, "annotations", None)
        if isinstance(annotations, list):
            entry: dict[str, Any] = {
                "code": code,
                "actor": actor,
                "details": payload,
            }
            if include_summary:
                entry["summary"] = summary
            if include_players:
                entry["changed_players"] = list(changed_players or ())
            annotations.append(entry)


def build_and_append_event(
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


def emit_event_with_fallback(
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


def log_event_dict_fallback(
    sink: Any,
    actor: str,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    log_method: Literal["_log", "log_event"] = "_log",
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


def emit_event_safe_log_or_event(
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
    resolved_actor = _resolve_event_actor(actor, payload, actor_keys)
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


def append_state_event(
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


__all__ = [
    "append_state_event",
    "build_and_append_event",
    "emit_event_safe_log_or_event",
    "emit_event_with_fallback",
    "emit_log_event",
    "emit_log_or_record_event",
    "emit_log_with_annotation",
    "log_event_dict_fallback",
    "log_event_with_id",
    "log_minimal_event",
    "log_sink_state_event",
]
