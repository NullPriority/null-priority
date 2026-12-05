"""Ordered counter inheritance and original Equipment selection."""
from dataclasses import dataclass
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.sacrificed_source_inheritance import CAPABILITY,OPERATION
from ..semantic_runtime.intents import CounterPlacementAmount, PlaceCounterBatchIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest

SELECT='choose_sacrificed_source_equipment'
PLACE='place_sacrificed_source_counters'
FIELDS={'op','schema_version','player','card','source','counters','equipment','stack'}


def _eligible(effect,query):
    candidates=set(query.choice_candidate_refs())
    identities=dict(effect['equipment'])
    rows=[]
    for ref in sorted(candidates):
        row=query.object(ref,zones=('battlefield',))
        if row is not None and not row.phased_out and identities.get(ref)==row.logical_object_id:rows.append(ref)
    return tuple(rows)


@dataclass(frozen=True,slots=True)
class SacrificedSourceInheritanceChoice:
    operation:str
    handler_id:str
    schema_version:int=1
    rule_references:tuple[str,...]=('122.1','301.5','400.7','602.2b','608.2')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','card','source','counters','equipment','stack','_offered')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=('prompt','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('grant_keyword_until_end_of_turn','place_counters','attach')
    replay_fixture:str='sacrificed-source-counter-equipment-inheritance'
    test_modules:tuple[str,...]=('tests.test_zack_fair_c10',)

    def prepare(self,effect,context):
        if (set(effect)!=FIELDS or effect.get('op')!=self.operation or effect.get('schema_version')!=1
                or effect.get('player')!=context.actor or effect.get('stack')!=context.stack_ref
                or context.actor!=context.stack_controller):raise SemanticChoiceError('Inheritance lost its sealed source or target')
        target=context.query.object(effect['card'],zones=('battlefield',))
        if target is None:return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue('The target is unavailable.'))
        if self.operation==OPERATION:
            effects=[{'op':'grant_keyword_until_end_of_turn','card':effect['card'],'keyword':'Indestructible'}]
            effects.append({**thaw_value(effect), 'op': PLACE if effect['counters'] else SELECT})
            return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue(
                'Apply protection and copied counters before choosing an original Equipment.',
                prepend_effects=tuple(FrozenMap(value) for value in effects)))
        if self.operation == PLACE:
            batch = PlaceCounterBatchIntent(
                actor=context.actor, object_ref=target.ref, reason=context.stack_label,
                source_ref=effect['source'], recipient_identity=target.logical_object_id,
                placements=tuple(CounterPlacementAmount(name, amount) for name, amount in effect['counters']),
            )
            return SemanticChoicePreparation(
                None, FrozenMap(effect), preparation_intents=(batch,),
                auto_continue=AutoContinue(
                    'Place the inherited counters together.',
                    prepend_effects=(FrozenMap({**thaw_value(effect), 'op': SELECT}),),
                ),
            )
        offered=_eligible(effect,context.query)
        if not offered:return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue('No original Equipment can attach.'))
        if len(offered)==1:return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue('Attach the sole eligible original Equipment.',
            prepend_effects=(FrozenMap({'op':'attach','attachment_kind':'equipment','source':offered[0],'target':effect['card']}),)))
        return SemanticChoicePreparation(SemanticChoiceRequest('Choose an Equipment that was attached to the sacrificed source.',
            ObjectChoice(field_name='objects',legal_refs=offered,zones=('battlefield',))),FrozenMap({**effect,'_offered':offered}))

    def complete(self,continuation,response,query):
        effect=continuation.effect
        if self.operation!=SELECT or set(effect)!=FIELDS|{'_offered'} or _eligible(effect,query)!=tuple(effect['_offered']):
            raise SemanticChoiceError('The original Equipment options changed')
        selected=response.get('objects')
        if not isinstance(selected,(list,tuple)) or len(selected)!=1 or selected[0] not in effect['_offered']:
            raise SemanticChoiceError('Choose exactly one legal original Equipment')
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({'op':'attach','attachment_kind':'equipment',
            'source':selected[0],'target':effect['card']}),))

HANDLERS=(SacrificedSourceInheritanceChoice(OPERATION,'choice.sacrificed-source-inheritance.v1'),
          SacrificedSourceInheritanceChoice(PLACE, 'choice.sacrificed-source-counters.v1'),
          SacrificedSourceInheritanceChoice(SELECT,'choice.sacrificed-source-equipment.v1'))
