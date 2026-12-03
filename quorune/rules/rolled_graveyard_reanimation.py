"""Bind a retained combat die to one of the reviewed separate targeting consequences."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION, ROLLED_GRAVEYARD_RETURN_FIELD as ROLL_FIELD,
    ROLLED_CREATURE_COUNTER_CHILD, ROLLED_CREATURE_COUNTER_FIELD, ReflexiveTriggerProgram,
    uses_bound_rolled_creature_counters, uses_die_graveyard_reanimation, uses_rolled_creature_counters,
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


ROLLED_COUNTER_CAPABILITY = "trigger.reflexive.roll_creature_counter_set"
ROLLED_COUNTER_MECHANIC = "combat-d20-reflexive-creature-counter-set"
ROLLED_COUNTER_TEMPLATE = "combat-d20-reflexive-creature-counter-set-v1"
_COUNTER_TARGET_MECHANICS = ("quantified-counter-target-set", "cr-115-targets", "cr-122-counters")


def rolled_creature_counter_effect(maximum_targets):
    if type(maximum_targets) is not int or maximum_targets not in (1, 2):
        raise ValueError("A rolled counter effect permits up to one or two target creatures")
    return {"op": "place_counters_on_targets", ROLLED_CREATURE_COUNTER_FIELD: 1,
            "maximum_targets": maximum_targets}


def _rolled_counter_maximum(effect):
    maximum = effect.get("maximum_targets")
    if (type(effect.get(ROLLED_CREATURE_COUNTER_FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(rolled_creature_counter_effect(maximum))):
        raise ValueError("The combat roll requires its complete untargeted counter producer")
    return maximum


def rolled_creature_counter_consequence(result, *, maximum_targets=2):
    if type(result) is not int:
        raise ValueError("The counter consequence requires an exact retained die result")
    rolled_creature_counter_effect(maximum_targets)
    schema = {"zones": ["battlefield"], "categories": ["permanent"],
              "types_any": ["creature"], "up_to": maximum_targets}
    effect = {"op": "place_counters_on_targets", "schema_version": 2, "cards": "$targets",
              "maximum_targets": maximum_targets, "counter": "+1/+1", "amount": result,
              "source": "$source", ROLLED_CREATURE_COUNTER_CHILD: 1}
    return ReflexiveTriggerProgram(
        (effect,), schema, _COUNTER_TARGET_MECHANICS, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def rolled_creature_counter_node_capabilities(effects, target_schema, mechanics, cost_schema):
    if ROLLED_COUNTER_MECHANIC not in mechanics and not any(
        uses_rolled_creature_counters(effect) or uses_bound_rolled_creature_counters(effect) for effect in effects
    ):
        return None
    if (ROLLED_COUNTER_MECHANIC not in mechanics or len(effects) != 1
            or target_schema is not None or cost_schema is not None):
        return ()
    from .counter_target_set_shapes import quantified_counter_target_capabilities

    try:
        maximum = _rolled_counter_maximum(effects[0])
    except (TypeError, ValueError):
        return ()
    sample = rolled_creature_counter_consequence(1, maximum_targets=maximum).to_dict()
    fixed = sample["effects"][0]
    del fixed[ROLLED_CREATURE_COUNTER_CHILD]
    owned = quantified_counter_target_capabilities(
        effects=(fixed,), target_schema=sample["target_schema"], mechanic_ids=_COUNTER_TARGET_MECHANICS,
    )
    if not owned:
        return ()
    return tuple(sorted({ROLLED_COUNTER_CAPABILITY, *owned, "trigger.reflexive.fixed_action_result",
                         "trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap"}))


def rolled_creature_counter_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if (ROLLED_COUNTER_CAPABILITY not in program.capability_dependencies
            and ROLLED_COUNTER_MECHANIC not in program.coverage
            and not any(uses_rolled_creature_counters(effect) or uses_bound_rolled_creature_counters(effect)
                        for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = rolled_creature_counter_node_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if (not required or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION
            or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Rolled creature counters require the original source combat damage trigger")
    return required


def bind_rolled_creature_counters(host, item, effect, *, instruction_pointer):
    from .night_shift_dice import roll_adjusted_game_die
    from .reflexive_triggers import enqueue_resolving_reflexive
    from ..target_source import BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

    maximum = _rolled_counter_maximum(effect)
    context = item.context
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("currently_resolving") is not True or context.get("event") != "damage.dealt"
            or context.get("combat") is not True or context.get("target_kind") != "player"
            or type(context.get("amount")) is not int or context["amount"] <= 0
            or context.get("source_zone") != "battlefield"
            or not item.source_object_id or context.get("source_object_id") != item.source_object_id
            or not context.get("source_logical_object_id") or item.targets
            or item.controller not in host.active_seats or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not rolled_creature_counter_runtime_dependencies(program)
            or tuple(program.effects) != (FrozenMap(effect),)):
        raise ValueError("Rolled creature counters require their original resolving combat occurrence")
    source = TargetingSourceBinding.from_dict(context.get(TARGETING_SOURCE_CONTEXT))
    if (source.schema_version != BOUND_TARGETING_SOURCE_VERSION or source.zone != "battlefield"
            or source.object_id != item.source_object_id or source.logical_object_id != context["source_logical_object_id"]):
        raise ValueError("Rolled creature counters lost their original source incarnation")
    roll = roll_adjusted_game_die(host, item, sides=20, instruction_pointer=instruction_pointer)
    enqueue_resolving_reflexive(
        host, item, rolled_creature_counter_consequence(roll.single_result, maximum_targets=maximum),
    )


def resolved_rolled_creature_counter_effects(item, effects):
    """Validate the separately targeted child and pass positive rolls to the ordinary batch owner."""
    from ..target_source import (
        BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, TargetingSourceBinding,
    )

    if len(effects) != 1:
        raise ValueError("A rolled counter child requires exactly one deferred placement")
    effect, = effects
    context = item.context
    source = TargetingSourceBinding.from_dict(context.get(TARGETING_SOURCE_CONTEXT))
    expected = rolled_creature_counter_consequence(
        effect.get("amount"), maximum_targets=effect.get("maximum_targets"),
    )
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("event") != "trigger.reflexive"
            or type(context.get("reflexive_parent")) is not str or not context["reflexive_parent"]
            or source.schema_version != BOUND_TARGETING_SOURCE_VERSION
            or source.zone != "battlefield" or source.object_id != item.source_object_id
            or source.logical_object_id != context.get("source_logical_object_id")
            or type(effect.get(ROLLED_CREATURE_COUNTER_CHILD)) is not int
            or type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != expected.effects[0]
            or FrozenMap(context.get("target_schema_override") or {}) != expected.target_schema):
        raise ValueError("A rolled counter child changed its sealed result, source or targets")
    if effect["amount"] <= 0:
        return []
    placement = {key: value for key, value in effect.items() if key != ROLLED_CREATURE_COUNTER_CHILD}
    return [{**placement, "source": source.object_ref}]
