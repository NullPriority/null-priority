"""The fixed hand-and-graveyard reset after a source counter crosses its threshold."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_transition_model import COUNTER_TRANSITION_CAPABILITY, COUNTER_TRANSITION_EVENT
from ..graveyard_recycling_model import (
    GRAVEYARD_RECYCLING_OPERATION, GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, GraveyardRecyclingSpec,
)
from ..replacement.immutable import FrozenMap


CAPABILITY = "trigger.result.source_counter_threshold_reset"
MECHANIC = "fixed-source-counter-threshold-reset"
DEPENDENCIES = (
    COUNTER_TRANSITION_CAPABILITY, CAPABILITY, "trigger.placement.apnap",
    "resolution.effect_sequence.fixed_clauses", GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, "zone.draw.library_to_hand",
    "permanent.exile.effect", "zone.change.destination_replacement",
)


def hour_threshold_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
        {"field": "counter", "op": "eq", "value": "hour"},
        {"field": "before", "op": "lt", "value": 12},
        {"field": "after", "op": "gte", "value": 12},
    ]}


def hour_threshold_effects():
    return (
        {"op": GRAVEYARD_RECYCLING_OPERATION, "recycling": GraveyardRecyclingSpec("controller", 2).to_dict(),
         "player": "$controller"},
        {"op": "draw", "player": "$controller", "count": 7, "private": True},
        {"op": "move_if_in_zone", "card": "$context.card", "from": "battlefield", "destination": "exile",
         "expected_object_identity": "$context.card_object_identity"},
    )


def counter_threshold_runtime_dependencies(program, subscriptions):
    uses_transition = program.event == COUNTER_TRANSITION_EVENT or (
        subscriptions is not None and any(row.event == COUNTER_TRANSITION_EVENT for row in subscriptions.subscriptions)
    )
    if not uses_transition and CAPABILITY not in program.capability_dependencies:
        return ()
    condition = FrozenMap(program.event_condition or {})
    if (
        subscriptions is not None or (program.event, program.active_zone) != (COUNTER_TRANSITION_EVENT, "battlefield")
        or not program.ability_id.startswith("trigger:") or program.target_schema is not None
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or condition != FrozenMap(hour_threshold_condition())
        or any(type(clause["value"]) is not int for clause in condition["all"][-2:])
        or tuple(FrozenMap(effect) for effect in program.effects) != tuple(FrozenMap(effect) for effect in hour_threshold_effects())
        or type(program.effects[1]["count"]) is not int or type(program.effects[1]["private"]) is not bool
    ):
        raise ValueError("A counter threshold reset needs its sealed source crossing and complete ordered results")
    return DEPENDENCIES
