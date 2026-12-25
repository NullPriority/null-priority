"""The original fixed Waterbend Ward cost behind its versioned Ward fragment."""
from dataclasses import dataclass
from ..native_rules import native
native_ward_waterbend_cost = native.native_ward_waterbend_cost
native_ward_waterbend_can_tap = native.native_ward_waterbend_can_tap
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap,freeze_value,thaw_value
from ..waterbend import FixedWaterbendCost
from ..semantic_runtime.ability_fragments import WardAbilityFragmentHandler,_fragment
from ..semantic_runtime.context import SemanticNodeError
from ..trigger_participation import WardSpec
from .rdup_5_common import decode_closed_intent

CAPABILITY='trigger.keyword.ward.fixed_waterbend'
HANDLER='ability.trigger.ward.fixed-waterbend.v1'
VERSION=7


def parse_cost(text):
    return native_ward_waterbend_cost(' '.join(text.strip().split()).replace('–','—'))


@dataclass(frozen=True,slots=True)
class WardWaterbendAbilityFragmentHandler(WardAbilityFragmentHandler):
    handler_id:str=HANDLER
    capability_dependencies:tuple[str,...]=(CAPABILITY,'cost.waterbend.fixed')
    def validate(self,descriptor):
        spec=_fragment(descriptor,handler_id=self.handler_id,event=self.event,expected_type=WardSpec)
        if spec.schema_version!=VERSION or type(spec.waterbend_cost) is not int or spec.waterbend_cost<1:
            raise SemanticNodeError('Waterbend Ward requires its exact fixed typed cost')
        return spec


def choice_candidates(query,actor):
    return tuple(row for row in query.objects(zones=('battlefield',),controller=actor)
        if native_ward_waterbend_can_tap(row.controller==actor,row.zone=='battlefield',row.tapped,row.phased_out,
                                        'artifact' in row.types,'creature' in row.types))


def payable(host,actor,amount):
    from .waterbend_payments import select_waterbend_payment
    return select_waterbend_payment(host,actor,FixedWaterbendCost(amount),{'GENERIC':amount},{},
                                    hint=True,spend_context=None) is not None


@dataclass(frozen=True,slots=True)
class WardWaterbendPaymentIntent:
    actor:str
    ward_stack:str
    target_stack:str
    amount:int
    objects:tuple
    replacement_selections:tuple=()
    def __post_init__(self):
        if (any(type(v) is not str or not v for v in (self.actor,self.ward_stack,self.target_stack))
                or type(self.amount) is not int or self.amount<1 or not isinstance(self.objects,(tuple,list))):
            raise ValueError('Waterbend Ward requires its payer, stack items and fixed amount')
        objects=freeze_value(self.objects,field='Waterbend Ward selected permanents')
        if (not isinstance(objects,tuple) or len(objects)>self.amount or any(not isinstance(v,FrozenMap)
            or set(v)!={'ref','logical_object_id'} or any(type(x) is not str or not x for x in v.values()) for v in objects)
                or len({v['ref'] for v in objects})!=len(objects)):
            raise ValueError('Waterbend Ward requires distinct offered permanent incarnations')
        object.__setattr__(self,'objects',objects)
        selections=freeze_value(self.replacement_selections,field='Waterbend Ward replacements')
        if not isinstance(selections,tuple) or any(not isinstance(v,FrozenMap) and (type(v) is not str or not v) for v in selections):
            raise ValueError('Waterbend Ward replacement selections are malformed')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):
        return {'actor':self.actor,'ward_stack':self.ward_stack,'target_stack':self.target_stack,
                'amount':self.amount,'objects':thaw_value(self.objects)}


def decode_intent(value):
    return decode_closed_intent(
        value,
        frozenset({'actor','ward_stack','target_stack','amount','objects'}),
        WardWaterbendPaymentIntent,
        'Waterbend Ward intent has a closed replacement identity',
    )


def execute_payment(host,intent):
    from .waterbend_payments import (select_waterbend_payment,validate_waterbend_payment,
        tap_waterbend_objects,dispatch_waterbend_occurrence)
    from ..replacement_effects import ReplacementChoiceRequired
    ward=next((row for row in host.state.stack if row.ref==intent.ward_stack),None)
    target=next((row for row in host.state.stack if row.ref==intent.target_stack),None)
    if (ward is None or ward.semantic_key!='builtin:ward' or ward.context.get('currently_resolving') is not True
            or ward.context.get('payer')!=intent.actor or ward.context.get('target_stack')!=intent.target_stack
            or target is None or target.controller!=intent.actor):
        raise GameRuleError('Waterbend Ward lost its original targeting stack item or payer')
    spec=WardSpec.from_dict(ward.context.get('ward_spec'))
    if spec.schema_version!=VERSION or spec.waterbend_cost!=intent.amount:
        raise GameRuleError('Waterbend Ward lost its original cost')
    expected={v['ref']:v['logical_object_id'] for v in intent.objects}
    response={'waterbend_cards':list(expected),'pay':'auto'}
    selected=select_waterbend_payment(host,intent.actor,FixedWaterbendCost(intent.amount),{'GENERIC':intent.amount},
                                      response,hint=False,spend_context=None)
    if selected is None:raise GameRuleError('Waterbend Ward is no longer payable')
    requirements,cards,payment,_=selected
    if any(expected.get(card.ref)!=card.logical_object_id for card in cards):
        raise GameRuleError('Waterbend Ward permanent incarnation changed')
    selections=tuple(intent.replacement_selections);journal={}
    for index in range(len(selections)+1):
        try:
            with host.transaction():
                current=validate_waterbend_payment(host,intent.actor,payment.to_dict(),cost=FixedWaterbendCost(intent.amount))
                host._pay_for_cost(intent.actor,requirements,{**response,'_mana_replacement_selections':journal},
                    exclude_sources={card.object_id for card in current},spend_context=None)
                current=validate_waterbend_payment(host,intent.actor,payment.to_dict(),cost=FixedWaterbendCost(intent.amount))
                tap_waterbend_objects(host,intent.actor,current,reason='Waterbend Ward cost')
                dispatch_waterbend_occurrence(host,intent.actor,payment,source_ref=ward.context['targeted_permanent'],reason='Waterbend Ward cost')
                if index!=len(selections):raise GameRuleError('Waterbend Ward has unused replacement choices')
            return
        except ReplacementChoiceRequired as required:
            if index==len(selections):raise
            pending=required.pending
            if pending.event_order_options:raise GameRuleError('Waterbend Ward cannot change its payment event order')
            event=required.batch.events[pending.event_index]
            if event.kind not in {'zone.change','counter.place','damage'} or not event.event_id:
                raise GameRuleError('Waterbend Ward payment replacement is unrepresented')
            journal.setdefault(event.event_id,[]).append(thaw_value(selections[index]))
