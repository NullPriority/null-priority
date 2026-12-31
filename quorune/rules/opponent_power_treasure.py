"""Count each current opponent with a qualifying creature once at resolution."""
from collections.abc import Mapping
from ..native_rules import native
native_opponent_power_treasure_text = native.native_opponent_power_treasure_text
native_opponent_power_treasure_count = native.native_opponent_power_treasure_count
from ..fixed_token_production import treasure_token_effect
from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import fixed_followup_capabilities

CAPABILITY='token.creation.opponents_with_power_four_creature'
KIND='opponents_with_power_four_creature'
MECHANIC='opponents-with-power-four-creature-treasure'
AMOUNT=FrozenMap({'kind':KIND,'schema_version':1})

def effect():return {**treasure_token_effect(1),'quantity':dict(AMOUNT)}

def template(text):
    if not native_opponent_power_treasure_text(' '.join(text.split())):return None
    return 'opponents-power-four-treasure-v1',(effect(),),None,(MECHANIC,)

def node_dependencies(effects,target_schema,mechanics):
    if target_schema is not None or MECHANIC not in mechanics or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect()):return ()
    return (CAPABILITY,*fixed_followup_capabilities(treasure_token_effect(1)),'trigger.placement.apnap')

def runtime_dependencies(program):
    if not any(isinstance(row,Mapping) and row.get('quantity')==dict(AMOUNT) for row in program.effects):return ()
    dependencies=node_dependencies(program.effects,program.target_schema,set(program.coverage))
    if not dependencies or program.event!='saga.chapter.4' or program.active_zone!='battlefield' or program.cost_schema is not None or program.event_condition is not None or program.handlers:
        raise ValueError('Opponent power count requires its original untargeted fourth Saga chapter')
    return dependencies

def uses(value):return isinstance(value,Mapping) and value.get('kind')==KIND

def resolve(host,value,item):
    if FrozenMap(value)!=AMOUNT:raise ValueError('Invalid opponent power count')
    seats=tuple(host.active_seats)
    if item.controller not in seats: return 0
    creatures=[]
    for card in host.state.cards.values():
        if card.zone!='battlefield' or card.phased_out or card.controller not in seats or card.controller==item.controller:continue
        data=host._effective_card_data(card)
        types,_,_=host._type_parts(str(data.get('type_line') or ''))
        if 'creature' in types:creatures.append((card.controller,host._numeric_stat(card.object_id,'power')))
    return native_opponent_power_treasure_count(item.controller,list(seats),creatures)
