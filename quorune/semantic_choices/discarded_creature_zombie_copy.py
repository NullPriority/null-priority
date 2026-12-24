"""Pay optional mana before copying the original discarded-card incarnation."""
from dataclasses import dataclass
from _quorune_rules_native import native_discard_copy_answer, native_discard_copy_choice
from ..replacement.immutable import FrozenMap
from ..rules.discarded_creature_zombie_copy import OPERATION,COPY_OPERATION,CAPABILITY,PRICE
from ..semantic_runtime.intents import PayManaCostIntent
from .model import ScalarChoice,SemanticChoiceRequest,SemanticChoicePreparation,SemanticChoiceCompletion,SemanticChoiceError
from .model import intent_completion, requested_preparation

@dataclass(frozen=True,slots=True)
class DiscardedCreatureZombieCopyHandler:
    operation:str=OPERATION
    handler_id:str='choice.discard.paid-zombie-copy.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','601.2','608.2','707.9')
    capability_dependencies:tuple[str,...]=(CAPABILITY,'effect.choice.optional_fixed_mana_payment')
    continuation_fields:tuple[str,...]=('schema_version','player','discarded','cost')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=('prompt','payable')
    mutation_path:tuple[str,...]=('PayManaCostIntent','copy-token recipe')
    replay_fixture:str='paid-discard-creature-zombie-copy'
    test_modules:tuple[str,...]=('tests.test_hashaton_discard_copy',)
    def prepare(self,effect,context):
        if not native_discard_copy_choice(effect, context.actor, context.stack_controller):
            raise SemanticChoiceError('Discard-copy payment lost its resolving controller')
        payable=context.query.cost_is_affordable(context.actor,PRICE)
        choice=ScalarChoice('pay',legal_values=(False,True) if payable else (False,),value_type='boolean')
        return requested_preparation(
            prompt='Pay {2}{U} to create the tapped Zombie copy?',
            choice=choice,
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,'payment_kind':'mana','payable':payable}),
            continuation_effect=FrozenMap(effect),
        )
    def complete(self,continuation,response,query):
        actor = continuation.semantic_frame.controller
        effect = continuation.effect
        pay = native_discard_copy_answer(effect, response, actor, list(query.active_seats))
        if pay is None:
            raise SemanticChoiceError('Choose whether to pay for the original discard copy')
        if not pay:return SemanticChoiceCompletion()
        if not query.cost_is_affordable(actor,PRICE):raise SemanticChoiceError('Discard-copy mana is unavailable')
        intent=PayManaCostIntent(actor=actor,player=actor,requirements=FrozenMap(PRICE),reason=continuation.note,
            event_code='optional_cost.paid',message=f'{actor} paid for a discarded-card copy.',details=FrozenMap({'stack':continuation.stack_ref,'cost':PRICE}))
        child=FrozenMap({'op':COPY_OPERATION,'schema_version':1,'player':actor,'discarded':effect['discarded']})
        return intent_completion(intent=intent, prepend_effects=(child,))
