"""One chosen player's actual current-turn life change, repeated at resolution."""
from collections.abc import Mapping
from _quorune_rules_native import native_turn_life_repeat_mode,native_player_turn_life_sum
from ..replacement.immutable import FrozenMap
from ..turn_history import current_turn_history_events

CAPABILITY='life.result.target_or_controller_actual_turn_change'
MECHANIC='target-or-controller-turn-life-repeat'
OPERATION='repeat_player_turn_life_change'
DEPENDENCIES=(CAPABILITY,'condition.history.fixed_public_query','life.change.effect','trigger.placement.apnap')


def target():return {'zones':['player'],'categories':['player'],'player_relation':'opponent','count':1}
def effect(mode):return {'op':OPERATION,'schema_version':1,'mode':mode,
    'player':'$target.0' if mode=='lost' else '$controller'}
def template(text):
    index=native_turn_life_repeat_mode(' '.join(text.split()))
    if not index:return None
    mode='lost' if index==1 else 'gained'
    return 'repeat-player-turn-life-'+mode+'-v1',(effect(mode),),target() if mode=='lost' else None,(MECHANIC,'cr-119-life')


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects)!=1 or MECHANIC not in mechanic_ids:return ()
    mode=effects[0].get('mode')
    if mode not in {'lost','gained'} or FrozenMap(effects[0])!=FrozenMap(effect(mode)):
        return ()
    if FrozenMap(target_schema or {})!=FrozenMap(target() if mode=='lost' else {}):return ()
    return (*DEPENDENCIES,*(( 'target.revalidate_resolution',) if mode=='lost' else ()))


def runtime_dependencies(program):
    schema=program.target_schema;modes=schema.get('modes') if isinstance(schema,Mapping) else None
    def has(value):
        if isinstance(value,Mapping):return value.get('op')==OPERATION or any(has(v) for v in value.values())
        return isinstance(value,(tuple,list)) and any(has(v) for v in value)
    if CAPABILITY not in program.capability_dependencies and not has((program.effects,schema,program.handlers)):return ()
    expected={'all':[{'field':'player','op':'eq','value':'$source.controller'},
                     {'field':'step','op':'eq','value':'end_step'}]}
    if ((program.event,program.active_zone)!=('step.begin','battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(expected) or program.effects or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None or not isinstance(modes,Mapping)
            or tuple(modes)!=('mode_1','mode_2')):
        raise ValueError('Turn-life modes require the original controlled end-step trigger')
    deps=set()
    for name,mode in (('mode_1','lost'),('mode_2','gained')):
        branch=modes[name];effects=branch.get('effects',());groups=branch.get('groups',())
        schema_=None
        if mode=='lost':
            if len(groups)!=1 or groups[0].get('id')!='mode_1_target_1':raise ValueError('Life loss requires one opponent target')
            schema_={k:v for k,v in groups[0].items() if k!='id'}
        elif groups:raise ValueError('Controller life gain has no target')
        required=node_capabilities(effects=effects,target_schema=schema_,mechanic_ids=branch.get('mechanics',()))
        if not required or FrozenMap(effects[0])!=FrozenMap(effect(mode)):raise ValueError('Turn-life mode changed its recipient or direction')
        deps.update(required)
    return tuple(sorted(deps))


def is_closed(program):
    try:
        required = runtime_dependencies(program)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'triggered_ability','triggered_ability_copy'} or item.context.get('currently_resolving') is not True
            or item.context.get('event')!='step.begin' or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or len(item.modes)!=1):raise ValueError('Turn-life result lost its original selected end-step mode')
    selected=item.modes[0];mode='lost' if selected=='mode_1' else 'gained' if selected=='mode_2' else None
    if mode is None or FrozenMap(raw)!=FrozenMap(effect(mode)):raise ValueError('Turn-life mode changed after selection')
    if mode=='lost':
        if item.context.get('targets_revalidated') is not True or len(item.targets)!=1 or item.targets[0] is None:
            raise ValueError('Life loss needs its original legal opponent target')
        player=item.targets[0]
        if player==item.controller or player not in host.active_seats:raise ValueError('Life loss target is no longer an opponent')
    else:player=item.controller
    history=host.state.turn_history;turn=host.state.turn_sequence
    if history is None or type(history.schema_version) is not int or history.schema_version!=1 or history.turn_sequence!=turn:
        raise ValueError('Current-turn life history is unavailable')
    kind='player_lost_life' if mode=='lost' else 'player_gained_life'
    events=current_turn_history_events(history,turn_sequence=turn,kind=kind)
    rows=[]
    for event in events:
        if type(event.target) is not str or not event.target or type(event.amount) is not int or event.amount<0:
            raise ValueError('Turn-life history requires committed player and amount facts')
        rows.append((event.target,event.amount))
    amount=native_player_turn_life_sum(player,rows)
    if amount is None:raise ValueError('Turn-life history cannot be reduced')
    if not amount:return None
    return {'op':'life','player':player,'delta':-amount if mode=='lost' else amount}
