"""Draw to a fixed hand threshold at the original controller's end step."""

from collections.abc import Mapping

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..replacement.immutable import FrozenMap, immutable_fingerprint
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "trigger.condition.controller_end_step_hand_refill"
TEMPLATE = "controller-end-step-hand-refill-v1"
_SCHEDULED_TEMPLATE = "fixed-typed-effect-step-trigger-v1"
FIELD = "controller_end_step_hand_refill"
MAXIMUM_LIMIT = 20
DEPENDENCIES = (
    CAPABILITY,
    "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)


def hand_condition(limit):
    if type(limit) is not int or not 1 <= limit <= MAXIMUM_LIMIT:
        raise ValueError("End-step hand refill requires a bounded positive integer limit")
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST, amount=limit - 1,
    )


def effect(limit):
    hand_condition(limit)
    return {"op": "draw", "player": "$controller", FIELD: {"schema_version": 1, "limit": limit}}


def _effect_limit(raw):
    spec = raw.get(FIELD)
    if not isinstance(spec, Mapping) or type(spec.get("schema_version")) is not int:
        raise ValueError("Invalid end-step hand refill descriptor")
    limit = spec.get("limit")
    if FrozenMap(raw) != FrozenMap(effect(limit)):
        raise ValueError("Invalid end-step hand refill instruction")
    return limit


def event_condition(limit):
    return {"all": [
        {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "end_step"},
        ]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
         "op": "truthy", "value": True, "condition": hand_condition(limit).to_dict()},
    ]}


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or len(effects) != 1 or FIELD not in effects[0]:
        return ()
    try:
        _effect_limit(effects[0])
    except ValueError:
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if not (contains_nested_key((program.effects, program.handlers), FIELD)
            or CAPABILITY in program.capability_dependencies):
        return ()
    if (program.event != "step.begin" or program.active_zone != "battlefield"
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.destination is not None or program.trigger_limit is not None or program.requires_arbiter
            or program.provenance.get("template_id") != _SCHEDULED_TEMPLATE
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or len(program.effects) != 1):
        raise ValueError("End-step hand refill requires one original untargeted trigger")
    limit = _effect_limit(program.effects[0])
    if immutable_fingerprint(program.event_condition) != immutable_fingerprint(event_condition(limit)):
        raise ValueError("End-step hand refill must share its exact intervening threshold")
    return DEPENDENCIES


def bind_refill(host, item, raw):
    limit = _effect_limit(raw)
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    controller = item.controller
    source = item.source_object_id
    logical = context.get("source_logical_object_id")
    prefix = f"{source}@"
    epoch = logical.removeprefix(prefix) if isinstance(logical, str) and logical.startswith(prefix) else ""
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or not program_dependencies(program)
            or FrozenMap(program.effects[0]) != FrozenMap(raw)
            or item.kind != "triggered_ability" or "copied_from_stack" in context or item.targets
            or context.get("currently_resolving") is not True
            or (context.get("event"), context.get("phase"), context.get("step"), context.get("source_zone"))
                != ("step.begin", "ending", "end_step", "battlefield")
            or controller not in host.active_seats or context.get("player") != controller
            or context.get("intervening_condition_controller") != controller
            or not isinstance(source, str) or not source or not epoch.isascii() or not epoch.isdecimal()
            or immutable_fingerprint(context.get("intervening_condition")) != immutable_fingerprint(event_condition(limit))):
        raise ValueError("End-step hand refill lost its original authenticated trigger")
    count = limit - len(host.state.players[controller].zones["hand"])
    return {"op": "draw", "player": controller, "count": count, "private": True} if count > 0 else None
