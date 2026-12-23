"""Optional actor-private union choice over owned hand and graveyard lands."""
from dataclasses import dataclass
from _quorune_rules_native import native_owned_land_choice
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ZoneMoveIntent
from ..rules.hand_graveyard_land_entry import OPERATION,CAPABILITY
from .model import AutoContinue,ObjectChoice,SemanticChoiceRequest,SemanticChoicePreparation,SemanticChoiceCompletion,SemanticChoiceError
from .model import automatic_preparation, intent_completion, requested_preparation

def _eligible(row,actor):
    return native_owned_land_choice(actor,row.owner,row.zone,sorted(row.types),row.physical_card)

def _incarnation(row):
    prefix=row.object_id+'@'
    suffix=row.logical_object_id.removeprefix(prefix)
    if not row.logical_object_id.startswith(prefix) or not suffix.isdecimal():raise SemanticChoiceError('Land entry requires an exact incarnation')
    return int(suffix)

@dataclass(frozen=True,slots=True)
class HandGraveyardLandChoiceHandler:
    operation: str=OPERATION
    handler_id: str='choice.land.hand-or-graveyard.v1'
    schema_version: int=1
    rule_references: tuple[str,...]=('109.5','400.7','608.2c','608.2d')
    capability_dependencies: tuple[str,...]=(CAPABILITY,'zone.change.destination_replacement')
    continuation_fields: tuple[str,...]=('player','schema_version','tapped','_choice_actor','_legal_refs','_legal_logical_ids','_stack_label')
    private_data: tuple[str,...]=('actor hand','eligible land identities')
    projected_fields: tuple[str,...]=('prompt','objects','legal_actions.choice_schema.legal_refs')
    mutation_path: tuple[str,...]=('ZoneMoveIntent','move_object_intent')
    replay_fixture: str='hand-or-graveyard-land-entry'
    test_modules: tuple[str,...]=('tests.test_bonny_pall',)

    def prepare(self,effect,context):
        expected = {'op':OPERATION,'player':context.actor,'schema_version':1}
        if effect.get('tapped') is True:
            expected['tapped'] = True
        if dict(effect)!=expected or context.actor!=context.stack_controller:
            raise SemanticChoiceError('Land entry requires the resolving controller')
        rows=tuple(sorted((row for row in context.query.objects(zones=('hand','graveyard'),owner=context.actor) if _eligible(row,context.actor)),key=lambda row:row.ref))
        if not rows:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No owned land card is available')
        refs=tuple(row.ref for row in rows)
        suffix = ' tapped.' if effect.get('tapped') else '.'
        return requested_preparation(
            prompt='You may put a land card from your hand or graveyard onto the battlefield'+suffix,
            choice=ObjectChoice('card',refs,('hand','graveyard'),minimum=0,maximum=1,optional=True,visibility='actor_private',owner_relation='actor'),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,'objects':[{'id':r.ref,'name':r.printed_name} for r in rows]}),
            continuation_effect=FrozenMap({**effect,'_choice_actor':context.actor,'_legal_refs':refs,
                '_legal_logical_ids':{r.ref:r.logical_object_id for r in rows},'_stack_label':context.stack_label}),
        )

    def complete(self,continuation,response,query):
        effect=continuation.effect;actor=effect['_choice_actor'];selected=response.get('card')
        if selected in (None,''):return SemanticChoiceCompletion()
        if type(selected) is not str or selected not in effect['_legal_refs']:raise SemanticChoiceError('Choose an offered owned land')
        row=query.object(selected,zones=('hand','graveyard'))
        if row is None or not _eligible(row,actor) or row.logical_object_id!=effect['_legal_logical_ids'].get(selected):
            raise SemanticChoiceError('Selected land incarnation changed')
        intent=ZoneMoveIntent(actor=actor,object_ref=selected,expected_zones=(row.zone,),destination='battlefield',
            reason=effect['_stack_label'],required_types=('land',),owned_only=True,new_controller=actor,
            tapped_policy='tapped' if effect.get('tapped') is True else 'land_entry',expected_zone_change_counter=_incarnation(row))
        return intent_completion(intent=intent)
