from __future__ import annotations

"""Action submission phase helpers and decision/command row builders for CommanderSession."""

import copy
from typing import Any, Mapping, Sequence

from .projection import ProjectionCursor
from .record import authoritative_state_hash, capability_id, semantics_fingerprint
from .sealed_journal import SealedJournal
from .session_plans import legal_alternatives
from .shortcut_priority import SHORTCUT_PRIORITY_FIELD
from .turn_priority_model import PRIORITY_WINDOW_HOLDS_FIELD


_METRIC_KEYS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "latency_ms",
    "estimated_input_tokens",
)
_SELECTED_SINGLE_REF_KEYS = ("card", "source", "search_card")
_SELECTED_MULTI_REF_KEYS = ("cards", "cost_cards", "targets")
_SELECTED_COST_KEYS = ("cost_cards", "payment", "mana", "pay_life", "entry_pay_life")


def observation_provenance(cursor: ProjectionCursor | None) -> dict[str, Any]:
    return {
        "projected_state_hash": cursor.view_hash if cursor else None,
        "observation_revision": cursor.snapshot.get("rev") if cursor and cursor.snapshot else None,
        "observation_base_hash": cursor.view_hash if cursor else None,
    }


def prior_rejected_attempts(
    decisions: Any,
    telemetry: Any,
    decision_id: str | None,
    principal: str,
) -> int:
    if type(decisions) is SealedJournal and decisions.shareable:
        return telemetry.rejected_attempts(decisions, decision_id, principal)
    return sum(
        row.get("decision_id") == decision_id and row.get("principal") == principal and not row.get("accepted")
        for row in decisions
    )


def shuffle_counts(state: Any) -> dict[str, int]:
    return {
        seat: int(player.stats.get("shuffle_count", 0))
        for seat, player in state.players.items()
    }


def _common_audit_fields(source: Mapping[str, Any], *, include_missing_metrics: bool) -> dict[str, Any]:
    reason = source.get("reason")
    plan = source.get("plan")
    metrics = (
        {key: source[key] for key in _METRIC_KEYS if source.get(key) is not None}
        if include_missing_metrics
        else {key: source[key] for key in _METRIC_KEYS if key in source and source[key] is not None}
    )
    return {
        "reason": str(reason)[:180] if reason is not None else None,
        "plan": plan,
        "plan_category": source.get("plan_category") or (
            plan if isinstance(plan, str) else None
        ),
        "confidence": source.get("confidence"),
        "provider": source.get("provider"),
        "model": source.get("model_id", source.get("model")),
        "invocation_id": source.get("invocation_id"),
        "reasoning_effort": source.get("reasoning_effort"),
        "thread_id": source.get("thread_id"),
        "thread_handle": source.get("thread_handle", source.get("thread_id")),
        "thread_label": source.get("thread_label"),
        "parent_session_id": source.get("parent_session_id"),
        "invoked_at": source.get("invoked_at"),
        "provider_invoked": bool(source.get("provider_invoked", False)),
        "provider_identity_verified": bool(source.get("provider_identity_verified", False)),
        "model_identity_verified": bool(source.get("model_identity_verified", False)),
        "model_configured": source.get("model_configured"),
        "reasoning_effort_configured": source.get("reasoning_effort_configured"),
        "metrics": metrics,
        "fallback": source.get("automatic_fallback", source.get("fallback")),
    }


def build_rejected_expansion_row(
    *,
    sequence: int,
    state: Any,
    decision: Any,
    capability: Any,
    principal: str,
    actor: str,
    actor_context: dict[str, Any],
    response: Mapping[str, Any],
    retry_count: int,
    rejection: str,
    current_hash: str,
    cursor: ProjectionCursor | None,
) -> dict[str, Any]:
    return {
        "sequence": sequence,
        "decision_id": decision.decision_id if decision else None,
        "kind": decision.kind if decision else None,
        "role": capability.role,
        "principal": principal,
        "actor": actor,
        "seat": actor if actor in state.players else None,
        "capability_id": capability_id(capability.token),
        "action": None,
        "action_id": response.get("action_id"),
        "payload": {},
        "legal_alternatives": legal_alternatives(capability, actor_context),
        "decision_context": actor_context,
        **_common_audit_fields(response, include_missing_metrics=True),
        "automatic": False,
        "retry_count": retry_count,
        "accepted": False,
        "rejection": rejection,
        "before_state_hash": current_hash,
        "after_state_hash": current_hash,
        "turn": state.turn_sequence,
        "phase": state.phase,
        "step": state.step,
        **observation_provenance(cursor),
    }


def build_decision_row(
    *,
    sequence: int,
    players: Mapping[str, Any],
    decision: Any,
    capability: Any,
    principal: str,
    actor: str,
    action: str,
    payload: Mapping[str, Any],
    actor_context: dict[str, Any],
    audit: Mapping[str, Any],
    retry_count: int,
    accepted: bool,
    rejection: str | None,
    before_hash: str,
    after_hash: str,
    turn: int,
    phase: str,
    step: str,
    cursor: ProjectionCursor | None,
) -> dict[str, Any]:
    return {
        "sequence": sequence,
        "decision_id": decision.decision_id if decision else None,
        "kind": decision.kind if decision else None,
        "role": capability.role,
        "principal": principal,
        "actor": actor,
        "seat": actor if actor in players else None,
        "capability_id": capability_id(capability.token),
        "action": action,
        "action_id": audit.get("action_id"),
        "payload": copy.deepcopy(dict(payload)),
        "legal_alternatives": legal_alternatives(capability, actor_context),
        "decision_context": actor_context,
        **_common_audit_fields(audit, include_missing_metrics=False),
        "automatic": bool(audit.get("automatic", False)),
        "retry_count": max(retry_count, int(audit.get("retry_count", 0))),
        "accepted": accepted,
        "rejection": rejection,
        "before_state_hash": before_hash,
        "after_state_hash": after_hash,
        "turn": turn,
        "phase": phase,
        "step": step,
        **observation_provenance(cursor),
    }


def selected_object_refs(payload: Mapping[str, Any]) -> list[str]:
    selected_refs: list[str] = []
    for key in _SELECTED_SINGLE_REF_KEYS:
        if payload.get(key) is not None:
            selected_refs.append(str(payload[key]))
    for key in _SELECTED_MULTI_REF_KEYS:
        selected_refs.extend(str(value) for value in payload.get(key) or [])
    return list(dict.fromkeys(selected_refs))


def build_command_row(
    *,
    sequence: int,
    client_command_id: str | None,
    decision: Any,
    principal: str,
    actor: str,
    audit: Mapping[str, Any],
    capability: Any,
    action: str,
    payload: Mapping[str, Any],
    priority_window_holds: Mapping[str, Any] | None,
    shortcut_priority: Any | None,
    before_hash: str,
    after_hash: str,
    before_shuffles: dict[str, int],
    after_shuffles: dict[str, int],
    semantics: Any,
    programs_used: list[dict[str, Any]],
    card_programs_used: Any,
) -> dict[str, Any]:
    registry_fingerprint = semantics_fingerprint(semantics)
    return {
        "sequence": sequence,
        "command_id": f"C{sequence}",
        "client_command_id": client_command_id,
        "decision_id": decision.decision_id if decision else None,
        "principal": principal,
        "actor": actor,
        "execution": (
            "planned_automatic"
            if audit.get("automatic")
            else "external_decision"
        ),
        "action_template_id": audit.get("action_id"),
        "capability_id": capability_id(capability.token),
        "action": action,
        "payload": copy.deepcopy(dict(payload)),
        "normalized_payload": copy.deepcopy(dict(payload)),
        **({PRIORITY_WINDOW_HOLDS_FIELD: {seat: holds.to_dict() for seat, holds in priority_window_holds.items()}}
            if priority_window_holds else {}),
        **({SHORTCUT_PRIORITY_FIELD: shortcut_priority.to_dict()} if shortcut_priority else {}),
        "selected_object_refs": selected_object_refs(payload),
        "targets": copy.deepcopy(list(payload.get("targets") or [])),
        "modes": copy.deepcopy(list(payload.get("modes") or [])),
        "x": payload.get("x"),
        "selected_costs": {
            key: copy.deepcopy(payload[key])
            for key in _SELECTED_COST_KEYS
            if key in payload
        },
        "before_state_hash": before_hash,
        "after_state_hash": after_hash,
        "rng": {
            "shuffle_counts_before": before_shuffles,
            "shuffle_counts_after": after_shuffles,
            "consumed": before_shuffles != after_shuffles,
            "results": {
                seat: after_shuffles[seat]
                for seat in after_shuffles
                if after_shuffles[seat] != before_shuffles.get(seat)
            },
        },
        "semantics_fingerprint": registry_fingerprint,
        "semantics": {
            "registry_schema_version": 1,
            "registry_hash": registry_fingerprint,
            "programs_used": programs_used,
            "card_program_schema_version": 2,
            "card_programs_used": card_programs_used,
        },
        "continuation": (
            {
                "kind": decision.kind,
                "semantic_frame": copy.deepcopy(
                    decision.continuation.get("semantic_frame")
                ),
            }
            if decision and decision.kind.startswith("semantic.")
            else None
        ),
    }


def verify_rejected_rollback(
    engine: Any,
    principal: str,
    capability: Any,
    *,
    before_hash: str,
    after_hash: str,
    original_priority: str | None,
) -> None:
    restored = engine.permissions.capability_for(principal)
    if (after_hash != before_hash or engine.state.priority_player != original_priority
            or restored is None or restored.token != capability.token):
        from .errors import StateInvariantError

        raise StateInvariantError("Rejected command did not restore the original decision")


def should_stop_plan(
    state: Any,
    pending_principals: Sequence[str],
    principal: str,
    *,
    before_stack_items: Sequence[Any],
    new_events: Sequence[Any],
    expected_continuation: bool,
) -> bool:
    return (
        tuple(item.ref for item in state.stack) != tuple(before_stack_items)
        and not expected_continuation
        or any(event.code == "card.draw.private" for event in new_events)
        or (state.pending_decision is not None and principal not in pending_principals)
    )


def current_state_hash(state: Any) -> str:
    return authoritative_state_hash(state)
