"""Private top-window choice using the canonical library arrangement intent."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..replacement.immutable import FrozenMap
from ..rules.florian_top_selection import CAPABILITY,DESTINATION,OPERATION
from ..rules.library_selection import LibrarySelectionArrangement,LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import LibrarySelectionIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import automatic_preparation, intent_completion, requested_preparation


@dataclass(frozen=True,slots=True)
class FlorianTopSelectionHandler:
    operation:str=OPERATION
    handler_id:str='choice.library.opponent-life-loss-exile-play.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','401.2','608.2','701.16')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','count','schema_version','_stack_ref','_looked','_label')
    private_data:tuple[str,...]=('unselected library identities',)
    projected_fields:tuple[str,...]=('prompt','objects','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('LibrarySelectionIntent','grant_cast_permission')
    replay_fixture:str='florian-life-loss-private-top-exile-play'
    test_modules:tuple[str,...]=('tests.test_florian_top_selection',)
    def prepare(self,effect,context):
        if (set(effect)!={'op','schema_version','player','count'} or effect['op']!=OPERATION
                or type(effect['schema_version']) is not int or effect['schema_version']!=1
                or type(effect['count']) is not int or effect['count']<0 or effect['player']!=context.actor
                or context.actor!=context.stack_controller):
            raise SemanticChoiceError('Life-loss look lost its resolving controller or count')
        refs=context.query.library_refs(context.actor,top_first=True)[:effect['count']]
        rows=tuple(context.query.object(ref,zones=('library',)) for ref in refs)
        if any(row is None or row.owner!=context.actor or not row.physical_card for row in rows):
            raise SemanticChoiceError('Life-loss look needs the current owned library prefix')
        if not rows:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No cards to look at.')
        looked=[{'object_id':row.object_id,'logical_object_id':row.logical_object_id,'ref':row.ref} for row in rows]
        return requested_preparation(
            prompt='Choose one looked-at card to exile and play this turn.',
            choice=ObjectChoice(field_name='cards',legal_refs=refs,zones=('library',),visibility='actor_private'),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,
                'objects':[{'id':row.ref,'name':row.printed_name} for row in rows]}),
            continuation_effect=FrozenMap({**effect,'_stack_ref':context.stack_ref,'_looked':looked,'_label':context.stack_label}),
        )
    def complete(self,continuation,response,query):
        e=continuation.effect;actor=e['player']
        if (set(e)!={'op','schema_version','player','count','_stack_ref','_looked','_label'}
                or e['_stack_ref']!=continuation.stack_ref or not isinstance(e['_looked'],(tuple,list))):
            raise SemanticChoiceError('Life-loss selection lost its original continuation')
        selected=response.get('cards')
        if (set(response)-{'action','action_id','choice_schema','cards'} or not isinstance(selected,(list,tuple))
                or len(selected)!=1 or type(selected[0]) is not str):
            raise SemanticChoiceError('Choose exactly one looked-at card')
        looked=tuple(LibrarySelectionObjectIdentity.from_dict(row) for row in e['_looked'])
        refs=tuple(row.ref for row in looked)
        if selected[0] not in refs or tuple(query.library_refs(actor,top_first=True)[:len(refs)])!=refs:
            raise SemanticChoiceError('The private looked-at window changed')
        for identity in looked:
            row=query.object(identity.ref,zones=('library',))
            if row is None or row.owner!=actor or row.logical_object_id!=identity.logical_object_id:
                raise SemanticChoiceError('A looked-at incarnation changed')
        arrangement=LibrarySelectionArrangement(looked=looked,selected_refs=(selected[0],),
            remainder_refs=tuple(ref for ref in refs if ref!=selected[0]),selected_destination=DESTINATION,
            remainder_destination='library_bottom',remainder_order='random')
        return intent_completion(
            intent=LibrarySelectionIntent(actor,actor,arrangement,e['_label'],
                continuation.stack_ref,False,True),
        )
