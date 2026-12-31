"""Draw then choose one owned land from private hand or public graveyard."""
from ..native_rules import native
native_draw_hand_or_graveyard_land_text = native.native_draw_hand_or_graveyard_land_text
from ..replacement.immutable import FrozenMap
CAPABILITY='zone.move.optional_hand_or_graveyard_land'
MECHANIC='optional-hand-or-graveyard-land-entry'
OPERATION='choose_hand_or_graveyard_land_entry'
DRAW={'op':'draw','player':'$controller','count':1,'private':True}
CHOICE={'op':OPERATION,'player':'$controller','schema_version':1}

def template(text):
    if not native_draw_hand_or_graveyard_land_text(' '.join(text.split())):return None
    return 'draw-hand-or-graveyard-land-entry-v1',(DRAW,CHOICE),None,(MECHANIC,)

def node_dependencies(effects,target_schema,mechanics):
    if target_schema is not None or MECHANIC not in mechanics or tuple(map(FrozenMap,effects))!=(FrozenMap(DRAW),FrozenMap(CHOICE)):return ()
    return (CAPABILITY,'zone.draw.library_to_hand','zone.change.destination_replacement','trigger.placement.apnap')

def runtime_dependencies(program):
    if not any(row.get('op')==OPERATION for row in program.effects):return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    required=node_dependencies(program.effects,program.target_schema,set(program.coverage))
    condition={'field':'controller','op':'eq','value':'$source.controller'}
    if (not required or program.event!='creature.attacks' or program.active_zone!='battlefield'
        or FrozenMap(program.event_condition or {})!=FrozenMap(condition) or program.cost_schema is not None
        or program.handlers or not {'one_or_more_event_batch',CURRENT_ABILITY_FRAGMENT_COVERAGE}<=set(program.coverage)):
        raise ValueError('Draw and land entry require one controller attack declaration')
    return required
