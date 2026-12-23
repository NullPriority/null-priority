"""Public Waterbend selections for an original Ward payment choice."""
from ..replacement.immutable import FrozenMap
from ..rules.ward_waterbend import WardWaterbendPaymentIntent,choice_candidates
from .model import ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import intent_completion, requested_preparation


def prepare_ward_waterbend(effect,context,amount):
    rows=choice_candidates(context.query,context.actor)
    payable=context.query.cost_is_affordable(context.actor,{'GENERIC':amount})
    objects={row.ref:row.logical_object_id for row in rows}
    choice=ObjectChoice(field_name='waterbend_cards',legal_refs=tuple(objects),zones=('battlefield',),
        minimum=0,maximum=min(amount,len(objects)),optional=True,controller_relation='you',
        schema_extras=FrozenMap({'pay':{'type':'boolean','legal_values':[False,True] if payable else [False]}}))
    return requested_preparation(
        prompt=f'Pay Waterbend {{{amount}}} by tapping artifacts or creatures and paying the rest, or decline.',
        choice=choice,
        public_context=FrozenMap({'stack':context.stack_ref,'target_stack':effect['stack'],
            'operation':'ward_counter_unless_pay','payment_kind':'waterbend','payable':payable}),
        continuation_effect=FrozenMap({**dict(effect),'_choice_actor':context.actor,'_stack_label':context.stack_label,
            '_waterbend_objects':objects,'_waterbend_payable':payable,'_ward_stack':context.stack_ref}),
    )


def complete_ward_waterbend(effect,response,query,amount,*,payer):
    if (type(response.get('pay')) is not bool or set(response)-{'action','action_id','choice_schema','pay','waterbend_cards'}
            or effect.get('_choice_actor')!=payer or type(effect.get('_waterbend_payable')) is not bool
            or not isinstance(effect.get('_waterbend_objects'),dict) and not isinstance(effect.get('_waterbend_objects'),FrozenMap)):
        raise SemanticChoiceError('Waterbend Ward response is malformed')
    refs=response.get('waterbend_cards',[])
    if not isinstance(refs,(list,tuple)) or any(type(ref) is not str for ref in refs) or len(refs)!=len(set(refs)):
        raise SemanticChoiceError('Waterbend Ward requires distinct selected permanents')
    if not response['pay']:
        if refs:raise SemanticChoiceError('Declining Ward cannot tap permanents')
        return SemanticChoiceCompletion()
    if not effect['_waterbend_payable'] or len(refs)>amount:
        raise SemanticChoiceError('Waterbend Ward is not payable')
    rows={row.ref:row for row in choice_candidates(query,payer)}
    if any(ref not in rows or effect['_waterbend_objects'].get(ref)!=rows[ref].logical_object_id for ref in refs):
        raise SemanticChoiceError('A selected Waterbend permanent changed incarnation')
    identities=tuple({'ref':ref,'logical_object_id':rows[ref].logical_object_id} for ref in refs)
    return intent_completion(intent=WardWaterbendPaymentIntent(payer,effect['_ward_stack'],effect['stack'],amount,identities))
