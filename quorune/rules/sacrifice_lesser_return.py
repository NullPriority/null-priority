from __future__ import annotations

"""A chosen use of the original creature sacrifice's lesser-value return."""

from collections.abc import Mapping
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key
from .graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec
from .trigger_limits import SACRIFICE_RETURN_LIMIT_VERSION as LIMIT_VERSION


CAPABILITY = "trigger.result.sacrifice_lesser_creature_return_once"
FIELD = "sacrifice_lesser_return_target_version"
TEMPLATE = "optional-once-per-turn-sacrificed-creature-lesser-return-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.usage.once_per_turn_optional_result", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "target.revalidate_resolution",
    "zone.reanimate.fixed_target", "effect.choice.optional_fixed",
)


def condition():
    return {"all": [
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
    ]}


def target():
    return {**OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.CREATURE_CARD).to_target_schema(), FIELD: 1}


def effects():
    return ({"op": "offer_optional_effect", "player": "$controller", "effects": [
        {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": True},
    ]},)


def original_sacrifice_return_program(program):
    return ((program.event, program.active_zone) == ("permanent.sacrificed", "battlefield")
            and program.provenance.get("template_id") == TEMPLATE
            and not program.handlers and program.cost_schema is None
            and FrozenMap(program.event_condition or {}) == FrozenMap(condition())
            and isinstance(program.target_schema, Mapping) and type(program.target_schema.get(FIELD)) is int
            and FrozenMap(program.target_schema) == FrozenMap(target())
            and FrozenMap(program.trigger_limit or {}) == FrozenMap({
                "schema_version": LIMIT_VERSION, "kind": "optional_result_once_per_turn",
            })
            and len(program.effects) == 1 and FrozenMap(program.effects[0]) == FrozenMap(effects()[0])
            and program.effects[0]["effects"][0]["tapped"] is True)


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.target_schema, program.effects, program.handlers), FIELD)
            and (program.trigger_limit or {}).get("schema_version") != LIMIT_VERSION):
        return ()
    if not original_sacrifice_return_program(program):
        raise ValueError("The optional lesser creature return requires the original sacrifice target and use rule")
    return DEPENDENCIES


def bound_sacrifice_return_target(schema, context):
    if type(schema.get(FIELD)) is not int or FrozenMap(schema) != FrozenMap(target()):
        raise ValueError("The sacrifice-relative graveyard target must retain its original declared shape")
    if context.get("event") != "permanent.sacrificed" or not context.get("card_object_identity"):
        raise ValueError("The sacrifice-relative graveyard target lost its original committed departure")
    return {**{key: value for key, value in schema.items() if key != FIELD},
            "mana_value_max": native.sacrificed_creature_return_ceiling(context)}
