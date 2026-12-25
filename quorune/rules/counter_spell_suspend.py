"""The complete fixed spell counter that suspends its actual exile result."""

from ..zone_trigger_events import (
    COUNTER_DESTINATION_CAPABILITY,
    COUNTER_DESTINATION_FIELD,
    COUNTER_SUSPEND_CAPABILITY,
    COUNTER_SUSPEND_DESTINATION,
)
from .spell_closure_common import (
    counter_spell_destination_dependencies,
    single_direct_spell_dependencies,
)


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


def counter_suspend_node_capabilities(effect, target_schema):
    return counter_spell_destination_dependencies(
        effect,
        target_schema,
        destination=COUNTER_SUSPEND_DESTINATION,
        capabilities=_REQUIRED,
        error_message="Suspension requires the complete fixed any-spell counter",
    )


def counter_suspend_runtime_dependencies(program):
    return single_direct_spell_dependencies(
        program,
        matches=lambda effect: effect.get(COUNTER_DESTINATION_FIELD) == COUNTER_SUSPEND_DESTINATION,
        dependencies=counter_suspend_node_capabilities,
        error_message="Counter suspension requires its original spell resolution",
    )
