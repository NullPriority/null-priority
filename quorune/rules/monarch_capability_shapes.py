from __future__ import annotations
from .rdup_5_common import is_closed_node_capabilities_program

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



CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY = "trigger.upkeep.monarch_create_gingerbrute_token"
CONTROLLER_MONARCH_UPKEEP_FIELD = "controller_is_active_monarch"
CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES = (
    CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY, MONARCH_DESIGNATION_CAPABILITY,
    "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.event.normalized_public_action", "token.creation.fixed_definition",
)


def controller_monarch_upkeep_condition():
    """Every upkeep is eligible, independent of the controller of the active turn."""
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": CONTROLLER_MONARCH_UPKEEP_FIELD, "op": "eq", "value": True},
    ]}


def _active_monarch(host, controller):
    return (type(controller) is str and controller in host.active_seats
            and host.state.monarch == controller)


def controller_monarch_condition_holds(host, condition, controller):
    if not native.monarch_upkeep_leaf_is_closed(condition, CONTROLLER_MONARCH_UPKEEP_FIELD):
        raise ValueError("Controller monarch upkeep requires a complete designation predicate")
    return _active_monarch(host, controller)


def controller_monarch_upkeep_dependencies(program):
    """Bind the intervening condition and named token owner in both directions."""
    from ..fixed_token_production import ORACLE_TOKEN_REFERENCE, is_oracle_reference_token
    from .token_creation_capability_shapes import token_definition_payload_dependencies

    if CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY not in program.capability_dependencies:
        if (native.contains_monarch_upkeep_leaf(program.event_condition, CONTROLLER_MONARCH_UPKEEP_FIELD)
                or any(ORACLE_TOKEN_REFERENCE in (effect.get("characteristics") or {})
                       for effect in program.effects)):
            raise ValueError("Controller monarch upkeep lost its capability")
        return ()
    if (not native.closed_monarch_upkeep_token_program(program)
            or OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY in program.capability_dependencies
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_monarch_upkeep_condition())
            or not native.monarch_upkeep_leaf_is_closed(
                program.event_condition["all"][1], CONTROLLER_MONARCH_UPKEEP_FIELD)):
        raise ValueError("Expected an intervening controller monarch condition on each upkeep")
    effect = program.effects[0]
    if not is_oracle_reference_token(effect):
        raise ValueError("Controller monarch upkeep requires one exact named token reference")
    dependencies = token_definition_payload_dependencies(effect)
    if "token.creation.fixed_definition" not in dependencies:
        raise ValueError("Controller monarch upkeep lost its compiled token owner")
    return tuple(dict.fromkeys((*CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES, *dependencies)))


def recheck_controller_monarch_upkeep(host, program, context, controller):
    """The original upkeep is locked, but a copy checks its own controller."""
    observer = context.get("intervening_condition_controller")
    player = context.get("player")
    copied_from = context.get("copied_from_stack")
    if (not controller_monarch_upkeep_dependencies(program)
            or context.get("event") != "step.begin" or context.get("step") != "upkeep"
            or type(player) is not str or player not in host.state.players
            or type(observer) is not str or observer not in host.state.players
            or type(controller) is not str or controller not in host.state.players
            or ("copied_from_stack" in context and (type(copied_from) is not str or not copied_from))
            or (copied_from is None and observer != controller)):
        raise ValueError("Controller monarch recheck lost its upkeep or resolving controller")
    return _active_monarch(host, controller)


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
    return is_closed_node_capabilities_program(fixed_monarch_node_capabilities, program)


__all__ = [
    "MONARCH_DESIGNATION_CAPABILITY",
    "fixed_monarch_node_capabilities",
    "is_closed_fixed_monarch_program",
]
