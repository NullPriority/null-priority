"""One qualifying controlled graveyard-origin entry batch places two source counters."""
from collections.abc import Mapping
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap,thaw_value

CAPABILITY='trigger.event.controlled_graveyard_creature_entry_batch_counter'
CONDITION='controlled_graveyard_creature_entry_first_v1'
TEMPLATE='controlled-graveyard-creature-entry-batch-two-counters-v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_zone_change','trigger.effect.fixed_event',
              'trigger.placement.apnap','counter.producer.fixed_effect')


def condition():return {'field':CONDITION,'op':'eq','value':True}


def effect():return {'op':'place_counters','card':'$source.zone_object','counter':'+1/+1','amount':2,'source':'$source'}


def condition_actual(value,context,source):
    from .unpaid_creature_entry import graveyard_copy_members
    if thaw_value(value)!=condition():raise ValueError('Graveyard-origin entry condition changed')
    members=graveyard_copy_members(context,controller=source.controller,excluded_id='__no_source_exclusion__')
    return bool(members and members[0]['identity']==context.get('card_object_identity'))


def runtime_dependencies(program):
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or (isinstance(program.event_condition,Mapping)
        and program.event_condition.get('field')==CONDITION)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('permanent.enter','battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=(FrozenMap(effect()),)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Graveyard-origin batch requires its original controlled creature entry and source counters')
    return DEPENDENCIES
