"""Offer one eligible owned hand card privately; decline remains legal."""
from dataclasses import dataclass
from _quorune_rules_native import native_plot_hand_eligible
from ..replacement.immutable import FrozenMap
from ..rules.optional_hand_plot import CAPABILITY,OPERATION,OptionalHandPlotIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest

@dataclass(frozen=True,slots=True)
class OptionalHandPlotChoice:
    operation:str=OPERATION
    handler_id:str='choice.hand.optional-nonland-plot-three.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('202.3','400.7','608.2','701.8','702.170')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','_hand','_stack_ref')
    private_data:tuple[str,...]=('eligible hand card identities',)
    projected_fields:tuple[str,...]=('prompt','cards','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('OptionalHandPlotIntent','external Plot designation')
    replay_fixture:str='optional-hand-nonland-plot'
    test_modules:tuple[str,...]=('tests.test_kellan_joins_up_c10',)
    def prepare(self,effect,context):
        if (set(effect)!={'op','schema_version','player'} or effect.get('op')!=OPERATION
                or type(effect.get('schema_version')) is not int or effect['schema_version']!=1
                or effect.get('player')!=context.actor or context.stack_controller!=context.actor):
            raise SemanticChoiceError('Hand Plot lost its resolving controller')
        rows=tuple(sorted((row for row in context.query.objects(zones=('hand',),owner=context.actor)
            if native_plot_hand_eligible(list(row.types),float(row.mana_value),row.physical_card)),key=lambda row:row.ref))
        if not rows:return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue('No eligible hand card can be plotted.'))
        return SemanticChoicePreparation(SemanticChoiceRequest('You may exile one eligible card to plot it.',
            ObjectChoice(field_name='cards',legal_refs=tuple(row.ref for row in rows),zones=('hand',),minimum=0,maximum=1,
                optional=True,visibility='actor_private',owner_relation='you'),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,
                'cards':[{'ref':row.ref,'name':row.printed_name} for row in rows]})),
            FrozenMap({**effect,'_stack_ref':context.stack_ref,'_hand':{row.ref:row.logical_object_id for row in rows}}))
    def complete(self,continuation,response,query):
        effect=continuation.effect;refs=response.get('cards')
        if (set(effect)!={'op','schema_version','player','_hand','_stack_ref'} or effect['_stack_ref']!=continuation.stack_ref
                or set(response)-{'action','action_id','choice_schema','cards'} or not isinstance(refs,(tuple,list))
                or len(refs)>1 or any(type(ref) is not str for ref in refs)):
            raise SemanticChoiceError('Choose at most one original eligible hand card')
        if not refs:return SemanticChoiceCompletion()
        row=query.object(refs[0],zones=('hand',));actor=effect['player']
        if (row is None or row.owner!=actor or effect['_hand'].get(refs[0])!=row.logical_object_id
                or not native_plot_hand_eligible(list(row.types),float(row.mana_value),row.physical_card)):
            raise SemanticChoiceError('The original eligible hand incarnation changed')
        return SemanticChoiceCompletion(intents=(OptionalHandPlotIntent(actor,continuation.stack_ref,row.ref,row.logical_object_id),))
