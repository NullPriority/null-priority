"""Gravestorm delegates every copy and target decision to the existing owner."""
from ..replacement.immutable import FrozenMap
from ..rules.gravestorm import decode_resolving_gravestorm
from .model import SemanticChoiceError
from .model import automatic_preparation

GRAVESTORM_COUNT_FIELD = '_gravestorm_copies'


def prepare_gravestorm(effect, context):
    if set(effect) != {'op', 'player', 'gravestorm', 'stack', 'copy_source', GRAVESTORM_COUNT_FIELD}:
        raise SemanticChoiceError('Gravestorm requires its closed server-bound copy count')
    count = effect[GRAVESTORM_COUNT_FIELD]
    if type(count) is not int or count < 0:
        raise SemanticChoiceError('Gravestorm requires a nonnegative committed resolution count')
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError('Gravestorm requires its active resolving controller')
    try:
        source = decode_resolving_gravestorm(
            {key: value for key, value in effect.items() if key != GRAVESTORM_COUNT_FIELD},
            actor=context.actor, trigger_ref=context.stack_ref)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return prepare_cast_occurrence_copies(effect, context, source, count, reason="Create the Gravestorm copies of the original spell")


def prepare_prior_cast_copy(effect, context):
    from ..rules.prior_qualified_cast_copy import decode_materialized_prior_cast_copy

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Prior-cast copies require the original resolving controller")
    try:
        source, count = decode_materialized_prior_cast_copy(
            effect, actor=context.actor, trigger_ref=context.stack_ref,
        )
    except (TypeError, KeyError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return prepare_cast_occurrence_copies(effect, context, source, count, reason="Copy the original spell for each earlier qualifying cast")


def prepare_cast_occurrence_copies(effect, context, source, count, *, reason):
    copy = FrozenMap({'op': 'copy_stack_item', 'player': context.actor,
        'stack': source.item().ref, 'copy_source': source.to_dict()})
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        reason=reason,
        prepend_effects=tuple(copy for _ in range(count)),
    )


def prepare_counter_kinds_cast_copy(effect, context):
    from ..rules.all_kind_counter_shapes import (
        COUNTER_KINDS_CAST_COPY_COUNT_FIELD,
        COUNTER_KINDS_CAST_COPY_FIELD,
        decode_resolving_counter_kinds_cast_copy,
    )

    if set(effect) != {'op', 'player', COUNTER_KINDS_CAST_COPY_FIELD, 'stack', 'copy_source', COUNTER_KINDS_CAST_COPY_COUNT_FIELD}:
        raise SemanticChoiceError('Counter-kind cast copy requires its closed server-bound copy count')
    count = effect[COUNTER_KINDS_CAST_COPY_COUNT_FIELD]
    if type(count) is not int or count < 0:
        raise SemanticChoiceError('Counter-kind cast copy requires a nonnegative committed resolution count')
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError('Counter-kind cast copy requires its active resolving controller')
    try:
        source = decode_resolving_counter_kinds_cast_copy(
            {key: value for key, value in effect.items() if key != COUNTER_KINDS_CAST_COPY_COUNT_FIELD},
            actor=context.actor, trigger_ref=context.stack_ref)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return prepare_cast_occurrence_copies(effect, context, source, count, reason="Copy the original spell for each counter kind")
