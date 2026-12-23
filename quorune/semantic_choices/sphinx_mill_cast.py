"""Resolution-time independent free-cast choice for one committed Mill owner."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..rules.sphinx_attack_mill_cast import ANY_RECEIPT,CAPABILITY,OFFER,SphinxMillCastIntent
from .model import AutoContinue,CastOrDeclineChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import automatic_preparation, intent_completion, requested_preparation


@dataclass(frozen=True,slots=True)
class SphinxMilledCastChoice:
    operation:str=OFFER
    handler_id:str='choice.cast.sphinx-committed-mill-owner.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','601.2','608.2g','701.17')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','owner','stack','_options_fingerprint')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=('prompt','cast_options','legal_actions.choice_schema')
    mutation_path:tuple[str,...]=('SphinxMillCastIntent','commit_resolving_cast')
    replay_fixture:str='sphinx-attack-each-player-mill-free-casts'
    test_modules:tuple[str,...]=('tests.test_sphinx_attack_mill_cast',)
    def prepare(self,effect,context):
        if (set(effect)!={'op','player','owner','stack'} or effect['op']!=OFFER
                or effect['player']!=context.actor or context.actor!=context.stack_controller
                or effect['stack']!=context.stack_ref):raise SemanticChoiceError('Sphinx offer changed its resolving controller')
        options=tuple(context.query.authorized_cast_options())
        if not options:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No milled card can be cast.')
        prompt = ('Cast a card from any remaining player, or finish casting.'
                  if effect['owner'] == ANY_RECEIPT else 'Cast one card that this player milled?')
        return requested_preparation(
            prompt=prompt,
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({'stack':context.stack_ref,'owner':effect['owner'],
            'cast_options':options}),
            continuation_effect=FrozenMap({**effect,'_options_fingerprint':discover_options_fingerprint(options)}),
        )
    def complete(self,continuation,response,query):
        effect=continuation.effect
        if set(effect)!={'op','player','owner','stack','_options_fingerprint'} or effect['stack']!=continuation.stack_ref:
            raise SemanticChoiceError('Sphinx cast continuation lost its owner')
        options=tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options)!=effect['_options_fingerprint']:
            raise SemanticChoiceError('Sphinx cast options changed')
        if response.get('choice')=='decline':return SemanticChoiceCompletion()
        cast=response.get('cast',{})
        if response.get('choice')!='cast' or not isinstance(cast,Mapping):raise SemanticChoiceError('Choose a cast or decline')
        excluded={'action','action_id','choice_schema','choice','cast'}
        submitted={**cast,**{key:value for key,value in response.items() if key not in excluded}}
        repeat = ()
        if effect['owner'] == ANY_RECEIPT:
            repeat = (FrozenMap({key: value for key, value in effect.items() if key != '_options_fingerprint'}),)
        return intent_completion(
            intent=SphinxMillCastIntent(continuation.stack_ref,effect['player'],
                effect['owner'],effect['_options_fingerprint'],FrozenMap(submitted)),
            prepend_effects=repeat,
        )
