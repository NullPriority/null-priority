"""Existing condition coordinator selects an ordinary sealed paid-cost result."""
from ..paid_alternative_cast_model import (
    PaidAlternativeCastFact, PAID_PLAIN_MANA_METHOD, paid_alternative_opponent_draw_effect,
)
from ..rules.paid_alternative_cast_facts import validate_paid_alternative_instruction
from ..replacement.immutable import FrozenMap
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def prepare_paid_alternative_result(effect,context):
    from .resolution_result_validation import validate_resolution_result_children
    try:
        requirement,children=validate_paid_alternative_instruction(effect,allow_bound=True)
        if effect['player']!=context.actor or context.actor!=context.stack_controller:
            raise ValueError('Paid result controller changed')
        fact=PaidAlternativeCastFact.from_dict(effect['cast_fact'])
        matched=fact.satisfies(requirement)
        if requirement.method == PAID_PLAIN_MANA_METHOD:
            return _prepare_paid_opponent_draw(effect, context, matched)
        validate_resolution_result_children(effect,children,(),context)
    except (ValueError,TypeError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
    return SemanticChoicePreparation(request=None,continuation_effect=FrozenMap(effect),
        auto_continue=AutoContinue(reason='Sealed alternative-cost payment selected its ordinary result',
            prepend_effects=tuple(FrozenMap(c) for c in children) if matched else ()))

def _prepare_paid_opponent_draw(effect, context, matched):
    opponents = tuple(seat for seat in context.query.active_seats if seat != context.actor) if matched else ()
    saved = FrozenMap(effect)
    if len(opponents) < 2:
        draw = tuple(FrozenMap(paid_alternative_opponent_draw_effect(seat)) for seat in opponents)
        return SemanticChoicePreparation(
            request=None, continuation_effect=saved,
            auto_continue=AutoContinue(reason="Resolve the paid alternative draw", prepend_effects=draw),
        )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose an opponent to draw a card.",
            choice=ScalarChoice(field_name="opponent", legal_values=opponents),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]}),
        ),
        continuation_effect=saved,
    )


def complete_paid_opponent_draw(continuation, response, query):
    effect = continuation.effect
    try:
        requirement, _children = validate_paid_alternative_instruction(effect, allow_bound=True)
        fact = PaidAlternativeCastFact.from_dict(effect["cast_fact"])
        opponent = response.get("opponent")
        actor = effect["player"]
        if (requirement.method != PAID_PLAIN_MANA_METHOD or not fact.satisfies(requirement)
                or actor not in query.active_seats or type(opponent) is not str
                or opponent == actor or opponent not in query.active_seats):
            raise ValueError("Choose a current opponent for the paid alternative draw")
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return SemanticChoiceCompletion(prepend_effects=(FrozenMap(paid_alternative_opponent_draw_effect(opponent)),))
