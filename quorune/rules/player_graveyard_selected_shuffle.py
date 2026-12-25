"""One target player and a bounded set of cards from that player's graveyard."""
from collections.abc import Mapping
from ..native_rules import native
native_bind_selected_graveyard_shuffle = native.native_bind_selected_graveyard_shuffle
native_player_graveyard_shuffle_text = native.native_player_graveyard_shuffle_text
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program

CAPABILITY='library.shuffle.target_player_selected_graveyard_cards'
MECHANIC='target-player-graveyard-selected-shuffle'
OPERATION='shuffle_target_player_selected_graveyard'
PREDICATE='target_player_graveyard_cards_v1'
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','zone.change.destination_replacement','library.shuffle.fixed_controller')
DRAW = {'op': 'draw', 'player': '$controller', 'count': 1, 'private': True}
DRAW_CAPABILITY = 'zone.draw.library_to_hand'


def target_schema(limit=3):return {'groups':[
    {'id':'player','zones':['player'],'categories':['player'],'count':1},
    {'id':'cards','zones':['graveyard'],'categories':['card'],'min':0,'max':limit,
     'predicate':PREDICATE,'same_owner':True}], 'same_player_groups':[['player','cards']]}


def effect(limit=3):
    return {'op':OPERATION,'schema_version':1,'player':'$target_group.player.0','cards':'$target_group.cards',
            **({"card_limit": limit} if limit != 3 else {})}


def template(text):
    limit = native_player_graveyard_shuffle_text(' '.join(text.split()))
    if not limit:return None
    return 'target-player-selected-graveyard-shuffle-v1',(effect(limit),),target_schema(limit),(MECHANIC,'cr-115-targets')


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if MECHANIC not in mechanic_ids or len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    limit = effects[0].get("card_limit", 3)
    if (type(limit) is int and limit in (2, 3, 4) and FrozenMap(effects[0]) == FrozenMap(effect(limit))
            and FrozenMap(target_schema or {}) == FrozenMap(globals()['target_schema'](limit))):
        return DEPENDENCIES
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
            or program.handlers or program.event_condition is not None):
        raise ValueError('Targeted graveyard shuffle requires its original spell')
    if modes is None:
        if (program.cost_schema is not None
                or not node_capabilities(effects=program.effects[:1], target_schema=schema, mechanic_ids=program.coverage)):
            raise ValueError("The targeted shuffle must retain the announced player and card limit")
        if ("card_limit" in program.effects[0]
                or program.provenance.get("template_id") == "target-player-selected-graveyard-shuffle-v1"):
            if len(program.effects) != 1:
                raise ValueError("A standalone bounded shuffle has no followup")
            return DEPENDENCIES
        if (len(program.effects) != 2
                or FrozenMap(program.effects[1]) != FrozenMap(DRAW)
                or type(program.effects[1].get('count')) is not int
                or program.effects[1].get('private') is not True):
            raise ValueError('The targeted shuffle must precede its original controller draw')
        return (*DEPENDENCIES, DRAW_CAPABILITY)
    if not isinstance(modes, Mapping) or program.effects:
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


def is_closed_selected_shuffle_program(program):
    if len(program.effects) not in (1, 2) or program.effects[0].get('op') != OPERATION:
        return False
    return is_closed_native_program(runtime_dependencies, program)


def bind(host, item, raw):
    if raw.get('op') != OPERATION:
        return raw
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'spell', 'spell_copy'} or item.context.get('currently_resolving') is not True
            or item.context.get('targets_revalidated') is not True or program is None
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError('The shuffle lost its original trusted spell')
    required = runtime_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise ValueError('The shuffle lost its original capabilities')
    modes = program.target_schema.get('modes')
    prefix = ''
    if modes is not None:
        selected = [name for name in item.modes if any(
            e.get('op') == OPERATION for e in modes[name].get('effects', ())
        )]
        if len(selected) != 1:
            raise ValueError('The shuffle mode was not selected exactly once')
        prefix = selected[0] + ':'
    limit = 3 if prefix else program.effects[0].get("card_limit", 3)
    if raw.get("card_limit", 3) != limit:
        raise ValueError("The targeted shuffle lost its original maximum")
    bound = native_bind_selected_graveyard_shuffle(item.context.get('target_groups_current'), prefix, limit)
    if bound is None:
        return None
    player, cards = bound
    return {**effect(limit), 'actor': item.controller, 'player': player, 'cards': cards}
