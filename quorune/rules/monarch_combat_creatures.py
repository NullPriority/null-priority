"""Group actual combat-creature damage to the current monarch by recipient."""
from collections.abc import Mapping
from _quorune_rules_native import native_monarch_combat_groups
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap

CAPABILITY='trigger.event.monarch_combat_creature_batch_tap_stun'
EVENT='damage.dealt.monarch_creature_batch'
OPERATION='monarch_damage_creatures_tap_stun'
MEMBERS='monarch_damage_creature_members_v1'
TEMPLATE='monarch-combat-creature-batch-tap-stun-v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_damage','trigger.effect.fixed_event','trigger.placement.apnap',
              'permanent.tap.effect','counter.producer.fixed_effect','counter.placement.quantity_replacement')


def condition():return {'all':[{'field':'player','op':'eq','value':'$source.controller'},
                              {'field':'was_monarch','op':'eq','value':True}]}


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}


def runtime_dependencies(program):
    if CAPABILITY not in getattr(program,'capability_dependencies',()) and not any(e.get('op')==OPERATION for e in program.effects):return ()
    if ((program.event,program.active_zone)!=(EVENT,'battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=(FrozenMap(effect()),)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Monarch combat tap and stun requires its original grouped damage occurrence')
    return DEPENDENCIES


def node_capabilities(effects,target_schema,mechanics):
    return DEPENDENCIES if target_schema is None and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect()) else ()


def dispatch(host,result,*,sources,source_zones,trigger_batch):
    semantics=getattr(host,'semantics',None)
    if semantics is None or not any(CAPABILITY in p.capability_dependencies and host.semantic_program_is_current_trusted(p)
                                     for p in semantics.programs_for_event(EVENT)):return
    events=tuple(result.events)
    groups=native_monarch_combat_groups([(e.was_dealt,e.combat,e.target_kind=='player',
        'creature' in e.source_types,e.source_zone=='battlefield',e.target if type(e.target) is str else '',e.source_logical_object_id if type(e.source_logical_object_id) is str else '',
        e.source_object_id if type(e.source_object_id) is str else '',e.source if type(e.source) is str else '')
        for e in events],host.state.monarch,list(host.active_seats))
    for player,indices in groups:
        members=[]
        for index in indices:
            event=events[index]
            identity={'object_id':event.source_object_id,'logical_object_id':event.source_logical_object_id,'ref':event.source}
            if any(type(value) is not str or not value for value in identity.values()):
                raise ValueError('Monarch damage requires complete source incarnation identities')
            members.append(identity)
        host._dispatch_semantic_event(EVENT,{'event_id':result.event_batch_id+':monarch:'+player,
            'player':player,'was_monarch':True,MEMBERS:members},sources=sources,source_zones=source_zones,trigger_batch=trigger_batch)


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key)
    if (item.kind not in {'triggered_ability','triggered_ability_copy'} or item.context.get('currently_resolving') is not True
            or program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('Monarch tap and stun requires its original resolving trigger')
    members=item.context.get(MEMBERS)
    if not isinstance(members,(tuple,list)) or not members:raise ValueError('Monarch damage batch lost its source identities')
    seen=set()
    for row in members:
        if (not isinstance(row,Mapping) or set(row)!={'object_id','logical_object_id','ref'}
                or any(type(v) is not str or not v for v in row.values()) or row['logical_object_id'] in seen):
            raise ValueError('Monarch damage source identity is malformed')
        seen.add(row['logical_object_id'])
    return {**raw,'members':[dict(row) for row in members]}
