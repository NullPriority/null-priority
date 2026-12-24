"""The original targeted object's owner selects one library edge."""
from dataclasses import dataclass
from _quorune_rules_native import native_library_choice_answer, native_library_choice_target
from ..replacement.immutable import FrozenMap
from ..rules.mixed_owner_library_choice import OPERATION,MOVE_FIELD,CAPABILITY
from .model import ScalarChoice,SemanticChoiceRequest,SemanticChoicePreparation,SemanticChoiceCompletion,SemanticChoiceError
from .model import requested_preparation

_FIELDS={'op','schema_version','player','target','card','object_id','logical_object_id','zone','stack_ref','controller'}

def _current(query, effect, ref):
    card=query.object(ref,zones=(effect['zone'],))
    if (card is None or card.owner!=effect['player'] or card.object_id!=effect['object_id']
        or card.logical_object_id!=effect['logical_object_id'] or card.phased_out):
        raise SemanticChoiceError('The original owner or target incarnation changed')
    if effect['zone'] == 'stack' and query.stack_object(ref) is None:
        raise SemanticChoiceError('The original target spell left the stack')
    return card

@dataclass(frozen=True,slots=True)
class MixedOwnerLibraryChoiceHandler:
    operation:str=OPERATION
    handler_id:str='choice.zone.mixed-target-owner-library-edge.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('109.5','400.3','400.7','608.2b','608.2c')
    capability_dependencies:tuple[str,...]=(CAPABILITY,'target.revalidate_resolution')
    continuation_fields:tuple[str,...]=tuple(sorted(_FIELDS))
    private_data:tuple[str,...]=('target object incarnation',)
    projected_fields:tuple[str,...]=('prompt','options','legal_actions.choice_schema.legal_values')
    mutation_path:tuple[str,...]=('move','ZoneTransitionOwner.move_card')
    replay_fixture:str='mixed-owner-library-edge'
    test_modules:tuple[str,...]=('tests.test_endless_detour',)
    def prepare(self,effect,context):
        ref = native_library_choice_target(effect, context.actor, context.stack_controller)
        if ref is None:
            raise SemanticChoiceError('Library edge choice lost its target owner and resolving controller')
        card = _current(context.query, effect, ref)
        return requested_preparation(
            prompt='Choose the top or bottom of your library.',
            choice=ScalarChoice('choice',('top','bottom')),
            public_context=FrozenMap({'stack':context.stack_ref,'card':card.ref,
                'options':[{'id':'top','label':'On top'},{'id':'bottom','label':'On bottom'}]}),
            continuation_effect=FrozenMap(effect),
        )
    def complete(self,continuation,response,query):
        effect=continuation.effect
        selected = native_library_choice_answer(effect, response, continuation.semantic_frame.controller)
        if selected is None:
            raise SemanticChoiceError('Library edge response changed its original frame')
        ref, choice = selected
        _current(query, effect, ref)
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            **effect, 'op': 'move', 'position': choice, MOVE_FIELD: 1,
        }),))
