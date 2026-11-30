"""Close a mandatory end-step blink followed by one first-step insertion."""

from __future__ import annotations

from ..additional_end_step_model import (
    ADDITIONAL_END_STEP_CAPABILITY,
    ADDITIONAL_END_STEP_OPERATION,
)
from ..linked_exile_return_model import LINKED_EXILE_RETURN_MECHANIC, LINKED_EXILE_RETURN_OPERATION, LinkedExileReturnSpec
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
from .linked_exile_return_shapes import linked_exile_return_node_capabilities


ADDITIONAL_END_STEP_MECHANIC = "first-end-step-linked-blink"
ADDITIONAL_END_STEP_BINDING = "blink:first-end-step-controlled-creature"


def additional_end_step_instruction():
    return {"op": ADDITIONAL_END_STEP_OPERATION, "schema_version": 1}


def controller_end_step_condition():
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "end_step"},
    ]}


def end_step_blink_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
        "types_any": ["creature"], "controller_relation": "you",
    }


def end_step_blink_effects():
    common = {
        "op": LINKED_EXILE_RETURN_OPERATION,
        "binding_id": ADDITIONAL_END_STEP_BINDING,
        "spec": LinkedExileReturnSpec().to_dict(),
    }
    return (
        {**common, "phase": "exile", "cards": "$targets"},
        {**common, "phase": "return"},
        additional_end_step_instruction(),
    )


def end_step_blink_capabilities(effects, target_schema):
    if (thaw_value(target_schema) != end_step_blink_target_schema()
            or thaw_value(effects) != list(end_step_blink_effects())):
        return ()
    blink = linked_exile_return_node_capabilities(
        effects=effects[:2], target_schema=target_schema, mechanic_ids=(LINKED_EXILE_RETURN_MECHANIC,),
    )
    if not blink:
        return ()
    return (ADDITIONAL_END_STEP_CAPABILITY, "target.revalidate_resolution", "trigger.placement.apnap", *blink)


def additional_end_step_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if (ADDITIONAL_END_STEP_CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == ADDITIONAL_END_STEP_OPERATION
                        or effect.get("binding_id") == ADDITIONAL_END_STEP_BINDING
                        for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = end_step_blink_capabilities(program.effects, program.target_schema)
    if (
        not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
        or thaw_value(program.event_condition) != controller_end_step_condition()
        or program.cost_schema is not None or program.trigger_limit is not None or program.handlers
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("The first end-step return requires its complete controller-end-step triggered program")
    return required


def is_closed_additional_end_step_program(program):
    try:
        required = additional_end_step_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
