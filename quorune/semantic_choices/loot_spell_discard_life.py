"""One mandatory private discard followed by its committed life instruction."""
from dataclasses import dataclass
from _quorune_rules_native import native_loot_discard_answer, native_loot_discard_stage
from ..replacement.immutable import FrozenMap
from ..rules.loot_spell_discard_life import CAPABILITY,OPERATION,LootSpellDiscardIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import automatic_preparation, requested_preparation

@dataclass(frozen=True,slots=True)
class LootSpellDiscardLifeChoice:
    operation:str=OPERATION
    handler_id:str='choice.loot.committed-spell-discard-life.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','608.2','701.8')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','schema_version','_hand','_stack_ref','stage','ref','identity')
    private_data:tuple[str,...]=('controller hand identities',)
    projected_fields:tuple[str,...]=('prompt','cards','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('LootSpellDiscardIntent','committed discard life effects')
    replay_fixture:str='loot-spell-discard-life'
    test_modules:tuple[str,...]=('tests.test_vohar_c9',)
    def prepare(self,effect,context):
        commit = native_loot_discard_stage(effect, context.actor, context.stack_controller, context.stack_ref)
        if commit is None:
            raise SemanticChoiceError('Loot discard lost its original resolving controller')
        if commit:
            intent=LootSpellDiscardIntent(context.actor,context.stack_ref,effect['ref'],effect['identity'])
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=intent,
                reason='Finish the actual discard result.',
                committed_effects_from_result=0,
            )
        rows=tuple(sorted(context.query.objects(zones=('hand',),owner=context.actor),key=lambda row:row.ref))
        if not rows:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No hand card can be discarded.')
        return requested_preparation(
            prompt='Discard one card.',
            choice=ObjectChoice(
                field_name='cards',
                legal_refs=tuple(row.ref for row in rows),
                zones=('hand',),
                visibility='actor_private',
                owner_relation='you',
            ),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,
                'cards':[{'ref':row.ref,'name':row.printed_name} for row in rows]}),
            continuation_effect=FrozenMap({**effect,'_stack_ref':context.stack_ref,'_hand':{row.ref:row.logical_object_id for row in rows}}),
        )
    def complete(self,continuation,response,query):
        effect = continuation.effect
        selected = native_loot_discard_answer(effect, response, continuation.stack_ref)
        if selected is None:
            raise SemanticChoiceError('Choose exactly one original hand card')
        ref, identity = selected
        actor = effect['player']
        row = query.object(ref, zones=('hand',))
        if row is None or row.owner != actor or identity != row.logical_object_id:
            raise SemanticChoiceError('The original hand incarnation changed')
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({'op':OPERATION,'schema_version':1,'player':actor,
            'stage':'commit','ref':row.ref,'identity':row.logical_object_id,'_stack_ref':continuation.stack_ref}),))
