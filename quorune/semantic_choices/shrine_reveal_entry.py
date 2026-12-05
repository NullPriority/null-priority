"""Reuse public prefix, ordinary entry choice, and controller shuffle owners."""
from dataclasses import dataclass
from collections.abc import Mapping
from _quorune_rules_native import native_shrine_card_matches
from ..replacement.immutable import FrozenMap
from ..reveal_until_library_selection_model import read_reveal_until_prefix
from ..rules.shrine_reveal_entry import CAPABILITY,OPERATION
from ..public_zone_moves import PublicBattlefieldController
from ..semantic_runtime.intents import RevealLibraryCardsIntent
from ..semantic_runtime.revealed_remainder_intent import RevealedBattlefieldMoveIntent
from .revealed_entry_choices import ENTRY_INPUTS,PENDING_ENTRY_CHOICE,complete_revealed_entry_choice,revealed_entry_inputs
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest


def _shuffle(actor):return FrozenMap({'op':'shuffle_controller_library','player':actor})

@dataclass(frozen=True,slots=True)
class ShrineRevealEntryChoice:
    operation:str=OPERATION
    handler_id:str='choice.library.reveal-first-shrine-entry-shuffle.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','401.4','608.2','701.20','701.24')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','_stack_ref','_selected','phase',ENTRY_INPUTS,PENDING_ENTRY_CHOICE)
    private_data:tuple[str,...]=('library prefix prior to public reveal','shuffled library order')
    projected_fields:tuple[str,...]=('prompt','objects','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('RevealLibraryCardsIntent','RevealedBattlefieldMoveIntent','shuffle_controller_library')
    replay_fixture:str='reveal-first-shrine-entry-shuffle'
    test_modules:tuple[str,...]=('tests.test_hei_bai_c10',)
    def prepare(self,effect,context):
        actor=context.actor
        if (effect.get('op')!=OPERATION or type(effect.get('schema_version')) is not int or effect['schema_version']!=1
                or effect.get('player')!=actor or actor!=context.stack_controller):
            raise SemanticChoiceError('Shrine reveal lost its resolving controller')
        if effect.get('phase')=='enter':
            if set(effect)-{'op','schema_version','player','_stack_ref','_selected','phase',ENTRY_INPUTS,PENDING_ENTRY_CHOICE} or effect.get('_stack_ref')!=context.stack_ref:
                raise SemanticChoiceError('The selected Shrine entry continuation changed')
            selected=effect.get('_selected')
            if not isinstance(selected,Mapping) or set(selected)!={'ref','identity'}:raise SemanticChoiceError('The Shrine identity is missing')
            row=context.query.object(selected['ref'],zones=('library',))
            if (row is None or row.owner!=actor or row.logical_object_id!=selected['identity']
                    or not native_shrine_card_matches(list(row.subtypes),row.physical_card)):
                raise SemanticChoiceError('The original revealed Shrine changed')
            retained=revealed_entry_inputs(effect,(row.ref,))
            intent=RevealedBattlefieldMoveIntent(actor=actor,object_refs=(row.ref,),expected_zones=('library',),
                destination='battlefield',reason=context.stack_label,owned_only=True,
                battlefield_controller=PublicBattlefieldController.ACTOR,aura_targets=FrozenMap(retained['aura_targets']),
                battle_protectors=FrozenMap(retained['battle_protectors']),replacement_selections=tuple(retained['replacement_selections']))
            return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=(intent,),
                auto_continue=AutoContinue('Shuffle after the selected Shrine entry.',(_shuffle(actor),)))
        if set(effect)!={'op','schema_version','player'}:raise SemanticChoiceError('Shrine reveal has unknown initial fields')
        rows,matched=read_reveal_until_prefix(context.query,player=actor,stop_count=1,
            matches_row=lambda row:native_shrine_card_matches(list(row.subtypes),row.physical_card))
        reveal=(RevealLibraryCardsIntent(actor,actor,actor,tuple(row.ref for row in rows),context.stack_label,
            public=True,announce_public_prefix=True),) if rows else ()
        if not matched:
            return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=reveal,
                auto_continue=AutoContinue('Shuffle after the reveal.',(_shuffle(actor),)))
        row=rows[-1]
        return SemanticChoicePreparation(SemanticChoiceRequest('You may put the revealed Shrine onto the battlefield.',
            ObjectChoice(field_name='cards',legal_refs=(row.ref,),zones=('library',),minimum=0,maximum=1,
                optional=True,visibility='public',owner_relation='you'),
            FrozenMap({'stack':context.stack_ref,'operation':OPERATION,'objects':[{'id':row.ref,'name':row.printed_name}]})),
            FrozenMap({**effect,'_stack_ref':context.stack_ref,'_selected':{'ref':row.ref,'identity':row.logical_object_id}}),
            preparation_intents=reveal)
    def complete(self,continuation,response,query):
        effect=continuation.effect;selected=effect.get('_selected')
        if not isinstance(selected,Mapping) or set(selected)!={'ref','identity'}:raise SemanticChoiceError('The original revealed Shrine is missing')
        if PENDING_ENTRY_CHOICE in effect:return complete_revealed_entry_choice(continuation,response,query,(selected['ref'],))
        refs=response.get('cards')
        if (set(effect)!={'op','schema_version','player','_stack_ref','_selected'} or effect['_stack_ref']!=continuation.stack_ref
                or set(response)-{'action','action_id','choice_schema','cards'} or not isinstance(refs,(tuple,list))
                or len(refs)>1 or any(type(ref) is not str for ref in refs)):
            raise SemanticChoiceError('Choose at most the original revealed Shrine')
        if not refs:return SemanticChoiceCompletion(prepend_effects=(_shuffle(effect['player']),))
        row=query.object(refs[0],zones=('library',))
        if (refs[0]!=selected['ref'] or row is None or row.owner!=effect['player']
                or row.logical_object_id!=selected['identity'] or not native_shrine_card_matches(list(row.subtypes),row.physical_card)):
            raise SemanticChoiceError('The original revealed Shrine changed')
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({**effect,'phase':'enter'}),))
