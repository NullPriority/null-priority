"""The existing condition coordinator selects a sealed declared-cost branch."""
from ..declared_cost_conditions import validate_declared_cost_instruction
from ..replacement.immutable import FrozenMap
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation
from .model import automatic_preparation


def prepare_declared_cost_condition(effect, context):
    from .resolution_result_validation import validate_resolution_result_children
    try:
        condition, effects = validate_declared_cost_instruction(effect)
        if effect['player'] != context.actor or context.actor != context.stack_controller:
            raise ValueError('Declared-cost condition controller changed')
        otherwise = effect['otherwise_effects']
        matched = condition.matches(effect['cast_fact'])
        if 'target_binding' in effect:
            # No child is bound on decline. An individually illegal target may
            # also be absent while the independent prefix remains legal.
            if not matched or effects[0]['card'] is None:
                effects = ()
        validate_resolution_result_children(effect, effects, otherwise, context)
    except (ValueError, TypeError, KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        reason='Linked casting declaration selected its ordinary result',
        prepend_effects=tuple(FrozenMap(child) for child in (effects if matched else otherwise)),
    )
