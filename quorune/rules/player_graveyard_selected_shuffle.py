"""One target player and up to three cards owned in that player's graveyard."""
from collections.abc import Mapping
from _quorune_rules_native import native_player_graveyard_shuffle_text
from ..replacement.immutable import FrozenMap

CAPABILITY='library.shuffle.target_player_selected_graveyard_cards'
MECHANIC='target-player-graveyard-selected-shuffle'
OPERATION='shuffle_target_player_selected_graveyard'
PREDICATE='target_player_graveyard_cards_v1'
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','zone.change.destination_replacement','library.shuffle.fixed_controller')


def target_schema():return {'groups':[
    {'id':'player','zones':['player'],'categories':['player'],'count':1},
    {'id':'cards','zones':['graveyard'],'categories':['card'],'min':0,'max':3,
     'predicate':PREDICATE,'same_owner':True}], 'same_player_groups':[['player','cards']]}


def effect():return {'op':OPERATION,'schema_version':1,'player':'$target_group.player.0','cards':'$target_group.cards'}


def template(text):
    if not native_player_graveyard_shuffle_text(' '.join(text.split())):return None
    return 'target-player-selected-graveyard-shuffle-v1',(effect(),),target_schema(),(MECHANIC,'cr-115-targets')


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if (MECHANIC in mechanic_ids and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect())
            and FrozenMap(target_schema or {})==FrozenMap(globals()['target_schema']())):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    schema=program.target_schema
    modes=schema.get('modes') if isinstance(schema,Mapping) else None
    def contains_marker(value):
        if isinstance(value,Mapping):
            return value.get('op')==OPERATION or value.get('predicate')==PREDICATE or any(contains_marker(v) for v in value.values())
        if isinstance(value,(tuple,list)):return any(contains_marker(v) for v in value)
        return False
    marked=CAPABILITY in program.capability_dependencies or contains_marker((program.effects,program.target_schema,program.handlers))
    if not marked:return ()
    if ((program.event,program.active_zone)!=('resolve','stack') or not program.ability_id.startswith('spell:')
            or program.effects or program.handlers or program.event_condition is not None or not isinstance(modes,Mapping)):
        raise ValueError('Targeted graveyard shuffle requires its original modal spell')
    branches=[mode for mode in modes.values() if isinstance(mode,Mapping)
              and any(isinstance(e,Mapping) and e.get('op')==OPERATION for e in mode.get('effects',()))]
    if len(branches)!=1:raise ValueError('The original modal spell must have one such shuffle branch')
    branch=branches[0]
    expected={**target_schema(),'group_scope':'mode','effects':[effect()],'mechanics':[MECHANIC,'cr-115-targets']}
    if FrozenMap(branch)!=FrozenMap(expected) or not node_capabilities(effects=branch['effects'],
            target_schema={k:v for k,v in branch.items() if k not in {'effects','mechanics','group_scope'}},
            mechanic_ids=branch['mechanics']):
        raise ValueError('The target player and owned graveyard group changed')
    return DEPENDENCIES


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'spell','spell_copy'} or item.context.get('currently_resolving') is not True
            or item.context.get('targets_revalidated') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('The shuffle lost its original trusted modal spell')
    modes=program.target_schema['modes']
    selected=[name for name in item.modes if any(e.get('op')==OPERATION for e in modes[name].get('effects',()))]
    if len(selected)!=1:raise ValueError('The shuffle mode was not selected exactly once')
    mode=selected[0];groups=item.context.get('target_groups_current')
    if not isinstance(groups,Mapping):raise ValueError('The original target groups are unavailable')
    player_group=groups.get(mode+':player');card_group=groups.get(mode+':cards')
    if (not isinstance(player_group,(list,tuple)) or len(player_group)!=1
            or not isinstance(card_group,(list,tuple)) or len(card_group)>3):
        raise ValueError('Target player or card cardinality changed')
    player=player_group[0]
    if player is None:return None
    if type(player) is not str or not player or any(ref is not None and (type(ref) is not str or not ref) for ref in card_group):
        raise ValueError('The target player or cards are malformed')
    cards=[ref for ref in card_group if ref is not None]
    if len(cards)!=len(set(cards)):raise ValueError('The target cards must remain distinct')
    return {'op':OPERATION,'schema_version':1,'actor':item.controller,'player':player,'cards':cards}
