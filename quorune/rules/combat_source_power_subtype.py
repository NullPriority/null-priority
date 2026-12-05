"""Optional combat target: source-power counters then permanent subtype addition."""
from collections.abc import Mapping
from ..counter_placement_sets import (SOURCE_POWER_COMBAT_COUNTER_CONDITION,
    source_power_combat_target_counter_effect, source_power_combat_counter_projection)
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_object_subtype_grants import targeted_creature_subtype_effect

CAPABILITY = 'counter.producer.source_power_optional_target_subtype'
MECHANIC = 'source-power-optional-combat-target-subtype'
FIELD = 'source_power_optional_subtype_version'
TEMPLATE = 'combat-source-power-optional-target-mutant-v1'
DEPENDENCIES = (CAPABILITY, 'quantity_expression.scalar_effect_amount', 'quantity_expression.declared_effect_amount',
    'counter.producer.fixed_effect', 'counter.producer.fixed_event_trigger',
    'continuous.resolution.locked_creature_subtype_addition', 'target.revalidate_resolution', 'trigger.placement.apnap')


def target_schema():
    return {'zones':['battlefield'], 'categories':['permanent'], 'types_any':['creature'],
            'up_to':1, 'source_exclusion':True}


def effects():
    return ({**source_power_combat_target_counter_effect(), FIELD:1},
            {**targeted_creature_subtype_effect('mutant'), FIELD:1})


def node_capabilities(actual, schema, mechanics):
    if (MECHANIC not in mechanics or len(actual) != 2 or not isinstance(schema, Mapping)
            or FrozenMap(schema) != FrozenMap(target_schema()) or type(schema.get('up_to')) is not int
            or any(type(effect.get(FIELD)) is not int or effect.get(FIELD) != 1 for effect in actual)):
        return ()
    left = {k:v for k,v in thaw_value(actual[0]).items() if k != FIELD}
    right = {k:v for k,v in thaw_value(actual[1]).items() if k != FIELD}
    try:
        source_power_combat_counter_projection(left)
    except (TypeError, ValueError, KeyError):
        return ()
    if right != targeted_creature_subtype_effect('mutant'):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked = any(FIELD in effect for effect in program.effects)
    if not marked and CAPABILITY not in getattr(program, 'capability_dependencies', ()):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    required = node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ('step.begin','battlefield')
            or FrozenMap(program.event_condition or {}) != FrozenMap(SOURCE_POWER_COMBAT_COUNTER_CONDITION)
            or not program.ability_id.startswith('trigger:') or program.handlers or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Source-power subtype result requires the original beginning-of-combat trigger')
    return required


def bind_effect(item, raw):
    if FIELD not in raw:
        return raw
    if type(raw[FIELD]) is not int or raw[FIELD] != 1:
        raise ValueError('Optional source-power result marker is malformed')
    if len(item.targets) > 1:
        raise ValueError('Optional source-power result has too many targets')
    if not item.targets or item.targets[0] is None:
        return None
    return {key:value for key,value in raw.items() if key != FIELD}
