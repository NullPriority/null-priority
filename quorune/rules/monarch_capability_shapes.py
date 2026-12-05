from __future__ import annotations

"""Capability closure for fixed controller monarch designation."""

from typing import Any, Iterable, Mapping, Sequence

from ..compiler.monarch_templates import MONARCH_MECHANIC
from ..native_rules import native
from ..replacement.immutable import FrozenMap


MONARCH_DESIGNATION_CAPABILITY = "variant.monarch.designate"

OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY = "trigger.upkeep.opponent_monarch_fixed_token"
OPPONENT_MONARCH_UPKEEP_FIELD = "opposing_active_monarch"
OPPONENT_MONARCH_UPKEEP_DEPENDENCIES = (
    OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY, MONARCH_DESIGNATION_CAPABILITY,
    "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def opponent_monarch_upkeep_condition():
    from .cumulative_object_upkeep import CONTROLLER_UPKEEP

    return {"all": [*CONTROLLER_UPKEEP["all"],
                    {"field": OPPONENT_MONARCH_UPKEEP_FIELD, "op": "eq", "value": True}]}


def opponent_monarch_condition_holds(host, condition, controller):
    if not native.monarch_upkeep_leaf_is_closed(condition, OPPONENT_MONARCH_UPKEEP_FIELD):
        raise ValueError("Opponent monarch upkeep requires its complete public designation predicate")
    return native.opposing_active_monarch(controller, host.state.monarch, host.active_seats)


def opponent_monarch_upkeep_dependencies(program):
    from ..fixed_token_production import fixed_token_effect_shape_is_closed
    from .token_creation_capability_shapes import token_definition_payload_dependencies

    if (OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY not in program.capability_dependencies
            and not native.contains_monarch_upkeep_leaf(program.event_condition, OPPONENT_MONARCH_UPKEEP_FIELD)):
        return ()
    if (not native.closed_monarch_upkeep_token_program(program)
            or FrozenMap(program.event_condition or {}) != FrozenMap(opponent_monarch_upkeep_condition())):
        raise ValueError("Opponent monarch token requires the complete intervening controller upkeep")
    effect = program.effects[0]
    if not fixed_token_effect_shape_is_closed(effect) or not native.single_ordinary_monarch_creature_token(effect):
        raise ValueError("Opponent monarch upkeep requires one ordinary controller-created creature token")
    dependencies = token_definition_payload_dependencies(effect)
    if not dependencies:
        raise ValueError("Opponent monarch upkeep requires the independent compiled token owner")
    return (*OPPONENT_MONARCH_UPKEEP_DEPENDENCIES, *dependencies)


def recheck_opponent_monarch_upkeep(host, program, context, controller):
    if (not opponent_monarch_upkeep_dependencies(program)
            or not native.opposing_monarch_upkeep_occurrence(context, controller, host.active_seats)):
        raise ValueError("Opponent monarch upkeep lost its original occurrence or controller")
    return native.opposing_active_monarch(controller, host.state.monarch, host.active_seats)



def fixed_monarch_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Recognize only the compiler-owned controller designation shape."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        MONARCH_MECHANIC not in mechanics
        or target_schema is not None
        or len(effects) != 1
    ):
        return ()
    effect = effects[0]
    if not native.closed_monarch_designation_effect(effect):
        return ()
    return (MONARCH_DESIGNATION_CAPABILITY,)


def is_closed_fixed_monarch_program(program) -> bool:
    required = fixed_monarch_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and set(required) <= set(program.capability_dependencies)


__all__ = [
    "MONARCH_DESIGNATION_CAPABILITY",
    "fixed_monarch_node_capabilities",
    "is_closed_fixed_monarch_program",
]
