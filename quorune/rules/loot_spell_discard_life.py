"""Loot and life change gated by the actual selected discard transaction."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_loot_discard_spell_life_text,native_discarded_spell_qualifies
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap,freeze_value,thaw_value
from .committed_quantity_followups import CommittedQuantityFollowup

CAPABILITY='activation.resolution.loot_spell_discard_life'
MECHANIC='loot-spell-discard-opponent-life'
OPERATION='loot_committed_spell_discard_life'
DEPENDENCIES=(CAPABILITY,'zone.draw.library_to_hand','choice.affected_player.fixed_controller_discard',
    'zone.change.destination_replacement','life.change.effect')


def effects():return ({'op':'draw','player':'$controller','count':1,'private':True},
    {'op':OPERATION,'schema_version':1,'player':'$controller'})


def template(text):
    if not native_loot_discard_spell_life_text(' '.join(text.split())):return None
    return 'loot-committed-spell-discard-life-v1',effects(),None,(MECHANIC,'cr-121-drawing-a-card')


def node_capabilities(actual,target_schema,active_zone,cost_schema):
    from .owner_library_position_shapes import has_exact_tap_price
    if (target_schema is None and active_zone=='battlefield' and has_exact_tap_price(cost_schema)
            and tuple(map(FrozenMap,actual))==tuple(map(FrozenMap,effects()))):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op')==OPERATION for e in program.effects):return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    if ((program.event,program.active_zone)!=('activate','battlefield') or len(program.handlers)!=1
            or program.event_condition is not None or program.trigger_limit is not None or program.provenance.get('granted_only')):
        raise ValueError('Loot life result requires one original tap activation')
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    required=node_capabilities(program.effects,program.target_schema,program.active_zone,program.cost_schema)
    if (not required or ability.builtin_semantic_key!=program.key or program.ability_id!=f'ability:{ability.ability_id}'
            or ability.target_schema is not None or ability.sorcery_speed or ability.mana_ability
            or not native_loot_discard_spell_life_text(' '.join(ability.effect_text.split()))
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)):
        raise ValueError('Loot life result lost its exact activation and committed discard')
    return required


@dataclass(frozen=True,slots=True)
class LootSpellDiscardIntent:
    actor:str
    stack_ref:str
    ref:str
    logical_object_id:str
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref,self.ref,self.logical_object_id)):
            raise ValueError('Loot requires its original hand incarnation and resolving stack')
        value=freeze_value(self.replacement_selections,field='loot discard replacements')
        if not isinstance(value,tuple):raise ValueError('Loot replacements require a sequence')
        object.__setattr__(self,'replacement_selections',value)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'ref':self.ref,'logical_object_id':self.logical_object_id}


def decode_intent(value):
    if not isinstance(value,Mapping) or set(value)!={'actor','stack_ref','ref','logical_object_id'}:
        raise ValueError('Loot discard replacement identity has closed fields')
    return LootSpellDiscardIntent(**value).identity()


def execute(host,intent):
    from ..discard_effect_origin import _capture_discard_origin
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    item=next((entry for entry in host.state.stack if entry.ref==intent.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {'activated_ability','activated_ability_copy'} or item.controller!=intent.actor
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('The committed discard needs its original trusted resolving ability')
    card=next((c for c in host.state.cards.values() if c.ref==intent.ref),None)
    if (card is None or card.zone!='hand' or card.owner!=intent.actor or card.logical_object_id!=intent.logical_object_id
            or not card.is_card_object):raise GameRuleError('The selected hand card changed before discard')
    data=host._effective_card_data(card);types,_,_=host._type_parts(str(data.get('type_line') or ''))
    prior=card.logical_object_id
    ZoneTransitionOwner(host).move_card(card.object_id,'graveyard',reason='Loot discard',semantic_events=True,
        transition_kind=ZoneTransitionKind.DISCARD,discard_effect_origin=_capture_discard_origin(host.state,item),
        replacement_selections=intent.replacement_selections)
    current=host.state.cards.get(card.object_id)
    discarded=current is not None and current.logical_object_id!=prior and current.zone!='hand'
    if not native_discarded_spell_qualifies(discarded,sorted(types)):
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({'op':'lose_life_each_opponent','amount':1}),
        FrozenMap({'op':'life','player':intent.actor,'delta':1})))


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
