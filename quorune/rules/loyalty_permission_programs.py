"""Exact end-step loyalty absence and a resolving player's additional use."""

from collections.abc import Mapping

from ..loyalty_permission_history import planeswalker_loyalty_paid_this_turn
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects

LOYALTY_HISTORY_CAPABILITY = "activation.loyalty.planeswalker_payment_history"
ADDITIONAL_USE_CAPABILITY = "activation.permission.additional_planeswalker_loyalty_use"
LOYALTY_ABSENCE_CAPABILITY = "trigger.condition.no_planeswalker_loyalty_activation"
ADDITIONAL_USE_OPERATION = "grant_additional_planeswalker_loyalty_use"
LOYALTY_ABSENCE_FIELD = "no_planeswalker_loyalty_activation_v1"
LOYALTY_ABSENCE_MECHANIC = "no-planeswalker-loyalty-activation"
ADDITIONAL_USE_MECHANIC = "additional-planeswalker-loyalty-use"
ADDITIONAL_USE_TEXT = (
    "For each planeswalker you control, you may activate one of its loyalty abilities once this turn "
    "as though none of its loyalty abilities have been activated this turn."
)
SHARED_USAGE_CAPABILITY = "activation.loyalty.committed_usage"

_LOSE_TWO = {"op": "lose_life", "player": "$controller", "amount": 2}
_ABSENCE = {"field": LOYALTY_ABSENCE_FIELD, "op": "eq", "value": True}


def loyalty_absence_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "end_step"},
        {"field": "player", "op": "eq", "value": "$source.controller"},
        dict(_ABSENCE),
    ]}


def absent_planeswalker_loyalty_value(host, leaf, context, controller):
    if FrozenMap(leaf) != FrozenMap(_ABSENCE):
        raise ValueError("Expected a complete end-step loyalty absence query")
    if context.get("step") != "end_step" or context.get("player") != controller:
        return None
    return planeswalker_loyalty_paid_this_turn(host.state, controller) is False


def recheck_loyalty_absence(host, program, context, controller):
    if (context.get("event") != "step.begin" or context.get("intervening_condition_controller") != controller
            or not loyalty_absence_dependencies(program)):
        raise ValueError("End-step loyalty absence lost the original trigger controller")
    return absent_planeswalker_loyalty_value(host, _ABSENCE, context, controller) is True


def uses_loyalty_absence(value):
    if isinstance(value, Mapping):
        return (value.get("field") == LOYALTY_ABSENCE_FIELD
                or any(uses_loyalty_absence(child) for child in value.values()))
    return isinstance(value, (tuple, list)) and any(uses_loyalty_absence(child) for child in value)


LOYALTY_ABSENCE_DEPENDENCIES = (
    LOYALTY_ABSENCE_CAPABILITY, LOYALTY_HISTORY_CAPABILITY, "life.change.effect",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def loyalty_absence_dependencies(program):
    if not (LOYALTY_ABSENCE_CAPABILITY in program.capability_dependencies
            or LOYALTY_ABSENCE_MECHANIC in program.coverage or uses_loyalty_absence(program.event_condition)):
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or not {"intervening_condition", LOYALTY_ABSENCE_MECHANIC} <= set(program.coverage)
            or FrozenMap(program.event_condition) != FrozenMap(loyalty_absence_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or tuple(FrozenMap(value) for value in program.effects) != (FrozenMap(_LOSE_TWO),)):
        raise ValueError("End-step loyalty absence requires the original fixed life loss and recheck")
    return LOYALTY_ABSENCE_DEPENDENCIES


def additional_loyalty_effect(player="$controller"):
    return {"op": ADDITIONAL_USE_OPERATION, "schema_version": 1, "player": player}


def validate_bound_additional_loyalty(effect, actor):
    payload = {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
    if type(payload.get("schema_version")) is not int or FrozenMap(payload) != FrozenMap(additional_loyalty_effect(player=actor)):
        raise ValueError("Additional loyalty must grant exactly one use to its resolving controller")


def additional_loyalty_node_capabilities(*, effects, target_schema, active_zone, cost_schema, mechanics):
    if (active_zone != "battlefield" or target_schema is not None or ADDITIONAL_USE_MECHANIC not in mechanics
            or tuple(FrozenMap(value) for value in effects) != (FrozenMap(additional_loyalty_effect()),)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..abilities import parse_activated_abilities

    ability, = parse_activated_abilities(
        card_name="Additional loyalty permission", oracle_text="{4}, {T}: " + ADDITIONAL_USE_TEXT,
    )
    if FrozenMap(activated_ability_cost(ability)) != FrozenMap(cost_schema or {}):
        return ()
    return (ADDITIONAL_USE_CAPABILITY, LOYALTY_HISTORY_CAPABILITY, SHARED_USAGE_CAPABILITY)


def additional_loyalty_program_dependencies(program):
    if not (ADDITIONAL_USE_CAPABILITY in program.capability_dependencies or ADDITIONAL_USE_MECHANIC in program.coverage
            or any(value.get("op") == ADDITIONAL_USE_OPERATION
                   for value in nested_effects((program.effects, program.handlers, program.target_schema)))):
        return ()
    required = additional_loyalty_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        active_zone=program.active_zone, cost_schema=program.cost_schema, mechanics=program.coverage,
    )
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or program.provenance.get("granted_only")
            or len(program.handlers) != 1 or len(abilities) != 1):
        raise ValueError("Additional loyalty requires its exact nonmana activation and resolving controller")
    ability, = abilities
    if (ability.builtin_semantic_key != program.key or ability.target_schema is not None
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Additional loyalty lost its ordinary activated ability catalog")
    return required


def is_closed_additional_loyalty_program(program):
    try:
        required = additional_loyalty_program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
