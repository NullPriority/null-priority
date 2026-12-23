"""Private optional discard for an admitted reflexive loyalty result."""
from dataclasses import dataclass
from ..replacement.immutable import FrozenMap
from ..rules.narset_discard_reflexive import CAPABILITY,OPERATION,NarsetDiscardIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import automatic_preparation, intent_completion, requested_preparation


@dataclass(frozen=True,slots=True)
class NarsetDiscardChoice:
    operation:str=OPERATION
    handler_id:str='choice.loyalty.optional-discard-reflexive.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','603.12','608.2','701.8')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','schema_version','_hand','_stack_ref')
    private_data:tuple[str,...]=('controller hand identities',)
    projected_fields:tuple[str,...]=('prompt','cards','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('NarsetDiscardIntent','QueueReflexiveTriggerIntent')
    replay_fixture:str='narset-optional-discard-reflexive-damage'
    test_modules:tuple[str,...]=('tests.test_narset_loyalty',)
    def prepare(self,effect,context):
        if (set(effect)!={'op','schema_version','player'} or effect['op']!=OPERATION
                or type(effect['schema_version']) is not int or effect['schema_version']!=1
                or effect['player']!=context.actor or context.actor!=context.stack_controller):
            raise SemanticChoiceError('Narset discard lost its original resolving controller')
        rows=tuple(sorted(context.query.objects(zones=('hand',),owner=context.actor),key=lambda row:row.ref))
        if not rows:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No hand card can be discarded.')
        return requested_preparation(
            prompt='You may discard one card.',
            choice=ObjectChoice(
                field_name='cards',
                legal_refs=tuple(row.ref for row in rows),
                zones=('hand',),
                minimum=0,
                optional=True,
                visibility='actor_private',
                owner_relation='you',
            ),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,
                'cards':[{'ref':row.ref,'name':row.printed_name} for row in rows]}),
            continuation_effect=FrozenMap({**effect,'_stack_ref':context.stack_ref,'_hand':{row.ref:row.logical_object_id for row in rows}}),
        )
    def complete(self,continuation,response,query):
        effect=continuation.effect;refs=response.get('cards')
        if (set(effect)!={'op','schema_version','player','_hand','_stack_ref'} or effect['_stack_ref']!=continuation.stack_ref
                or set(response)-{'action','action_id','choice_schema','cards'} or not isinstance(refs,(list,tuple))
                or len(refs)>1 or any(type(ref) is not str for ref in refs)):
            raise SemanticChoiceError('Choose at most one original hand card')
        if not refs:return SemanticChoiceCompletion()
        row=query.object(refs[0],zones=('hand',));actor=effect['player']
        if row is None or row.owner!=actor or effect['_hand'].get(refs[0])!=row.logical_object_id:
            raise SemanticChoiceError('The original hand incarnation changed')
        return intent_completion(intent=NarsetDiscardIntent(actor,continuation.stack_ref,row.ref,row.logical_object_id))
