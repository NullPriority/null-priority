"""Private distinct-name search, public opponent exclusion and sequential free casts."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..discover_model import discover_options_fingerprint,discover_zone_counter
from ..replacement.immutable import FrozenMap,thaw_value
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.ultimatum_search import (CAPABILITY,OPERATION,UltimatumSearchExileIntent,UltimatumCastIntent,
    native_distinct_monocolored_candidates,selected_from_effect)
from ..semantic_runtime.intents import ShuffleLibraryIntent,ZoneMoveIntent
from .model import (AutoContinue,CastOrDeclineChoice,ObjectChoice,ScalarChoice,SemanticChoiceCompletion,
                    SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest)
from .model import automatic_preparation, intent_completion, requested_preparation


def _stage(effect,stage,*,player=None,selected=None,opponent=None):
    value={'op':OPERATION,'schema_version':1,'player':player or effect['controller'],
           'controller':effect['controller'],'stack':effect['stack'],'stage':stage}
    if selected is not None:value['selected']=selected
    if opponent is not None:value['opponent']=opponent
    return FrozenMap(value)


def _live(query,effect):
    actor=effect['controller'];rows=[]
    for identity in selected_from_effect(effect):
        row=query.object(identity.ref,zones=('exile',))
        if (row is not None and row.owner==actor and row.physical_card and not row.face_down
                and row.object_id==identity.object_id
                and row.logical_object_id==f'{identity.object_id}@{discover_zone_counter(identity)+1}'):
            rows.append((identity,row))
    return tuple(rows)


def _public(rows):return [{'id':row.ref,'name':row.printed_name} for _,row in rows]


@dataclass(frozen=True,slots=True)
class UltimatumSearchChoice:
    operation:str=OPERATION
    handler_id:str='choice.library.distinct-monocolor-opponent-free-casts.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('201.2','400.7','601.2','608.2','701.20')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','controller','stack','stage','selected','opponent',
                                        '_search_refs','_search_identities','_options_fingerprint','_label')
    private_data:tuple[str,...]=('unselected searched library identities and names',)
    projected_fields:tuple[str,...]=('prompt','objects','cast_options','legal_actions.choice_schema')
    mutation_path:tuple[str,...]=('UltimatumSearchExileIntent','ZoneMoveIntent','ShuffleLibraryIntent','UltimatumCastIntent')
    replay_fixture:str='distinct-monocolor-opponent-exclusion-free-cast'
    test_modules:tuple[str,...]=('tests.test_ultimatum_search',)
    def prepare(self,effect,context):
        actor=context.actor
        if effect.get('op')!=OPERATION or type(effect.get('schema_version')) is not int or effect['schema_version']!=1:
            raise SemanticChoiceError('Ultimatum selection version is malformed')
        if 'stage' not in effect:
            if set(effect)!={'op','schema_version','player'} or actor!=context.stack_controller or effect['player']!=actor:
                raise SemanticChoiceError('Ultimatum search lost its original controller')
            root={**effect,'controller':actor,'stack':context.stack_ref}
            if not context.query.library_search_allowed(actor):
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    intent=ShuffleLibraryIntent(actor,actor,context.stack_label),
                    reason='The prohibited search cannot find cards.',
                )
            effect=_stage(root,'search')
        if (effect.get('controller')!=context.stack_controller or effect.get('stack')!=context.stack_ref
                or effect.get('player')!=actor or effect.get('stage') not in {'search','opponent','exclude','cast'}):
            raise SemanticChoiceError('Ultimatum stage lost its original resolving frame')
        stage=effect['stage'];controller=effect['controller']
        if stage=='search':
            if actor!=controller or not context.query.library_search_allowed(actor):
                raise SemanticChoiceError('Ultimatum search no longer belongs to its controller')
            refs=tuple(context.query.library_search_refs(actor));rows=[]
            for ref in refs:
                row=context.query.object(ref,zones=('library',))
                if row is None or row.owner!=actor or not row.physical_card:raise SemanticChoiceError('Search window changed')
                if len(row.colors)==1 and row.colors[0] in 'WUBRG':rows.append(row)
            eligible=tuple(row.ref for row in rows)
            if not eligible:return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=ShuffleLibraryIntent(actor,actor,context.stack_label),
                reason='No monocolored card was found.',
            )
            return requested_preparation(
                prompt='Search for up to three monocolored cards with different names.',
                choice=ObjectChoice(field_name='cards',legal_refs=eligible,zones=('library',),minimum=0,maximum=min(3,len(eligible)),
                    optional=True,visibility='actor_private',owner_relation='you'),
                public_context=FrozenMap({
                    'stack':context.stack_ref,'objects':[{'id':row.ref,'name':row.printed_name} for row in rows]}),
                continuation_effect=FrozenMap({**effect,'_search_refs':list(eligible),'_search_identities':{row.ref:row.logical_object_id for row in rows},
                           '_label':context.stack_label}),
            )
        selected_from_effect(effect)
        live=_live(context.query,effect)
        if stage=='opponent':
            if actor!=controller:raise SemanticChoiceError('Only the controller chooses an opponent')
            opponents=tuple(seat for seat in context.query.active_seats if seat!=controller)
            if not live or not opponents:
                cast=_stage(effect,'cast',selected=effect['selected'])
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    intent=ShuffleLibraryIntent(controller,controller,context.stack_label),
                    reason='No opponent exclusion is possible.',
                    prepend_effects=(cast,),
                )
            if len(opponents)==1:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason='The sole opponent chooses a card.',
                    prepend_effects=(_stage(effect,'exclude',player=opponents[0],selected=effect['selected'],opponent=opponents[0]),),
                )
            return requested_preparation(
                prompt='Choose an opponent to exclude one exiled card.',
                choice=ScalarChoice('opponent',opponents),
                public_context=FrozenMap({'stack':context.stack_ref,'objects':_public(live)}),
                continuation_effect=FrozenMap(effect),
            )
        if stage=='exclude':
            if actor!=effect.get('opponent') or actor==controller:raise SemanticChoiceError('The designated opponent must choose')
            if not live:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    intent=ShuffleLibraryIntent(controller,controller,context.stack_label),
                    reason='No excluded card remains.',
                    prepend_effects=(_stage(effect,'cast',selected=effect['selected']),),
                )
            return requested_preparation(
                prompt='Choose one exiled card to shuffle into its owner’s library.',
                choice=ObjectChoice('cards',tuple(row.ref for _,row in live),('exile',)),
                public_context=FrozenMap({'stack':context.stack_ref,'objects':_public(live)}),
                continuation_effect=FrozenMap({**effect,'_label':context.stack_label}),
            )
        if actor!=controller:raise SemanticChoiceError('The resolving controller makes free-cast choices')
        options=tuple(context.query.authorized_cast_options())
        if not options:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No remaining card can be cast.')
        return requested_preparation(
            prompt='Cast an exiled card without paying its mana cost, or finish.',
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({'stack':context.stack_ref,'cast_options':options}),
            continuation_effect=FrozenMap({**effect,'_options_fingerprint':discover_options_fingerprint(options)}),
        )
    def complete(self,continuation,response,query):
        e=continuation.effect;stage=e.get('stage');controller=e.get('controller')
        if e.get('stack')!=continuation.stack_ref or controller!=continuation.semantic_frame.controller:
            raise SemanticChoiceError('Ultimatum continuation lost the original stack controller')
        if stage=='search':
            refs=response.get('cards')
            if (not isinstance(refs,(list,tuple)) or len(refs)>3 or any(type(ref) is not str for ref in refs)
                    or len(refs)!=len(set(refs)) or any(ref not in e['_search_refs'] for ref in refs)):
                raise SemanticChoiceError('Choose at most three original candidates')
            rows=[query.object(ref,zones=('library',)) for ref in refs]
            if any(row is None or row.owner!=controller or e['_search_identities'].get(row.ref)!=row.logical_object_id for row in rows):
                raise SemanticChoiceError('A searched incarnation changed')
            from ..util import normalize_card_name
            facts=[(list(row.colors),[normalize_card_name(name) for name in query.resolving_library_rules_names(row.ref)]) for row in rows]
            if not native_distinct_monocolored_candidates(facts):raise SemanticChoiceError('Choose monocolored cards with different names')
            identities=[LibrarySelectionObjectIdentity(row.object_id,row.logical_object_id,row.ref).to_dict() for row in rows]
            intents=(UltimatumSearchExileIntent(controller,continuation.stack_ref,tuple(identities)),) if identities else ()
            return SemanticChoiceCompletion(intents=intents,prepend_effects=(_stage(e,'opponent',selected=identities),))
        if stage=='opponent':
            opponent=response.get('opponent')
            if opponent not in query.active_seats or opponent==controller:raise SemanticChoiceError('Choose a current opponent')
            return SemanticChoiceCompletion(prepend_effects=(_stage(e,'exclude',player=opponent,selected=e['selected'],opponent=opponent),))
        if stage=='exclude':
            refs=response.get('cards');live=_live(query,e)
            if not isinstance(refs,(list,tuple)) or len(refs)!=1 or refs[0] not in {row.ref for _,row in live}:
                raise SemanticChoiceError('Choose one actual exiled result')
            identity=next(identity for identity,row in live if row.ref==refs[0])
            remaining=[raw for raw in e['selected'] if raw['object_id']!=identity.object_id]
            move=ZoneMoveIntent(controller,identity.ref,('exile',),'library',e['_label'],owned_only=True,
                expected_zone_change_counter=discover_zone_counter(identity)+1)
            return SemanticChoiceCompletion(intents=(move,ShuffleLibraryIntent(controller,controller,e['_label'])),
                prepend_effects=(_stage(e,'cast',selected=remaining),))
        if stage!='cast':raise SemanticChoiceError('Unknown Ultimatum continuation stage')
        options=tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options)!=e.get('_options_fingerprint'):
            raise SemanticChoiceError('Ultimatum cast options changed')
        if response.get('choice')=='decline':return SemanticChoiceCompletion()
        cast=response.get('cast',{})
        if response.get('choice')!='cast' or not isinstance(cast,Mapping):raise SemanticChoiceError('Cast one card or finish')
        excluded={'action','action_id','choice_schema','choice','cast'}
        submitted={**cast,**{key:value for key,value in response.items() if key not in excluded}}
        matches=[row for row in options if submitted.get('cost_option') in (None,row['id']) and submitted.get('card',row['card'])==row['card']]
        if len(matches)!=1:raise SemanticChoiceError('Choose one currently offered card and price')
        chosen=matches[0];remaining=[row for row in e['selected'] if row['ref']!=chosen['card']]
        raw=FrozenMap({key:value for key,value in e.items() if key!='_options_fingerprint'})
        intent=UltimatumCastIntent(controller,continuation.stack_ref,raw,e['_options_fingerprint'],FrozenMap(submitted))
        return intent_completion(intent=intent, prepend_effects=(_stage(e,'cast',selected=remaining),) if remaining else ())
