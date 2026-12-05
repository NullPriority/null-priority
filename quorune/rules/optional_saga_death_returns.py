"""Two exact Saga-related return alternatives on a source-death modal trigger."""
from collections.abc import Mapping
from dataclasses import replace

from _quorune_rules_native import native_saga_optional_death_source, native_saga_optional_return_mode
from ..replacement.immutable import FrozenMap
from ..target_forms import TargetCharacteristicForm

CAPABILITY='choice.modal.source_death_saga_return_optional'
MECHANIC='optional-death-saga-return'
FIELD='optional_saga_death_modes_version'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_zone_change','trigger.effect.fixed_event',
    'trigger.placement.apnap','target.revalidate_resolution','zone.change.destination_replacement')


def schema(mode):
    if mode==1:
        return {'zones':['battlefield'],'categories':['permanent'],'controller_relation':'you','count':1,
            'characteristic_forms_any':[TargetCharacteristicForm(subtypes_any=('saga',)).to_dict(),
                TargetCharacteristicForm(types_all=('creature','enchantment')).to_dict()]}
    if mode==2:
        return {'zones':['graveyard'],'categories':['card'],'owner':'you','subtypes_any':['saga'],'count':1}
    raise ValueError('A Saga return has exactly two modes')


def effect(mode):
    if mode==1:return {'op':'bounce','card':'$target.0'}
    if mode==2:return {'op':'return_graveyard_card_to_owner_hand','card':'$target.0'}
    raise ValueError('A Saga return has exactly two modes')


def template(text):
    mode=native_saga_optional_return_mode(' '.join(text.split()))
    if not mode:return None
    return f'optional-death-saga-return-{mode}-v1',(effect(mode),),schema(mode),(MECHANIC,'cr-115-targets')


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects)!=1 or MECHANIC not in mechanic_ids:return ()
    for mode,owner in ((1,'permanent.return.owner_hand'),(2,'card.return.own_graveyard_to_owner_hand')):
        if FrozenMap(effects[0])==FrozenMap(effect(mode)) and FrozenMap(target_schema or {})==FrozenMap(schema(mode)):
            return (*DEPENDENCIES,owner)
    return ()


def matches_schema(value):
    if not isinstance(value,Mapping) or type(value.get(FIELD)) is not int or value[FIELD]!=1:
        return False
    if set(value) != {FIELD, 'mode_count', 'min_modes', 'max_modes', 'modes'}:
        return False
    if any(type(value.get(k)) is not int for k in ('mode_count','min_modes','max_modes')):
        return False
    modes=value.get('modes')
    if (value['mode_count'],value['min_modes'],value['max_modes'])!=(0,0,1) or not isinstance(modes,Mapping) or tuple(modes)!=('mode_1','mode_2'):
        return False
    for index in (1,2):
        branch=modes[f'mode_{index}']
        if not isinstance(branch,Mapping) or set(branch)!={'groups','effects','mechanics'}:return False
        groups=branch['groups']
        expected_group = {**schema(index), 'id': f'mode_{index}_target_1'}
        if (not isinstance(groups, (tuple, list)) or len(groups) != 1
                or not isinstance(groups[0], Mapping) or FrozenMap(groups[0]) != FrozenMap(expected_group)
                or not isinstance(branch['effects'], (tuple, list)) or len(branch['effects']) != 1
                or not isinstance(branch['effects'][0], Mapping)
                or FrozenMap(branch['effects'][0]) != FrozenMap(effect(index))
                or not isinstance(branch['mechanics'], (tuple, list))
                or MECHANIC not in branch['mechanics']):
            return False
    return True


def bind_optional_saga_death_scope(modal, card_name):
    from .source_references import SourceReferenceSpec

    subject = native_saga_optional_death_source(modal.context_prefix)
    if subject is None or not SourceReferenceSpec(card_name).matches(subject):
        return modal
    candidate = {**modal.target_schema, FIELD: 1}
    return replace(modal, _target_schema=candidate) if matches_schema(candidate) else modal


def runtime_dependencies(program):
    schema_=program.target_schema
    marked=CAPABILITY in program.capability_dependencies or isinstance(schema_,Mapping) and FIELD in schema_
    if not marked:return ()
    if ((program.event,program.active_zone)!=('creature.dies.self','battlefield')
            or not program.ability_id.startswith('trigger:') or program.event_condition is not None
            or program.effects or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or not matches_schema(schema_)):
        raise ValueError('Optional Saga return requires its original source death and two exact modes')
    return (*DEPENDENCIES,'permanent.return.owner_hand','card.return.own_graveyard_to_owner_hand')
