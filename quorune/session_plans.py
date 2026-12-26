from __future__ import annotations

"""Ordered-plan queuing, action-ID expansion, and alias tables for CommanderSession."""

import copy
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .permissions import decision_context_for_capability
from .rules.action_catalog import visible_decision_payload


ACTION_ALIASES = {
    "p": "pass",
    "k": "keep",
    "m": "mulligan",
    "b": "bottom",
    "l": "play_land",
    "c": "cast",
    "x": "activate",
    "atk": "attack",
    "blk": "block",
    "dmg": "assign_damage",
    "r": "resolve",
    "ch": "choose",
    "ord": "order",
    "con": "concede",
}
FIELD_ALIASES = {
    "y": "yield",
    "src": "source",
    "t": "targets",
    "tg": "targets",
    "crd": "card",
    "cs": "cards",
    "atk": "attackers",
    "blk": "blocks",
    "eff": "effects",
    "sem": "semantic_key",
    "n": "note",
}
_AUDIT_KEYS = frozenset({
    "reason",
    "plan",
    "plan_category",
    "confidence",
    "provider",
    "model",
    "model_id",
    "invocation_id",
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "latency_ms",
    "provider_invoked",
    "reasoning_effort",
    "thread_id",
    "thread_handle",
    "thread_label",
    "parent_session_id",
    "invoked_at",
    "estimated_input_tokens",
    "retry_count",
    "automatic",
    "fallback",
    "automatic_fallback",
    "memory_update",
    "provider_identity_verified",
    "model_identity_verified",
    "model_configured",
    "reasoning_effort_configured",
})
_BARE_PLAN_ACTION_IDS = frozenset({"keep", "mulligan", "pass", "concede"})


def load_persisted_plans(path: Path, seats: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
    if not path.exists():
        return {}
    stored_plans = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(stored_plans, Mapping):
        return {}
    pilots = {f"pilot:{seat}" for seat in seats}
    return {
        principal: [
            copy.deepcopy(dict(item))
            for item in items[:64]
            if isinstance(item, Mapping) and item.get("action_id")
        ]
        for principal, items in stored_plans.items()
        if principal in pilots and isinstance(items, list)
    }


def expand_action(response: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    raw = dict(response)
    action = str(raw.pop("action", raw.pop("a", "")))
    action = ACTION_ALIASES.get(action, action)
    if not action:
        raise ValueError("Response needs 'a' or 'action'")
    payload: dict[str, Any] = {}
    for key, value in raw.items():
        payload[FIELD_ALIASES.get(key, key)] = value
    return action, payload


def _is_bare_action_id(value: Any) -> bool:
    return isinstance(value, str) and (value in _BARE_PLAN_ACTION_IDS or ":" in value)


def _catalog_for_capability(capability: Any, context: Mapping[str, Any]) -> list[dict[str, Any]]:
    legal = context.get("legal") or {}
    return list(
        legal.get("actions")
        or context.get("legal_actions")
        or (
            {"id": allowed, "action": allowed}
            for allowed in capability.allowed_actions
        )
    )


def legal_alternatives(capability: Any, context: Mapping[str, Any]) -> list[dict[str, Any]]:
    return copy.deepcopy(_catalog_for_capability(capability, context))


def expand_action_id(
    state: Any,
    permissions: Any,
    principal: str,
    response: Mapping[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    raw = dict(response)
    choices = raw.pop("choices", None)
    if isinstance(choices, Mapping):
        for key, value in choices.items():
            raw.setdefault(str(key), copy.deepcopy(value))
    audit = {key: copy.deepcopy(raw.pop(key)) for key in list(raw) if key in _AUDIT_KEYS}
    action_id = raw.pop("action_id", None)
    if not action_id and isinstance(audit.get("plan"), list) and audit["plan"]:
        first = audit["plan"][0]
        if isinstance(first, Mapping):
            action_id = first.get("action_id")
        elif _is_bare_action_id(first):
            action_id = first
    if not action_id:
        action, payload = expand_action(raw)
        return action, payload, audit
    decision = state.pending_decision
    capability = permissions.capability_for(principal)
    if decision is None or capability is None:
        raise ValueError("No pending decision for action_id")
    actor_key = capability.actor or principal
    context = decision_context_for_capability(decision, capability)
    if principal not in {"analyst", "admin"}:
        context = visible_decision_payload(state, actor_key, context)
    catalog = _catalog_for_capability(capability, context)
    selected = next(
        (item for item in catalog if str(item.get("id")) == str(action_id)),
        None,
    )
    if selected is None:
        raise ValueError(f"Unknown or stale action_id {action_id!r}")
    action = str(selected["action"])
    payload = {
        key: copy.deepcopy(value)
        for key, value in selected.items()
        if key not in {"id", "action", "search_cards"}
    }
    for key, value in raw.items():
        if key not in {"a", "action"}:
            payload[FIELD_ALIASES.get(key, key)] = value
    audit["action_id"] = str(action_id)
    return action, payload, audit


def resolve_future_choices(
    state: Any,
    permissions: Any,
    principal: str,
    planned: dict[str, Any],
    future_choices: Mapping[str, Any],
) -> None:
    decision = state.pending_decision
    capability = permissions.capability_for(principal)
    if decision is None or capability is None:
        raise ValueError("Future choice has no current capability")
    actor = capability.actor or principal
    context = decision_context_for_capability(decision, capability)
    if principal not in {"analyst", "admin"}:
        context = visible_decision_payload(state, actor, context)
    for key, value in future_choices.items():
        if key != "search_card_name":
            planned[str(key)] = copy.deepcopy(value)
            continue
        name = str(value).casefold()
        candidates = list(
            context.get("search_cards")
            or context.get("options")
            or []
        )
        matches = [
            item
            for item in candidates
            if isinstance(item, Mapping)
            and str(item.get("name") or "").casefold() == name
        ]
        if len(matches) != 1:
            raise ValueError(
                f"Future search name {value!r} is not one unique legal candidate"
            )
        planned["search_card"] = str(matches[0]["id"])


def install_plan(
    plans: dict[str, list[dict[str, Any]]],
    principal: str,
    plan: Any,
    *,
    current_action_id: str | None,
) -> None:
    if not isinstance(plan, list):
        return
    actionable: list[dict[str, Any]] = []
    for item in plan:
        if isinstance(item, Mapping) and item.get("action_id"):
            planned = copy.deepcopy(dict(item))
            choices = planned.pop("choices", None)
            if isinstance(choices, Mapping):
                for key, value in choices.items():
                    planned.setdefault(str(key), copy.deepcopy(value))
            actionable.append(planned)
        elif _is_bare_action_id(item):
            actionable.append({"action_id": item})
    if actionable and current_action_id and actionable[0].get("action_id") == current_action_id:
        completed = actionable.pop(0)
        future = completed.get("future_choices")
        if isinstance(future, Mapping):
            actionable.insert(
                0,
                {
                    "action_id": "choose",
                    "future_choices": copy.deepcopy(dict(future)),
                },
            )
    if actionable:
        plans[principal] = actionable


def ordered_plan_continuation_allowed(
    plans: Mapping[str, Sequence[Mapping[str, Any]]],
    state: Any,
    pending_principals: Sequence[str],
    principal: str,
    *,
    before_kind: str | None,
    new_events: Sequence[Any],
) -> bool:
    """Allow only the predeclared choice/resolution inside a fetch plan."""
    queue = plans.get(principal) or []
    if not queue:
        return False
    if any(event.code == "card.draw.private" for event in new_events):
        return False
    pending = state.pending_decision
    if pending and pending.kind in {"search.fetch", "semantic.search"}:
        return (
            list(pending_principals) == [principal]
            and str(queue[0].get("action_id")) == "choose"
        )
    if before_kind in {"search.fetch", "semantic.search"}:
        return (
            not pending_principals
            or list(pending_principals) == [principal]
        )
    return False


def drive_next_task(session: Any, *, full: bool = False) -> dict[str, Any] | None:
    session._require_live_parent()
    for _ in range(64):
        principals = session.pending_principals()
        if not principals:
            session.engine.pump()
            principals = session.pending_principals()
        if not principals:
            return None
        principal = principals[0]
        for planned_principal in list(session.plans):
            if planned_principal != principal:
                # Another actor receiving a decision is a conservative
                # public-state invalidation point.
                session.plans.pop(planned_principal, None)
        queue = session.plans.get(principal) or []
        if not queue:
            return session.packet(principal, full=full)
        planned = dict(queue.pop(0))
        if queue:
            session.plans[principal] = queue
        else:
            session.plans.pop(principal, None)
        future_choices = planned.pop("future_choices", None)
        if (
            isinstance(future_choices, Mapping)
            and str(planned.get("action_id")) != "choose"
        ):
            remainder = session.plans.get(principal) or []
            session.plans[principal] = [
                {
                    "action_id": "choose",
                    "future_choices": copy.deepcopy(dict(future_choices)),
                },
                *remainder,
            ]
        elif isinstance(future_choices, Mapping):
            try:
                session._resolve_future_choices(principal, planned, dict(future_choices))
            except ValueError:
                session.plans.pop(principal, None)
                return session.packet(principal, full=full)
        planned.setdefault("automatic", True)
        planned.setdefault("reason", "Execute a still-legal action from the accepted ordered plan.")
        before_stack = tuple(item.ref for item in session.state.stack)
        before_event_count = len(session.state.events)
        before_kind = session.state.pending_decision.kind if session.state.pending_decision else None
        result = session.act(principal, planned)
        if not result.ok:
            session.plans.pop(principal, None)
            return session.packet(principal, full=full)
        new_events = session.state.events[before_event_count:]
        expected_continuation = session._ordered_plan_continuation_allowed(
            principal,
            before_kind=before_kind,
            new_events=new_events,
        )
        if (
            tuple(item.ref for item in session.state.stack) != before_stack
            and not expected_continuation
            or any(event.code == "card.draw.private" for event in new_events)
        ):
            session.plans.pop(principal, None)
    raise RuntimeError("Ordered plan exceeded 64 automatic actions without yielding")
