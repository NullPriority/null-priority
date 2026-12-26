"""Typed current-source check for a controller's command-zone upkeep gain."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import immutable_fingerprint


UPKEEP_TEMPLATE = "command-source-upkeep-life-v1"
UPKEEP_CAPABILITY = "trigger.condition.command_source_upkeep_life"
UPKEEP_COVERAGE = (
    CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
)
UPKEEP_DEPENDENCIES = (
    UPKEEP_CAPABILITY, "trigger.condition.fixed_public_state", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "life.change.effect",
)


def command_upkeep_condition():
    # The occurrence records its controller. CR 603.4 also checks the original
    # object's current zone on resolution, including after a round trip.
    present = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY, schema_version=2,
        predicate=ObjectQuerySpec(zones=("command",)),
    )
    return {"all": [
        {"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                 {"field": "step", "op": "eq", "value": "upkeep"}]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy",
         "value": True, "condition": present.to_dict()},
    ]}


def command_upkeep_life():
    return {"op": "life", "player": "$controller", "delta": 2}


def command_upkeep_runtime_dependencies(program):
    provenance = getattr(program, "provenance", None) or {}
    marked = provenance.get("template_id") == UPKEEP_TEMPLATE
    scheduled = (program.event, getattr(program, "active_zone", None)) == ("step.begin", "command")
    if not marked and UPKEEP_CAPABILITY not in getattr(program, "capability_dependencies", ()) and not (
            scheduled and not provenance.get("granted_only")
            and immutable_fingerprint(program.event_condition) == immutable_fingerprint(command_upkeep_condition())):
        return ()
    if (not marked or not scheduled or not program.ability_id.startswith("trigger:")
            or program.trigger_limit is not None or provenance.get("granted_only")
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or not set(UPKEEP_COVERAGE).issubset(program.coverage)
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(command_upkeep_condition())
            or immutable_fingerprint(program.effects) != immutable_fingerprint([command_upkeep_life()])):
        raise ValueError("The command upkeep must recheck its source and gain exactly two life for its controller")
    return UPKEEP_DEPENDENCIES
