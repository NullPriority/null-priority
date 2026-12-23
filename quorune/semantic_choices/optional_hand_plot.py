"""Offer one eligible owned hand card privately; decline remains legal."""
from dataclasses import dataclass
from _quorune_rules_native import native_plot_hand_eligible
from _quorune_rules_native import (native_port_c10_plot_choice_start,native_port_c10_plot_choice_answer,
    native_port_c10_plot_row_identity,native_port_c10_plot_eligible_order)
from ..replacement.immutable import FrozenMap
from ..rules.optional_hand_plot import CAPABILITY,OPERATION,OptionalHandPlotIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest
from .model import automatic_preparation, intent_completion, requested_preparation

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
        if not native_port_c10_plot_choice_start(effect,context.actor,context.stack_controller):
            raise SemanticChoiceError('Hand Plot lost its resolving controller')
        candidates=context.query.objects(zones=('hand',),owner=context.actor)
        rows=tuple(candidates[index] for index in native_port_c10_plot_eligible_order(candidates,native_plot_hand_eligible))
        if not rows:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No eligible hand card can be plotted.')
        return requested_preparation(
            prompt='You may exile one eligible card to plot it.',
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
        effect=continuation.effect;refs=native_port_c10_plot_choice_answer(effect,response,continuation.stack_ref)
        if refs is None:
            raise SemanticChoiceError('Choose at most one original eligible hand card')
        if not refs:return SemanticChoiceCompletion()
        row=query.object(refs[0],zones=('hand',));actor=effect['player']
        if (not native_port_c10_plot_row_identity(row,actor,refs[0],effect['_hand'])
                or not native_plot_hand_eligible(list(row.types),float(row.mana_value),row.physical_card)):
            raise SemanticChoiceError('The original eligible hand incarnation changed')
        return intent_completion(intent=OptionalHandPlotIntent(actor,continuation.stack_ref,row.ref,row.logical_object_id))
