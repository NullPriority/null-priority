"""Pay one ordinary mana price before using the canonical ability-copy choice."""

from ..rules.nonmana_activation_copy_model import ACTIVATION_COPY_CONTEXT, ActivationCopySource
from ..replacement.immutable import FrozenMap
from ..rules.nonmana_activation_copy import (
    EQUIPPED_PAYMENT, PAID_EQUIPPED_SCOPE, PAYMENT, equipped_copy_scope,
    validate_equipped_copy_payment, validate_nonmana_activation_payment,
)
from .fixed_effect_payment import complete_fixed_payment_cost, prepare_fixed_payment_cost
from .model import SemanticChoiceCompletion, SemanticChoiceError
from .model import automatic_preparation


def _equipped_price(effect, actor, query, stack_ref, program_key, source):
    from .defaults import round_source

    trigger = round_source(query, stack_ref, actor, program_key)
    if trigger is None or trigger.kind not in {"triggered_ability", "triggered_ability_copy"} or trigger.targets:
        raise SemanticChoiceError("The one-mana copy requires its resolving untargeted trigger")
    original = source.item()
    validate_equipped_copy_payment(
        effect, actor=actor, target=original.ref, source=source.to_dict(),
        scope=equipped_copy_scope(program_key, original),
    )
    live = query.stack_object(original.ref)
    if live is None:
        if not source.departed:
            raise SemanticChoiceError("The activated ability lacks committed departure information")
    elif (source.departed or live.kind != original.kind or live.controller != original.controller
          or live.semantic_key != original.semantic_key or live.modes != tuple(original.modes)):
        raise SemanticChoiceError("The activated ability no longer matches the equipped trigger")
    return EQUIPPED_PAYMENT


def _copy_after_payment(effect, actor, query, stack_ref, program_key, *, complete=False):
    local = {"_choice_actor", "_legal_objects", "_stack_label"} if complete else set()
    try:
        copy, = effect["effects"]
        source = ActivationCopySource.from_dict(copy[ACTIVATION_COPY_CONTEXT])
        original = source.item()
        if complete and (not local <= set(effect) or effect["_choice_actor"] != actor):
            raise ValueError("The activation copy payment is missing its original chooser")
        data = {key: value for key, value in effect.items() if key not in local}
        if PAID_EQUIPPED_SCOPE in data:
            price = _equipped_price(data, actor, query, stack_ref, program_key, source)
        else:
            validate_nonmana_activation_payment(data, actor=actor, target=original.ref, source=source.to_dict())
            price = PAYMENT
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    # The next instruction is bound on the observer's stack item. Fetch its
    # retained activation atomically, without resolving nested mode effects
    # (including unchosen attachment references) against the observer.
    return price, FrozenMap({
        "op": "copy_stack_item", "stack": original.ref, "copy_source": "$context." + ACTIVATION_COPY_CONTEXT,
    })


def prepare_nonmana_activation_copy_payment(effect, context):
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Only the resolving activation-copy controller can pay")
    price, _ = _copy_after_payment(effect, context.actor, context.query, context.stack_ref, context.semantic_program_id)
    prepared = prepare_fixed_payment_cost(price, effect, context)
    if not prepared.request.public_context["payable"]:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="The activation-copy cost cannot be paid",
        )
    return prepared


def complete_nonmana_activation_copy_payment(continuation, response, query):
    actor = continuation.semantic_frame.controller
    if actor not in query.active_seats:
        raise SemanticChoiceError("The activation-copy controller left the game")
    effect = continuation.effect
    price, result = _copy_after_payment(effect, actor, query, continuation.stack_ref,
                                        continuation.semantic_frame.semantic_program_id, complete=True)
    settled = complete_fixed_payment_cost(price, effect, response, query)
    return SemanticChoiceCompletion(intents=settled.intents, prepend_effects=(result,) if settled.intents else ())
