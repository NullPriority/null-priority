"""A Treasure-first Saga chapter and its sacrifice-cost follow-up."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_treasure_saga_result,native_has_four_controlled_treasures
from ..errors import GameRuleError
from ..fixed_token_production import treasure_token_effect
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap,freeze_value
from .committed_quantity_followups import CommittedQuantityFollowup

CAPABILITY='saga.result.treasure_threshold_sacrifice_dragon'
MECHANIC='saga-treasure-threshold-sacrifice-dragon'
OPERATION='saga_treasure_threshold_sacrifice'
DEPENDENCIES=(CAPABILITY,'counter.producer.saga_lore','trigger.placement.apnap',
    'token.creation.fixed_definition','zone.change.destination_replacement','permanent.sacrifice.fixed_source',
    'zone.self_move.activated',*FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES['Flying'])


def dragon():return {'op':'create_token','controller':'$controller','name':'Dragon Token','quantity':1,
    'characteristics':{'type_line':'Token Creature — Dragon','literal_token_name_version':1,
        'colors':['R'],'power':'6','toughness':'6','keywords':['Flying']}}
def effects():return (treasure_token_effect(1),{'op':OPERATION,'schema_version':1,'player':'$controller'})
def template(text):
    if not native_treasure_saga_result(' '.join(text.split())):return None
    return 'saga-treasure-threshold-sacrifice-dragon-v1',effects(),None,(MECHANIC,'cr-111-tokens','flying')


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if (target_schema is None and MECHANIC in mechanic_ids and len(effects)==2
            and tuple(map(FrozenMap,effects))==tuple(map(FrozenMap,globals()['effects']()))):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op')==OPERATION for e in program.effects):return ()
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if (not required or program.event not in {'saga.chapter.1','saga.chapter.2','saga.chapter.3','saga.chapter.4'}
            or program.active_zone!='battlefield' or 'saga_chapter_dispatch' not in program.coverage
            or program.handlers or program.cost_schema is not None or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError('Treasure threshold reward needs its original complete Saga chapter')
    return required


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'triggered_ability','triggered_ability_copy'} or item.context.get('currently_resolving') is not True
            or program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies) or FrozenMap(raw)!=FrozenMap(effects()[1])):
        raise ValueError('Treasure threshold lost its original resolving Saga chapter')
    identity=item.context.get('source_logical_object_id');object_id=item.source_object_id
    if type(identity) is not str or type(object_id) is not str:raise ValueError('The original Saga incarnation is unavailable')
    return {**raw,'player':item.controller,'source_object_id':object_id,'source_identity':identity,'stack_ref':item.ref}


def enough(host,actor):
    rows=[]
    for card in host.state.cards.values():
        if card.zone!='battlefield':continue
        data=host._effective_card_data(card);_,subtypes,_=host._type_parts(str(data.get('type_line') or ''))
        rows.append((card.controller,True,card.phased_out,sorted(subtypes)))
    return native_has_four_controlled_treasures(actor,rows)


@dataclass(frozen=True,slots=True)
class SagaTreasureSacrificeIntent:
    actor:str
    stack_ref:str
    source_object_id:str
    source_identity:str
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref,self.source_object_id,self.source_identity)):
            raise ValueError('Saga sacrifice requires its original source and resolving frame')
        values=freeze_value(self.replacement_selections,field='Saga sacrifice replacements')
        if not isinstance(values,tuple):raise ValueError('Saga sacrifice replacements require a sequence')
        object.__setattr__(self,'replacement_selections',values)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'source_object_id':self.source_object_id,
                               'source_identity':self.source_identity}


def decode_intent(value):
    if not isinstance(value,Mapping) or set(value)!={'actor','stack_ref','source_object_id','source_identity'}:
        raise ValueError('Saga sacrifice replacement identity is closed')
    return SagaTreasureSacrificeIntent(**value).identity()


def execute(host,intent):
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited
    from ..source_sacrifice_model import FixedSourceSacrificeIntent
    from ..semantic_runtime.source_sacrifice import apply_fixed_source_sacrifice
    item=next((entry for entry in host.state.stack if entry.ref==intent.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {'triggered_ability','triggered_ability_copy'} or item.controller!=intent.actor
            or item.source_object_id!=intent.source_object_id or item.context.get('source_logical_object_id')!=intent.source_identity
            or item.context.get('currently_resolving') is not True or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('The Saga sacrifice lost its trusted original chapter')
    card=host.state.cards.get(intent.source_object_id)
    if (not enough(host,intent.actor) or card is None or card.zone!='battlefield' or card.phased_out
            or card.controller!=intent.actor or card.logical_object_id!=intent.source_identity or sacrifice_is_prohibited(host.state,card)):
        return CommittedQuantityFollowup(())
    attempt = apply_fixed_source_sacrifice(host, FixedSourceSacrificeIntent(
        intent.actor, intent.stack_ref, card.object_id, card.logical_object_id,
        card.ref, 'Saga chapter sacrifice', intent.replacement_selections,
    ))
    # CR 118.12 checks that the cost started. A replacement can modify its event.
    if attempt is None:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({**dragon(),'controller':intent.actor}),))
