from __future__ import annotations

"""Authorize one private random hand observation followed by the existing delayed draw."""

from collections.abc import Mapping

from ..compiler.delayed_draw_templates import FIXED_NEXT_TURN_DRAW_MECHANIC, fixed_next_turn_upkeep_draw_effect
from ..replacement.immutable import thaw_value
from .delayed_draw_capability_shapes import fixed_next_turn_draw_node_capabilities


OPERATION = "observe_random_target_hand_card"
CAPABILITY = "hand.observe.private_random_target_card"
MECHANIC = "private-random-target-hand-card"
RULES = ("115.1c", "402.3", "602.2", "603.7a", "608.2b", "609.3", "701.23a")


def effect():
    return {"op": OPERATION, "schema_version": 1}


def player_target_schema():
    return {"zones": ["player"], "categories": ["player"], "count": 1}


def mechanics():
    return (MECHANIC, FIXED_NEXT_TURN_DRAW_MECHANIC)


def validate_effect(candidate):
    if (not isinstance(candidate, Mapping) or type(candidate.get("schema_version")) is not int
            or thaw_value(candidate) != effect()):
        raise ValueError("Random hand observation requires its closed version-one instruction")


def closed_price(cost):
    from .activation.paid_characteristic_price import source_tap_sacrifice_price_is_closed

    return (source_tap_sacrifice_price_is_closed(cost, with_mana=False)
            or source_tap_sacrifice_price_is_closed(cost, with_mana=True))


def activation_dependencies(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (active_zone != "battlefield" or MECHANIC not in mechanics or len(effects) != 2
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != player_target_schema() or not closed_price(cost_schema)):
        return ()
    try:
        validate_effect(effects[0])
    except ValueError:
        return ()
    delayed = fixed_next_turn_draw_node_capabilities(
        effects=tuple(thaw_value(effects[1:])), target_schema=None, mechanic_ids=mechanics,
    )
    if not delayed:
        return ()
    return (CAPABILITY, "target.revalidate_resolution", "activation.source_zone_change.fixed", *delayed)


def runtime_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from .effect_shape_walkers import nested_effects

    if CAPABILITY not in program.capability_dependencies and not any(
        item.get("op") == OPERATION for item in nested_effects((program.effects, program.handlers))
    ):
        return ()
    required = activation_dependencies(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or program.provenance.get("granted_only") is True
            or len(program.handlers) != 1):
        raise ValueError("Random hand observation requires the complete battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.zones != ("battlefield",)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)
            or thaw_value(ability.target_schema) != player_target_schema()):
        raise ValueError("Random hand observation lost its trusted source price or player target")
    return required


def is_closed_program(program):
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def resolving_target(host, instruction, actor):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..semantic_runtime.context import semantic_source_context
    from ..target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

    validate_effect({key: value for key, value in instruction.items() if key not in {"reason", "_runtime_source"}})
    source = ResolutionEffectSource.from_effect(instruction)
    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    if (item is None or item.kind != "activated_ability" or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or thaw_value(instruction["_runtime_source"]) != semantic_source_context(item, host.state.cards).to_dict()):
        raise ValueError("Random hand observation requires its authenticated resolving activation")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not is_closed_program(program)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Random hand observation requires a current trusted complete program")
    bound = TargetingSourceBinding.from_dict(item.context.get(TARGETING_SOURCE_CONTEXT))
    if (bound.zone != "battlefield" or bound.object_id != item.source_object_id
            or bound.logical_object_id != item.context.get("source_logical_object_id")
            or source.object_id is not None and (source.object_id, source.logical_object_id, source.card_ref)
            != (bound.object_id, bound.logical_object_id, bound.object_ref)):
        raise ValueError("Random hand observation changed its original paid source")
    if len(item.targets) != 1 or type(item.targets[0]) is not str or item.targets[0] not in host.active_seats:
        raise ValueError("Random hand observation requires its one revalidated player")
    return item.ref, item.targets[0]


def composition():
    return effect(), fixed_next_turn_upkeep_draw_effect()
