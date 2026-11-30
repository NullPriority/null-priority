"""Bind a retained combat die to a separate graveyard-targeting consequence."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION, ROLLED_GRAVEYARD_RETURN_FIELD as ROLL_FIELD,
    ReflexiveTriggerProgram, uses_die_graveyard_reanimation,
)
from ..replacement.immutable import FrozenMap
from ..target_cardinality import AnnouncedTargetCardinality, selected_target_count_descriptor
from .die_roll_token_count import SOURCE_COMBAT_PLAYER_CONDITION


CAPABILITY = "trigger.reflexive.roll_graveyard_reanimation"
TARGET_CAPABILITY = "target.mana_value.aggregate_graveyard_budget"
MECHANIC = "combat-d20-reflexive-graveyard-reanimation"
TEMPLATE = "combat-d20-reflexive-graveyard-reanimation-v1"
RESULT_VERSION = 4
_DEPENDENCIES = (
    CAPABILITY, TARGET_CAPABILITY, "resolution.effect.fixed_homogeneous_target_set",
    "target.cardinality.any_number", "target.revalidate_resolution",
    "trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap",
    "trigger.reflexive.fixed_action_result", "zone.reanimate.fixed_target", "zone.reanimate.fixed_target_set",
)


def die_graveyard_reanimation_effect():
    return {"op": "reanimate_targets", ROLL_FIELD: 1}


def die_graveyard_reanimation_node_capabilities(effects, target_schema, mechanics, cost_schema):
    if MECHANIC not in mechanics and not any(uses_die_graveyard_reanimation(effect) for effect in effects):
        return None
    if (MECHANIC not in mechanics or target_schema is not None or cost_schema is not None
            or len(effects) != 1 or FrozenMap(effects[0]) != FrozenMap(die_graveyard_reanimation_effect())
            or type(effects[0][ROLL_FIELD]) is not int):
        return ()
    return _DEPENDENCIES


def die_graveyard_reanimation_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and MECHANIC not in program.coverage
            and not any(uses_die_graveyard_reanimation(effect) for effect in program.effects)):
        return ()
    required = die_graveyard_reanimation_node_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if (not required or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION
            or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Rolled graveyard reanimation requires its original source combat damage trigger")
    return required


def rolled_reanimation_consequence(result):
    if type(result) is not int:
        raise ValueError("The targeting budget requires the retained die result")
    schema = {
        "zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"],
        "mana_value_total_max": max(0, result),
        **({"up_to": 0} if result < 0 else {
            "count_parameter": AnnouncedTargetCardinality("up_to", "any_number", 2).to_dict(),
        }),
    }
    effect = {
        "op": "reanimate_targets", "schema_version": RESULT_VERSION, "cards": "$targets",
        "maximum_targets": selected_target_count_descriptor(), "announced_target_count": True,
        "battlefield_controller": "actor", "battlefield_tapped": False,
    }
    return ReflexiveTriggerProgram(
        (effect,), schema, (MECHANIC,), schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def bind_die_graveyard_reanimation(host, item, effect, *, instruction_pointer):
    from .night_shift_dice import roll_adjusted_game_die
    from .reflexive_triggers import enqueue_resolving_reflexive

    context = item.context
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or context.get("currently_resolving") is not True
            or context.get("event") != "damage.dealt" or context.get("combat") is not True
            or context.get("target_kind") != "player" or type(context.get("amount")) is not int
            or context["amount"] <= 0 or context.get("source_zone") != "battlefield"
            or not item.source_object_id or context.get("source_object_id") != item.source_object_id
            or not context.get("source_logical_object_id") or item.targets
            or item.controller not in host.active_seats or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not die_graveyard_reanimation_runtime_dependencies(program)
            or tuple(program.effects) != (FrozenMap(effect),)):
        raise ValueError("A die-triggered graveyard return requires its original resolving combat occurrence")
    roll = roll_adjusted_game_die(host, item, sides=20, instruction_pointer=instruction_pointer)
    enqueue_resolving_reflexive(host, item, rolled_reanimation_consequence(roll.single_result))
