"""Target a current nonland controller using sealed distinct Pirate damage sources."""
from collections.abc import Mapping
from _quorune_rules_native import native_pirate_damage_control_text,native_distinct_pirates_damaged_player
from ..damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from ..replacement.immutable import FrozenMap
from ..turn_history import current_turn_history_events

CAPABILITY='target.controller.distinct_pirate_combat_damage_three'
MECHANIC='target-controller-three-distinct-pirate-damage'
PREDICATE='controller_three_pirate_damage_v1'
DEPENDENCIES=(CAPABILITY,'condition.history.fixed_public_query','target.revalidate_resolution',
    'continuous.control.fixed_resolution','trigger.placement.apnap')


def schema():return {'zones':['battlefield'],'categories':['permanent'],'types_none':['land'],
    'predicate':PREDICATE,'count':1}
def effect():return {'op':'gain_control','card':'$target.0','controller':'$controller','duration':'zone_object','source':'$source'}
def template(text):
    if not native_pirate_damage_control_text(' '.join(text.split())):return None
    return 'target-controller-three-pirate-damage-control-v1',(effect(),),schema(),(MECHANIC,'cr-115-targets')


def target_matches(host,row):
    player=row.get('controller');history=host.state.turn_history;turn=host.state.turn_sequence
    if (row.get('zone')!='battlefield' or row.get('category')!='permanent' or type(player) is not str
            or player not in host.active_seats or history is None or type(history.schema_version) is not int
            or history.schema_version!=1 or history.turn_sequence!=turn):return False
    events=current_turn_history_events(history,turn_sequence=turn,kind='player_damaged')
    rows=[]
    for event in events:
        if type(event.target) is not str or not event.target or type(event.amount) is not int or event.amount<0:
            raise ValueError('Pirate damage history requires actual player and amount facts')
        rows.append((event.target,event.object_incarnation or '',COMBAT_DAMAGE_HISTORY_MARKER in event.types,
                     'pirate' in event.types,event.amount))
    count=native_distinct_pirates_damaged_player(player,rows)
    if count is None:raise ValueError('Pirate damage source history is malformed')
    return count>=3


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if (MECHANIC in mechanic_ids and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect())
            and FrozenMap(target_schema or {})==FrozenMap(schema())):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    def marked(value):
        if isinstance(value,Mapping):return value.get('predicate')==PREDICATE or any(marked(v) for v in value.values())
        return isinstance(value,(tuple,list)) and any(marked(v) for v in value)
    if CAPABILITY not in program.capability_dependencies and not marked((program.effects,program.target_schema,program.handlers)):return ()
    condition={'all':[{'field':'player','op':'eq','value':'$source.controller'},{'field':'step','op':'eq','value':'end_step'}]}
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if (not required or (program.event,program.active_zone)!=('step.begin','battlefield')
            or not program.ability_id.startswith('trigger:') or FrozenMap(program.event_condition or {})!=FrozenMap(condition)
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError('Pirate damage control requires its original end-step target and indefinite result')
    return DEPENDENCIES
