"""A first-cast damage trigger targets a seat other than that original caster."""

from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY, committed_cast_mana_value_facts
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key, nested_effects


CAPABILITY = "resolution.cast.first_spell_damage_other_player"
TEMPLATE = "first-cast-spell-damage-other-player-v1"
FIELD = "first_cast_damage"
EXCLUDE_PLAYER_FIELD = "exclude_player_seat"
DEPENDENCIES = (
    CAPABILITY, CAST_MANA_VALUE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "damage.amount.positive", "damage.source.stack_current_or_lki",
    "damage.result.player_life", "target.revalidate_resolution",
)


def condition():
    return {"field": "caster_spell_number", "op": "eq", "value": 1}


def target_schema():
    return {"zones": ["player"], "categories": ["player"], "count": 1,
            "player_relation": "any", EXCLUDE_PLAYER_FIELD: "$context.player"}


def effect():
    return {"op": "damage", "source": "$source", "target": "$target.0", "amount": 1,
            FIELD: {"schema_version": 1}}


def first_cast_damage_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in row for row in nested_effects((program.effects, program.handlers)))
            and not contains_nested_key(program.target_schema, EXCLUDE_PLAYER_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or thaw_value(program.event_condition) != condition() or type(program.event_condition.get("value")) is not int
            or thaw_value(program.target_schema) != target_schema() or type(program.target_schema.get("count")) is not int
            or thaw_value(program.effects) != [effect()]
            or type(program.effects[0][FIELD]["schema_version"]) is not int
            or type(program.effects[0]["amount"]) is not int
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("First-cast damage must exclude the original caster from its exact one-player target")
    return DEPENDENCIES


def bind_first_cast_damage(host, item, raw):
    if FIELD not in raw:
        return raw
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(first_cast_damage_program_dependencies(program)) <= set(program.capability_dependencies)
            or raw != program.effects[0] or item.kind != "triggered_ability"):
        raise ValueError("First-cast damage lost the original trusted triggered ability")
    context = item.context
    caster = context.get("controller")
    ordinal = context.get("caster_spell_number")
    if type(caster) is not str or caster not in host.state.players or type(ordinal) is not int or ordinal != 1:
        raise ValueError("First-cast damage requires the committed first cast and its caster")
    if len(item.targets) != 1 or item.targets[0] == caster or item.targets[0] not in host.state.players:
        raise ValueError("First-cast damage requires one other target player")
    facts = committed_cast_mana_value_facts(item)
    if facts["player"] != caster:
        raise ValueError("Original cast caster differs from the normalized event player")
    amount = facts["mana_value"]
    return {**{key: value for key, value in raw.items() if key != FIELD}, "amount": amount} if amount else None
