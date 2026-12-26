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
from .state_access import (
    current_turn_sequence,
    current_turn_sequence_strict,
    resolve_state as shared_resolve_state_87928090,
)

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


def log_event_with_defaults(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    use_callable_check: bool = False,
    revision_mode: str = "state",
    turn_sequence_fn: Callable[[Any], int] | None = None,
    turn_seq_arg: str = "state",
    validate_turn_seq: bool = False,
    active_player_fn: Callable[[Any], Any] | None = None,
    active_player_fallback_actor: bool = True,
    cast_active_player_str: bool = False,
    empty_actor_as_none: bool = False,
    default_phase: str = "",
    default_step: str = "",
) -> None:
    """Log an event via ``sink._log`` or append an ``Event`` instance to ``state.events``."""
    payload = dict(details)
    if use_callable_check:
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(actor, code, summary, payload)
            return
    elif hasattr(sink, "_log"):
        sink._log(actor, code, summary, payload)
        return
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return

    next_id = len(events) + 1
    if revision_mode == "zero":
        revision = 0
    elif revision_mode == "next_id":
        revision = int(getattr(state, "revision", next_id) or next_id)
    else:
        revision = int(getattr(state, "revision", 0) or 0)

    if turn_sequence_fn is not None:
        turn_seq = turn_sequence_fn(sink if turn_seq_arg == "sink" else state)
    else:
        raw_seq = getattr(state, "turn_sequence", 0)
        if validate_turn_seq and (not isinstance(raw_seq, int) or isinstance(raw_seq, bool)):
            turn_seq = 0
        else:
            turn_seq = raw_seq

    if active_player_fn is not None:
        active_player = active_player_fn(sink)
    elif empty_actor_as_none:
        active_player = getattr(state, "active_player", None) or actor or None
    elif active_player_fallback_actor:
        active_player = getattr(state, "active_player", None) or actor
        if cast_active_player_str:
            active_player = str(active_player)
    else:
        active_player = getattr(state, "active_player", None)

    phase = str(getattr(state, "phase", default_phase) or default_phase)
    step = str(getattr(state, "step", default_step) or default_step)
    event_actor = (actor or None) if empty_actor_as_none else actor
    events.append(
        Event(
            event_id=next_id,
            revision=revision,
            turn_sequence=turn_seq,
            active_player=active_player,
            phase=phase,
            step=step,
            actor=event_actor,
            code=code,
            summary=summary,
            details=payload,
        )
    )


def emit_typed_event(
    sink: Any,
    event_type: str,
    payload: dict[str, Any],
    *,
    use_sink_actor: bool = False,
    turn_sequence_fn: Callable[[Any], int] | None = None,
    dict_fallback_kind: bool = False,
) -> None:
    """Emit ``(event_type, payload)`` via ``emit_event``/``record_event``, ``_log``, or ``state.events``."""
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        if use_sink_actor:
            actor = str(payload.get("controller") or getattr(sink, "actor", "") or "")
        else:
            actor = str(payload.get("controller") or payload.get("caster") or "system")
        try:
            log_fn(actor, event_type, event_type, dict(payload))
            return
        except Exception:
            pass
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            if turn_sequence_fn is not None:
                turn_seq = int(payload.get("turn_sequence") or turn_sequence_fn(sink))
            else:
                turn_seq = int(payload.get("turn_sequence", 0) or 0)
            events.append(
                Event(
                    code=event_type,
                    summary=event_type,
                    details=dict(payload),
                    turn_sequence=turn_seq,
                )
            )
            return
        except Exception:
            pass
        if dict_fallback_kind:
            events.append({"kind": event_type, "type": event_type, "payload": payload})
        else:
            events.append({"code": event_type, "summary": event_type, "details": dict(payload)})


def emit_coded_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    turn_sequence_fn: Callable[[Any], int],
    full_event: bool = False,
) -> None:
    """Emit ``(code, summary, details)`` via ``_log``, ``emit_event``/``record_event``, or ``Event``."""
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        actor = str(details.get("controller") or details.get("player") or "")
        try:
            log_fn(actor, code, summary, dict(details))
            return
        except Exception:
            pass
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(code, dict(details))
            return
        except TypeError:
            pass
    state = shared_resolve_state_87928090(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        if full_event:
            turn_seq = int(details.get("turn_sequence") or turn_sequence_fn(sink))
            actor = str(details.get("controller") or details.get("player") or "") or None
            events.append(
                Event(
                    event_id=len(events) + 1,
                    revision=int(getattr(state, "revision", 0) or 0),
                    turn_sequence=turn_seq,
                    active_player=getattr(state, "active_player", None),
                    phase=str(getattr(state, "phase", "") or ""),
                    step=str(getattr(state, "step", "") or ""),
                    actor=actor,
                    code=code,
                    summary=summary,
                    details=dict(details),
                )
            )
            return
        try:
            events.append(
                Event(
                    code=code,
                    summary=summary,
                    details=dict(details),
                    turn_sequence=turn_sequence_fn(sink),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": code, "summary": summary, "details": dict(details)})


def log_sink_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    copy_details: bool = True,
) -> None:
    """Emit an event via ``sink._log(actor, code, summary, details)`` when callable."""
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details) if copy_details else details)


def log_sink_event_no_copy(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    """Emit an event via ``sink._log`` passing ``details`` without copying."""
    log_sink_event(sink, actor, code, summary, details, copy_details=False)


def log_event_main1_strict(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_event_with_defaults(
        sink, actor, code, summary, details,
        turn_sequence_fn=current_turn_sequence_strict, cast_active_player_str=True,
        default_phase="main1", default_step="main1",
    )


def log_event_raw_active(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_event_with_defaults(
        sink, actor, code, summary, details,
        turn_sequence_fn=current_turn_sequence, active_player_fallback_actor=False,
    )


def log_event_main1(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_event_with_defaults(
        sink, actor, code, summary, details,
        turn_sequence_fn=current_turn_sequence, cast_active_player_str=True,
        default_phase="main1", default_step="main1",
    )


def log_event_main1_callable(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_event_with_defaults(
        sink, actor, code, summary, details,
        use_callable_check=True, turn_sequence_fn=current_turn_sequence,
        cast_active_player_str=True, default_phase="main1", default_step="main1",
    )


def log_event_sink_turn_main(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    log_event_with_defaults(
        sink, actor, code, summary, details,
        revision_mode="next_id", turn_sequence_fn=current_turn_sequence,
        turn_seq_arg="sink", active_player_fallback_actor=False,
        default_phase="main", default_step="main",
    )


def emit_log_or_emit_with_flat_annotation(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    """Emit via ``sink._log``, ``sink._emit``/``sink.emit``, or flat ``sink.state.annotations``."""
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


__all__ = [
    "append_state_event",
    "build_and_append_event",
    "emit_coded_event",
    "emit_event_safe_log_or_event",
    "emit_event_with_fallback",
    "emit_log_event",
    "emit_log_or_emit_with_flat_annotation",
    "emit_log_or_record_event",
    "emit_log_with_annotation",
    "emit_typed_event",
    "log_event_dict_fallback",
    "log_event_main1",
    "log_event_main1_callable",
    "log_event_main1_strict",
    "log_event_raw_active",
    "log_event_sink_turn_main",
    "log_event_with_defaults",
    "log_event_with_id",
    "log_minimal_event",
    "log_sink_event",
    "log_sink_event_no_copy",
    "log_sink_state_event",
]
