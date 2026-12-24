"""Typed name choice and the optional immediate outside-copy cast."""
from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..rules.named_card_copy import (
    CreateNamedCardCopyIntent, SettleNamedCardCopyIntent, instruction, validate_instruction,
)
from .model import (
    AutoContinue, CastOrDeclineChoice, IntentResultObjects, ScalarChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _fields(effect, actor, *, with_offer=False):
    stage = effect.get("stage")
    extra = {
        None: set(), "create": {"stage", "name"}, "offer": {"stage", "cards"},
    }.get(stage)
    if extra is None:
        raise SemanticChoiceError("The named copy has an invalid resolution stage")
    if with_offer:
        extra = extra | {"options_fingerprint"}
    try:
        validate_instruction({key: val for key, val in effect.items() if key not in extra}, player=actor)
    except (ValueError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if set(effect) != set(instruction(actor)) | extra:
        raise SemanticChoiceError("The named copy stage has missing or foreign inputs")
    return stage


def offer_copy_ref(effect):
    cards = effect.get("cards")
    if not isinstance(cards, (list, tuple)) or len(cards) != 1 or type(cards[0]) is not str or not cards[0]:
        raise SemanticChoiceError("The cast requires its one original outside copy")
    return cards[0]


def prepare_named_copy(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("The named copy belongs to its resolving controller")
    stage = _fields(effect, actor)
    if stage is None:
        choices = context.query.remaining_named_copy_choices()
        if not choices:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="All the source's names have been chosen.",
            )
        return requested_preparation(
            prompt="Choose an unused card name.",
            choice=ScalarChoice("card_name", legal_values=choices),
            public_context=FrozenMap({"stack": context.stack_ref}),
            continuation_effect=FrozenMap(effect),
        )
    if stage == "create":
        create = CreateNamedCardCopyIntent(actor, context.stack_ref, effect["name"])
        offer = FrozenMap({**instruction(actor), "stage": "offer", "cards": []})
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=create,
            reason="Create the committed named copy outside the game.",
            prepend_effects=(offer,),
            objects_from_result=IntentResultObjects(0, 0),
        )
    ref = offer_copy_ref(effect)
    options = tuple(context.query.authorized_cast_options())
    if not options:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=SettleNamedCardCopyIntent(actor, context.stack_ref, ref),
            reason="The named copy cannot be cast.",
        )
    return requested_preparation(
        prompt="Cast the named copy and pay its costs, or decline?",
        choice=CastOrDeclineChoice(options),
        public_context=FrozenMap({"stack": context.stack_ref, "cast_options": options}),
        continuation_effect=FrozenMap({**effect, "options_fingerprint": discover_options_fingerprint(options)}),
    )


def complete_named_copy(continuation, response, query):
    effect = continuation.effect
    actor = continuation.semantic_frame.controller
    if actor not in query.active_seats:
        raise SemanticChoiceError("The named-copy chooser has left the game")
    stage = _fields(effect, actor, with_offer=effect.get("stage") == "offer")
    if stage is None:
        choice = response.get("card_name")
        if type(choice) is not str:
            raise SemanticChoiceError("Choose one remaining name")
        name = next((name for name in query.remaining_named_copy_choices()
                     if choice.strip().casefold() == name.casefold()), None)
        if name is None:
            raise SemanticChoiceError("Choose one remaining name")
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            **instruction(actor), "stage": "create", "name": name,
        }),))
    if stage != "offer":
        raise SemanticChoiceError("The named copy is not waiting for a player choice")
    options = tuple(query.authorized_cast_options())
    if discover_options_fingerprint(options) != effect["options_fingerprint"]:
        raise SemanticChoiceError("The named copy's permitted options changed")
    from .bounded_hand_cast import _submitted_cast

    submitted = _submitted_cast(response)
    ref = offer_copy_ref(effect)
    if submitted is None:
        return intent_completion(intent=SettleNamedCardCopyIntent(actor, continuation.stack_ref, ref))
    return intent_completion(
        intent=SettleNamedCardCopyIntent(
            actor, continuation.stack_ref, ref, effect["options_fingerprint"], submitted,
        ),
    )
