"""Public top reveal and one resolving cast or exact hand movement."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..discover_model import discover_options_fingerprint,discover_zone_counter
from ..replacement.immutable import FrozenMap
from ..rules.first_cast_reveal import CAPABILITY,OPERATION,FirstRevealCastIntent
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import RevealLibraryCardsIntent,ZoneMoveIntent
from .model import AutoContinue,CastOrDeclineChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import automatic_preparation, intent_completion, requested_preparation


def _hand(actor,identity,label):
    obj=LibrarySelectionObjectIdentity.from_dict(identity)
    return ZoneMoveIntent(actor,obj.ref,('library',),'hand',label,owned_only=True,optional_if_missing=True,
                          expected_zone_change_counter=discover_zone_counter(obj))


@dataclass(frozen=True,slots=True)
class FirstCastRevealHandler:
    operation:str=OPERATION
    handler_id:str='choice.library.first-spell-reveal-free-cast.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','601.2','608.2','701.16')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','snapshot','schema_version','revealed','_options_fingerprint','_label')
    private_data:tuple[str,...]=('unrevealed library',)
    projected_fields:tuple[str,...]=('prompt','cast_options','legal_actions.choice_schema')
    mutation_path:tuple[str,...]=('RevealLibraryCardsIntent','FirstRevealCastIntent','ZoneMoveIntent')
    replay_fixture:str='first-spell-reveal-free-cast-or-hand'
    test_modules:tuple[str,...]=('tests.test_first_cast_reveal',)
    def prepare(self,effect,context):
        fields={'op','schema_version','player','snapshot'}
        if (not fields<=set(effect)<=fields|{'revealed'} or effect['op']!=OPERATION
                or type(effect['schema_version']) is not int or effect['schema_version']!=1
                or effect['player']!=context.actor or context.actor!=context.stack_controller):
            raise SemanticChoiceError('First-spell reveal needs its original resolving controller')
        if 'revealed' not in effect:
            refs=context.query.library_refs(context.actor,top_first=True)
            if not refs:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='The library is empty.')
            row=context.query.object(refs[0],zones=('library',))
            if row is None or row.owner!=context.actor or not row.physical_card:
                raise SemanticChoiceError('The library top changed before reveal')
            identity=LibrarySelectionObjectIdentity(row.object_id,row.logical_object_id,row.ref).to_dict()
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=RevealLibraryCardsIntent(context.actor,context.actor,context.actor,(row.ref,),
                    context.stack_label,public=True,announce_public_top=True,retain_public_top_visibility=True),
                reason='Resolve the revealed top card.',
                prepend_effects=(FrozenMap({**effect,'revealed':identity}),),
            )
        identity=LibrarySelectionObjectIdentity.from_dict(effect['revealed'])
        row=context.query.object(identity.ref,zones=('library',))
        if row is None or row.logical_object_id!=identity.logical_object_id:
            raise SemanticChoiceError('The original revealed card changed')
        options=tuple(context.query.authorized_cast_options())
        if not options:return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=_hand(context.actor,effect['revealed'],context.stack_label),
            reason='The revealed card is not cast.',
        )
        return requested_preparation(
            prompt='Cast the revealed card without paying its mana cost?',
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,
                'cast_options':options}),
            continuation_effect=FrozenMap({**effect,'_options_fingerprint':discover_options_fingerprint(options),
                '_label':context.stack_label}),
        )
    def complete(self,continuation,response,query):
        e=continuation.effect
        if set(e)!={'op','schema_version','player','snapshot','revealed','_options_fingerprint','_label'}:
            raise SemanticChoiceError('First-cast reveal continuation changed')
        options=tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options)!=e['_options_fingerprint']:
            raise SemanticChoiceError('The revealed card cast options changed')
        if response.get('choice')=='decline':
            return intent_completion(intent=_hand(e['player'],e['revealed'],e['_label']))
        cast=response.get('cast',{})
        if response.get('choice')!='cast' or not isinstance(cast,Mapping):raise SemanticChoiceError('Choose a cast or decline')
        excluded={'action','action_id','choice_schema','choice','cast'}
        response={**cast,**{key:value for key,value in response.items() if key not in excluded}}
        raw=FrozenMap({key:value for key,value in e.items() if key not in {'_options_fingerprint','_label'}})
        return intent_completion(
            intent=FirstRevealCastIntent(e['player'],continuation.stack_ref,raw,
                e['_options_fingerprint'],FrozenMap(response)),
        )
