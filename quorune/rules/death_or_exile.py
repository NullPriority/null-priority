"""Individual death-or-exile observers and original source-power departure."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap

OTHER_CAPABILITY='trigger.event.other_controlled_creature_death_or_exile'
SELF_CAPABILITY='trigger.event.self_power_death_or_exile_destroy'
OTHER_TEMPLATE='other-creature-death-or-exile-counter-life-v1'
SELF_TEMPLATE='source-power-death-or-exile-destroy-v1'
OTHER_DEPENDENCIES=(OTHER_CAPABILITY,'trigger.event.normalized_zone_change','trigger.effect.fixed_event',
                    'trigger.placement.apnap','counter.producer.fixed_effect','life.change.effect')
SELF_DEPENDENCIES=(SELF_CAPABILITY,'trigger.event.normalized_zone_change','trigger.effect.fixed_event',
                   'trigger.placement.apnap','target.revalidate_resolution','permanent.destroy.effect')


def other_condition():return {'all':[
    {'field':'from','op':'eq','value':'battlefield'}, {'field':'to','op':'in','value':['graveyard','exile']},
    {'field':'previous_controller','op':'eq','value':'$source.controller'},
    {'field':'types','op':'contains_any','value':['creature']},
    {'field':'card_object_identity','op':'ne','value':'$source.logical_object_id'}]}


def self_condition():return {'all':[
    {'field':'from','op':'eq','value':'battlefield'}, {'field':'to','op':'in','value':['graveyard','exile']},
    {'field':'card_object_identity','op':'eq','value':'$source.logical_object_id'},
    {'field':'power','op':'gte','value':4}]}


def other_effects():return ({'op':'place_counters','card':'$source.zone_object','counter':'+1/+1','amount':1,'source':'$source'},
                            {'op':'life','player':'$controller','delta':1})


def self_effects():return ({'op':'destroy','card':'$target.0'},)


def self_target():return {'zones':['battlefield'],'categories':['permanent'],'types_none':['land'],'up_to':1}


def runtime_dependencies(program):
    other=OTHER_CAPABILITY in getattr(program,'capability_dependencies',()) or 'other-creature-death-or-exile' in program.coverage
    own=SELF_CAPABILITY in getattr(program,'capability_dependencies',()) or 'source-power-death-or-exile' in program.coverage
    if not other and not own:return ()
    if (other==own or (program.event,program.active_zone)!=('permanent.leave','battlefield')
            or not program.ability_id.startswith('trigger:') or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Death-or-exile trigger requires its original battlefield observer')
    expected_condition,expected_effects,target,deps=(other_condition(),other_effects(),None,OTHER_DEPENDENCIES) if other else (
        self_condition(),self_effects(),self_target(),SELF_DEPENDENCIES)
    if (FrozenMap(program.event_condition or {})!=FrozenMap(expected_condition)
            or tuple(FrozenMap(e) for e in program.effects)!=tuple(FrozenMap(e) for e in expected_effects)
            or FrozenMap(program.target_schema or {})!=FrozenMap(target or {})):
        raise ValueError('Death-or-exile trigger changed its controller, source or result')
    return deps


def node_capabilities(effects,target_schema,mechanics):
    values=tuple(FrozenMap(e) for e in effects)
    if 'other-creature-death-or-exile' in mechanics and values==tuple(FrozenMap(e) for e in other_effects()) and target_schema is None:return OTHER_DEPENDENCIES
    if 'source-power-death-or-exile' in mechanics and values==tuple(FrozenMap(e) for e in self_effects()) and FrozenMap(target_schema or {})==FrozenMap(self_target()):return SELF_DEPENDENCIES
    return ()
