"""Present bound opponent choices during announced token resolution."""

from ..replacement.immutable import FrozenMap
from ..rules.paired_token_creators import (
    TOKEN_OFFER_ANSWERS, TOKEN_OFFER_ORDER, announced_token_offer_inputs, announced_token_offer_results,
    paired_token_inputs, paired_token_result, uses_announced_token_offer,
)
from ..semantic_runtime.intents import RecordChoiceIntent
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)

_LOCAL = frozenset({"_legal_values", "_stack_label"})
_RESPONSE = frozenset({"choice", "choice_schema", "action", "action_id"})


def _opponents(query, actor):
    return tuple(seat for seat in query.active_seats if seat != actor)


def _token_offer_state(effect, query, actor):
    token, amount, _ = announced_token_offer_inputs(effect, actor=actor)
    if actor not in query.active_seats:
        raise ValueError("Token offer controller has left the game")
    current = tuple(seat for seat in query.apnap_order if seat != actor)
    if "player" not in effect:
        return current, (), token, amount
    order, answers = effect[TOKEN_OFFER_ORDER], effect[TOKEN_OFFER_ANSWERS]
    if (
        not isinstance(order, (list, tuple))
        or any(type(seat) is not str or seat == actor or seat not in query.seats for seat in order)
        or len(set(order)) != len(order)
        or tuple(seat for seat in order if seat in query.active_seats) != current
        or not isinstance(answers, (list, tuple)) or len(answers) >= len(order)
        or any(type(answer) is not str or answer not in {"accept", "decline", "unavailable"} for answer in answers)
        or effect["player"] != order[len(answers)]
    ):
        raise ValueError("Token offer changed its ordered opponents or recorded choices")
    return tuple(order), tuple(answers), token, amount


def _advance_token_offer(effect, order, answers, query):
    if len(answers) < len(order):
        result = {**effect, "player": order[len(answers)], TOKEN_OFFER_ORDER: order, TOKEN_OFFER_ANSWERS: answers}
        return (FrozenMap(result),)
    accepted = tuple(seat for seat, answer in zip(order, answers, strict=True) if answer == "accept")
    return tuple(FrozenMap(value) for value in announced_token_offer_results(effect, accepted, query.active_seats))


def _prepare_token_offer(effect, context):
    try:
        order, answers, token, amount = _token_offer_state(effect, context.query, context.stack_controller)
        continuation = FrozenMap(effect)
        if "player" not in effect:
            pending = _advance_token_offer(effect, order, answers, context.query)
            return SemanticChoicePreparation(request=None, continuation_effect=continuation,
                auto_continue=AutoContinue("Order the opponents' token offers.", pending))
        if effect["player"] != context.actor:
            raise ValueError("Only the offered opponent chooses whether to create tokens")
        if context.actor not in context.query.active_seats:
            pending = _advance_token_offer(effect, order, (*answers, "unavailable"), context.query)
            return SemanticChoicePreparation(request=None, continuation_effect=continuation,
                auto_continue=AutoContinue("This opponent has left the game.", pending))
        previous = tuple({"player": seat, "choice": answer} for seat, answer in zip(order, answers)
                         if answer != "unavailable")
        name = token["name"] if amount == 1 else token["name"] + "s"
        return SemanticChoicePreparation(request=SemanticChoiceRequest(
            prompt=f"Create {amount} {name}?",
            choice=ScalarChoice("choice", ("accept", "decline")),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"],
                                      "previous_choices": previous})), continuation_effect=continuation)
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _complete_token_offer(continuation, response, query):
    effect = continuation.effect
    try:
        order, answers, _, _ = _token_offer_state(effect, query, continuation.semantic_frame.controller)
        choice = response.get("choice")
        if (set(response) - _RESPONSE or type(choice) is not str or choice not in {"accept", "decline"}
                or effect.get("player") not in query.active_seats):
            raise ValueError("The offered opponent must accept or decline without changing the token offer")
        return SemanticChoiceCompletion(prepend_effects=_advance_token_offer(
            effect, order, (*answers, choice), query,
        ))
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def prepare_paired_token_choice(effect, context):
    if uses_announced_token_offer(effect):
        return _prepare_token_offer(effect, context)
    try:
        actor = context.actor
        if actor != context.stack_controller or actor not in context.query.active_seats:
            raise ValueError("The resolving spell's controller chooses the opponent")
        paired_token_inputs(effect, actor=actor)
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    legal = _opponents(context.query, actor)
    saved = FrozenMap({**effect, "_legal_values": legal, "_stack_label": context.stack_label})
    if not legal:
        return SemanticChoicePreparation(request=None, continuation_effect=saved,
            auto_continue=AutoContinue(reason="There is no remaining opponent to choose."))
    return SemanticChoicePreparation(request=SemanticChoiceRequest(
        prompt="Choose an opponent to create tokens.",
        choice=ScalarChoice(field_name="choice", legal_values=legal),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]})),
        continuation_effect=saved)


def complete_paired_token_choice(continuation, response, query):
    effect = continuation.effect
    if uses_announced_token_offer(effect):
        return _complete_token_offer(continuation, response, query)
    actor = continuation.semantic_frame.controller
    try:
        token, amount, use, _ = paired_token_inputs(
            {key: value for key, value in effect.items() if key not in _LOCAL}, actor=actor,
        )
        legal = _opponents(query, actor)
        if actor not in query.active_seats or tuple(effect["_legal_values"]) != legal or set(response) - _RESPONSE:
            raise ValueError("Paired token choice no longer matches the authorized opponents")
        if not legal and not response.get("choice"):
            return SemanticChoiceCompletion()
        chosen = response.get("choice")
        if type(chosen) is not str or chosen not in legal:
            raise ValueError("Choose one offered opponent")
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    result = paired_token_result(token, amount, use, chosen)
    return SemanticChoiceCompletion(
        intents=(RecordChoiceIntent(
            actor=actor, event_code="semantic.option.chosen",
            message=f"{actor} chose {chosen} for {effect['_stack_label']}.",
            details=FrozenMap({"stack": continuation.stack_ref, "choice": chosen}),
        ),),
        prepend_effects=tuple(FrozenMap(instruction) for instruction in result),
    )
