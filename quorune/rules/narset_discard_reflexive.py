"""Narset's optional discard creates its own mana-value damage trigger."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..native_rules import native
native_narset_minus = native.native_narset_minus
native_narset_discard_damage = native.native_narset_discard_damage
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, freeze_value
from .rdup_5_common import decode_closed_intent

CAPABILITY='trigger.reflexive.optional_nonland_discard_mana_damage'
MECHANIC='loyalty-nonland-discard-reflexive-damage'
OPERATION='narset_optional_discard_reflexive'
RECEIPT='narset_discard_reflexive_receipt_v1'
DEPENDENCIES=(CAPABILITY,'zone.draw.library_to_hand','choice.affected_player.fixed_controller_discard',
              'zone.change.destination_replacement','trigger.reflexive.fixed_action_result',
              'damage.amount.positive','target.revalidate_resolution','trigger.placement.apnap')


def child():
    from ..compiler.damage_templates import fixed_damage_effect_template
    from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION,ReflexiveTriggerProgram
    value=fixed_damage_effect_template('Narset deals 1 damage to target creature or planeswalker.',card_name='Narset of the Ancient Way')
    if value is None:raise ValueError('The fixed targeted damage owner is unavailable')
    _,effects,target,mechanics=value.compiled()
    return ReflexiveTriggerProgram(effects,target,mechanics,schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)


def effects():return ({'op':'draw','player':'$controller','count':1,'private':True},
                     {'op':OPERATION,'schema_version':1,'player':'$controller'})


def node_capabilities(actual,target_schema,mechanics):
    if (target_schema is not None or MECHANIC not in mechanics
            or tuple(FrozenMap(e) for e in actual)!=tuple(FrozenMap(e) for e in effects())):return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or any(e.get('op')==OPERATION for e in program.effects)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('activate','battlefield') or not program.ability_id.startswith('ability:')
            or not node_capabilities(program.effects,program.target_schema,program.coverage)
            or len(program.handlers)!=1 or program.cost_schema is None or program.event_condition is not None
            or program.trigger_limit is not None):
        raise ValueError('Discard reflexive requires its complete original loyalty activation')
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..compiler.activated_costs import activated_ability_cost
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.loyalty_delta!=-2 or not native_narset_minus(' '.join(ability.effect_text.split()))
            or ability.builtin_semantic_key!=program.key or not ability.compiled_cost or ability.target_schema is not None
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)):
        raise ValueError('Discard reflexive lost its original minus-two catalog')
    return DEPENDENCIES


def template(text):
    if not native_narset_minus(' '.join(text.split())):return None
    return 'loyalty-draw-discard-nonland-reflexive-damage-v1',effects(),None,(MECHANIC,'cr-121-drawing-a-card')


@dataclass(frozen=True,slots=True)
class NarsetDiscardIntent:
    actor:str
    stack_ref:str
    ref:str
    logical_object_id:str
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref,self.ref,self.logical_object_id)):
            raise ValueError('Discard reflexive needs one exact parent and hand incarnation')
        selections=freeze_value(self.replacement_selections,field='Narset discard replacements')
        if not isinstance(selections,tuple):raise ValueError('Narset discard replacements must be a sequence')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'ref':self.ref,'logical_object_id':self.logical_object_id}


def decode_intent(value):
    return decode_closed_intent(
        value,
        frozenset({'actor','stack_ref','ref','logical_object_id'}),
        NarsetDiscardIntent,
        'Narset discard replacement identity has closed fields',
    )


def execute_discard(host,intent):
    from ..public_quantity_reductions import public_mana_value
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    from .reflexive_triggers import _place_reflexive_trigger,resolving_reflexive_source
    item=next((row for row in host.state.stack if row.ref==intent.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind!='activated_ability' or item.controller!=intent.actor
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('The discard needs its original trusted resolving loyalty ability')
    card=next((c for c in host.state.cards.values() if c.ref==intent.ref),None)
    if (card is None or card.zone!='hand' or card.owner!=intent.actor or card.logical_object_id!=intent.logical_object_id
            or not card.is_card_object):raise GameRuleError('The chosen hand card changed before discard')
    data=host._effective_card_data(card);types,_,_=host._type_parts(str(data.get('type_line') or ''))
    mana_value=public_mana_value(data);prior=card.logical_object_id
    from ..discard_effect_origin import _capture_discard_origin
    ZoneTransitionOwner(host).move_card(card.object_id,'graveyard',reason='Narset optional discard',semantic_events=True,
        transition_kind=ZoneTransitionKind.DISCARD,discard_effect_origin=_capture_discard_origin(host.state,item),
        replacement_selections=intent.replacement_selections)
    current=host.state.cards.get(card.object_id)
    discarded=current is not None and current.logical_object_id!=prior and current.zone!='hand'
    amount=native_narset_discard_damage('land' not in types,mana_value)
    if not discarded or amount is None:return None
    consequence=child();source_id,source_context=resolving_reflexive_source(host,item,consequence)
    source_context[RECEIPT]={'schema_version':1,'parent_program':program.key,'discarded_identity':prior,
                             'actor':intent.actor,'mana_value':amount}
    return _place_reflexive_trigger(host,item,consequence,source_id=source_id,source_context=source_context)


def bind_reflexive_damage(host,item,effects):
    receipt=item.context.get(RECEIPT)
    if receipt is None:return effects
    if (not isinstance(receipt,Mapping) or set(receipt)!={'schema_version','parent_program','discarded_identity','actor','mana_value'}
            or type(receipt['schema_version']) is not int or receipt['schema_version']!=1
            or receipt['actor']!=item.controller or type(receipt['mana_value']) is not int or receipt['mana_value']<0
            or type(receipt['discarded_identity']) is not str or not receipt['discarded_identity']):
        raise GameRuleError('Discard reflexive damage receipt is malformed')
    program=host.semantics.get(receipt['parent_program'])
    consequence=child()
    if (program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or tuple(FrozenMap(e) for e in effects)!=tuple(consequence.effects)):
        raise GameRuleError('Discard reflexive damage lost its admitted original parent')
    return [{**dict(effects[0]),'amount':receipt['mana_value']}]
