from __future__ import annotations

"""Python choice and intent model seam for fixed resolution payments."""

from typing import Any, Mapping

from ..native_rules import native
FixedPaymentChoice = native.FixedPaymentChoice

from ..fixed_effect_payment import FixedEffectPaymentSpec
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import SemanticChoiceCompletion, SemanticChoiceContinuation, SemanticChoicePreparation
from .optional_effect import _represented_effect


def prepare_fixed_effect_payment(effect: Mapping[str, Any], context: SemanticChoiceContext) -> SemanticChoicePreparation:
    return FixedPaymentChoice.prepare(effect, context)


def complete_fixed_effect_payment(
    continuation: SemanticChoiceContinuation, response: Mapping[str, Any], query: SemanticChoiceQuery,
) -> SemanticChoiceCompletion:
    return FixedPaymentChoice.complete(continuation, response, query)


def prepare_fixed_payment_cost(
    spec: FixedEffectPaymentSpec, effect: Mapping[str, Any], context: SemanticChoiceContext, *, object_filter=None,
) -> SemanticChoicePreparation:
    return FixedPaymentChoice.prepare_cost(spec, effect, context, object_filter)


def complete_fixed_payment_cost(
    spec: FixedEffectPaymentSpec, effect: Mapping[str, Any], response: Mapping[str, Any],
    query: SemanticChoiceQuery, *, object_filter=None,
) -> SemanticChoiceCompletion:
    return FixedPaymentChoice.complete_cost(spec, effect, response, query, object_filter)


def prepare_mandatory_source_counter_followup(effect, context):
    return FixedPaymentChoice.mandatory_counter(effect, context)


def prepare_stack_target_change_payment(effect, context):
    return FixedPaymentChoice.prepare_target_change(effect, context)


def complete_stack_target_change_payment(continuation, response, query):
    return FixedPaymentChoice.complete_target_change(continuation, response, query)
