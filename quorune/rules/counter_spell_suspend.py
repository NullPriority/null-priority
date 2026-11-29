"""The complete fixed spell counter that suspends its actual exile result."""

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from ..zone_trigger_events import (
    COUNTER_DESTINATION_CAPABILITY,
    COUNTER_DESTINATION_FIELD,
    COUNTER_SUSPEND_CAPABILITY,
    COUNTER_SUSPEND_DESTINATION,
)
from .effect_shape_walkers import nested_effects


_REQUIRED = (
    COUNTER_SUSPEND_CAPABILITY,
    COUNTER_DESTINATION_CAPABILITY,
    "stack.counter.effect",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "counter.placement.quantity_replacement",
    "casting.permission.one_shot_exile_without_mana",
    "casting.lifecycle.fixed_zone_cast",
)
_TARGET = {"zones": ["stack"], "categories": ["spell"], "source_exclusion": True, "count": 1}


def counter_suspend_node_capabilities(effect, target_schema):
    if (
        not isinstance(effect, Mapping)
        or thaw_value(effect) != {
            "op": "counter_stack_target", "stack": "$target.0",
            COUNTER_DESTINATION_FIELD: COUNTER_SUSPEND_DESTINATION,
        }
        or not isinstance(target_schema, Mapping)
        or thaw_value(target_schema) != _TARGET
        or type(target_schema.get("count")) is not int
        or target_schema.get("source_exclusion") is not True
    ):
        raise ValueError("Suspension requires the complete fixed any-spell counter")
    return _REQUIRED


def counter_suspend_runtime_dependencies(program):
    if not any(
        effect.get(COUNTER_DESTINATION_FIELD) == COUNTER_SUSPEND_DESTINATION
        for effect in nested_effects((*program.effects, *program.handlers))
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("resolve", "stack")
        or not program.ability_id.startswith("spell:")
        or len(program.effects) != 1
        or program.handlers
        or program.cost_schema is not None
    ):
        raise ValueError("Counter suspension requires its original spell resolution")
    return counter_suspend_node_capabilities(program.effects[0], program.target_schema)
