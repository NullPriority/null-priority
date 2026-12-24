"""Preserve each revalidated role and the written instruction order."""
from dataclasses import dataclass
from _quorune_rules_native import native_ordered_result_roles
from ..replacement.immutable import FrozenMap
from ..rules.mixed_target_ordered_results import CAPABILITY,OPERATION,opposing_discard
from .model import AutoContinue,SemanticChoiceError,SemanticChoicePreparation
from .model import automatic_preparation

@dataclass(frozen=True,slots=True)
class MixedTargetOrderedResultsChoice:
    operation:str=OPERATION
    handler_id:str='choice.activation.mixed-target-ordered-results.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('115.1','608.2b','608.2c','701.8','122.1')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','source','source_snapshot','roles')
    private_data:tuple[str,...]=('opponents discard choices',)
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('life','draw','choose_cards_apnap','damage','place_counters')
    replay_fixture:str='mixed-target-ordered-results'
    test_modules:tuple[str,...]=('tests.test_everything_pizza_c9',)
    def prepare(self,effect,context):
        roles = native_ordered_result_roles(effect, context.actor, context.stack_controller)
        if roles is None:
            raise SemanticChoiceError('The ordered result lost its three target roles')
        player,damage,counters=roles;out=[]
        if player is not None:out.extend(({'op':'life','player':player,'delta':3}, {'op':'draw','player':player,'count':1,'private':True}))
        out.append(opposing_discard(context.actor))
        if damage is not None:out.append({'op':'damage','source':effect['source'],'source_snapshot':effect['source_snapshot'],'target':damage,'amount':3})
        if counters is not None:out.append({'op':'place_counters','card':counters,'counter':'+1/+1','amount':3,'source':effect['source']})
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason='Resolve each surviving role in printed order.', prepend_effects=tuple(FrozenMap(v) for v in out))
    def complete(self,continuation,response,query):raise SemanticChoiceError('This result does not add a separate choice')
