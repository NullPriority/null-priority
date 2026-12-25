"""Shared helpers for R-dup-5 rule clusters."""

from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Sequence

_NATIVE_VALUE_ERRORS = (ValueError, TypeError, KeyError)


def call_native(fn: Callable[..., Any], error_cls: type[Exception], *args: Any) -> Any:
    try:
        return fn(*args)
    except _NATIVE_VALUE_ERRORS as exc:
        raise error_cls(str(exc)) from exc


def is_closed_native_program(runtime_dependencies_fn: Callable[[Any], Any], program: Any) -> bool:
    try:
        required = runtime_dependencies_fn(program)
    except _NATIVE_VALUE_ERRORS:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def is_closed_typed_program(
    runtime_dependencies_fn: Callable[[Any], Any],
    program: Any,
    *,
    exceptions: tuple[type[BaseException], ...] = (TypeError, ValueError),
) -> bool:
    try:
        required = runtime_dependencies_fn(program)
    except exceptions:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def is_closed_node_capabilities_program(
    node_capabilities_fn: Callable[..., Any],
    program: Any,
) -> bool:
    required = node_capabilities_fn(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    return bool(required) and set(required) <= set(program.capability_dependencies)


def controller_upkeep_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "upkeep"},
        ]
    }


def single_effect_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    mechanic: str,
    payload_dependencies_fn: Callable[[Mapping[str, Any]], Any],
    capabilities: tuple[str, ...] | None = None,
    exceptions: tuple[type[BaseException], ...] = (TypeError, ValueError),
    casefold: bool = False,
) -> tuple[str, ...]:
    mechanics = {str(v).casefold() for v in mechanic_ids} if casefold else mechanic_ids
    key = mechanic.casefold() if casefold else mechanic
    if target_schema is not None or len(effects) != 1 or key not in mechanics:
        return ()
    try:
        result = payload_dependencies_fn(effects[0])
    except exceptions:
        return ()
    return result if capabilities is None else capabilities


def match_single_upkeep_effect(
    effects: Sequence[Mapping[str, Any]], event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None, mechanic_ids: Iterable[str],
    *, mechanic: str, expected_condition: Mapping[str, Any], casefold: bool = True,
) -> Mapping[str, Any] | None:
    mechanics = {str(v).casefold() for v in mechanic_ids} if casefold else mechanic_ids
    if (mechanic not in mechanics or len(effects) != 1
            or target_schema is not None or dict(event_condition or {}) != expected_condition):
        return None
    return effects[0]


def fixed_mana_upkeep_node_capabilities(
    effects: Sequence[Mapping[str, Any]], event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None, mechanic_ids: Iterable[str],
    *, mechanic: str, op: str, cost_key: str,
    expected_condition: Mapping[str, Any], capability: str, require_nonzero: bool,
) -> tuple[str, ...]:
    effect = match_single_upkeep_effect(
        effects, event_condition, target_schema, mechanic_ids,
        mechanic=mechanic, expected_condition=expected_condition,
    )
    if effect is None:
        return ()
    cost = effect.get(cost_key)
    from ..fixed_mana_abilities import MANA_COST_KEYS

    if (set(effect) != {"op", "player", "source", cost_key} or effect.get("op") != op
            or effect.get("player") != "$controller" or effect.get("source") != "$source"
            or not isinstance(cost, Mapping) or set(cost) != set(MANA_COST_KEYS)
            or any(type(v) is not int or v < 0 for v in cost.values())
            or (require_nonzero and not any(cost.values()))):
        return ()
    return (capability,)


def intervening_echo_runtime_dependencies(
    program: Any, *, template_id: str, uses_effect: Callable[[Mapping[str, Any]], bool],
    node_capabilities: Callable[..., tuple[str, ...]], error_message: str,
) -> tuple[str, ...]:
    marked = program.provenance.get("template_id") == template_id
    if not marked and not any(uses_effect(effect) for effect in program.effects):
        return ()
    required = node_capabilities(
        effects=program.effects, event_condition=program.event_condition,
        target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not marked or not required
            or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.cost_schema is not None or program.handlers
            or "intervening_condition" not in program.coverage):
        raise ValueError(error_message)
    return required


def decode_closed_intent(
    value: Any,
    fields: set[str] | frozenset[str],
    intent_cls: type[Any],
    error_message: str,
) -> Any:
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ValueError(error_message)
    return intent_cls(**value).identity()
