"""One typed Temur/Sultai entry choice and its current source branches."""
from collections.abc import Mapping
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY,ENTRY_DESIGNATION_HANDLER_ID
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.action_permissions import ACTION_PERMISSION_EVENT,ActionPermissionKind

ENTRY_CAP='zone.entry.temur_sultai_designation'
MILL_CAP='trigger.cast.faction_target_mill'
LAND_CAP='land.play.own_graveyard.faction'
KIND='temur_sultai_faction'
ANNOTATION='chosen_temur_sultai_faction'
LAND_HANDLER='permission.land.play-own-graveyard-temur-sultai.v1'
ENTRY_DEPS=(ENTRY_DESIGNATION_CAPABILITY,ENTRY_CAP)
MILL_DEPS=(*ENTRY_DEPS,MILL_CAP,'trigger.event.normalized_spell_cast','trigger.effect.fixed_event',
    'trigger.placement.apnap','target.revalidate_resolution','zone.mill.fixed')
LAND_DEPS=(*ENTRY_DEPS,LAND_CAP,'land.play.from_own_graveyard')


def entry():return {'handler_id':ENTRY_DESIGNATION_HANDLER_ID,'schema_version':1,'event':'zone.change','designation':KIND}
def condition():return {'all':[{'field':'source_annotation.'+ANNOTATION,'op':'eq','value':'Temur'},
    {'field':'controller','op':'eq','value':'$source.controller'},
    {'field':'types','op':'contains_any','value':['instant','sorcery']}]}
def mill():return {'op':'mill','player':'$target.0','count':4}
def target():return {'zones':['player'],'categories':['player'],'count':1}
def land():return {'handler_id':LAND_HANDLER,'schema_version':1,'event':ACTION_PERMISSION_EVENT,
    'permission':ActionPermissionKind.LAND_PLAY_FROM_OWN_GRAVEYARD.value}


def runtime_dependencies(program):
    marked=ENTRY_CAP in program.capability_dependencies or MILL_CAP in program.capability_dependencies or LAND_CAP in program.capability_dependencies
    def mentions_branch(value):
        if isinstance(value,Mapping):
            return value.get('field')=='source_annotation.'+ANNOTATION or any(mentions_branch(v) for v in value.values())
        if isinstance(value,(tuple,list)):return any(mentions_branch(v) for v in value)
        return False
    mentions=(any(h.get('designation')==KIND or h.get('handler_id')==LAND_HANDLER for h in program.handlers)
              or mentions_branch(program.event_condition))
    if not (marked or mentions):return ()
    if program.cost_schema is not None or program.trigger_limit is not None:
        raise ValueError('Faction choice or branch cannot carry an activation price')
    if ((program.event,program.active_zone)==('zone.change','all') and not program.effects
            and program.target_schema is None and program.event_condition is None and len(program.handlers)==1
            and FrozenMap(program.handlers[0])==FrozenMap(entry())):return ENTRY_DEPS
    if ((program.event,program.active_zone)==('spell.cast','battlefield') and not program.handlers
            and FrozenMap(program.event_condition or {})==FrozenMap(condition())
            and len(program.effects)==1 and FrozenMap(program.effects[0])==FrozenMap(mill())
            and FrozenMap(program.target_schema or {})==FrozenMap(target())
            and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage):return MILL_DEPS
    if ((program.event,program.active_zone)==(ACTION_PERMISSION_EVENT,'battlefield') and not program.effects
            and program.target_schema is None and program.event_condition is None and len(program.handlers)==1
            and FrozenMap(program.handlers[0])==FrozenMap(land())):return LAND_DEPS
    raise ValueError('Faction entry and its selected branches require their exact closed descriptors')


def land_is_live(source,descriptor):
    return FrozenMap(descriptor)==FrozenMap(land()) and source.annotations.get(ANNOTATION)=='Sultai'
