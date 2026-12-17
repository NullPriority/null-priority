from functools import partial

from _quorune_rules_native import FixedPaymentChoice

from ..fixed_effect_payment import FixedEffectPaymentSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.shared_type_return import shared_return_offer, paid_return
from .fixed_effect_payment import prepare_fixed_payment_cost, complete_fixed_payment_cost
from .model import SemanticChoiceCompletion, SemanticChoiceError


def _price(effect, actor, query, *, resumed):
    ref = effect.get("shared_type_return")
    required = shared_return_offer(actor, ref)
    extras = {"_choice_actor", "_stack_label", "_legal_objects", "_return_identity"} if resumed else set()
    if (type(ref) is not str or set(effect) != set(required) | extras
            or type(effect.get("schema_version")) is not int or actor not in query.active_seats
            or any(effect[key] != value for key, value in required.items())):
        raise SemanticChoiceError("Invalid shared-type return payment")
    target = query.object(ref, zones=("graveyard",))
    if (target is None or target.owner != actor or target.token or not target.logical_object_id
            or not {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}.intersection(target.types)
            or resumed and target.logical_object_id != effect["_return_identity"]):
        raise SemanticChoiceError("The original permanent card is no longer eligible")
    price = FixedEffectPaymentSpec("sacrifice", predicate=ObjectQuerySpec(
        zones=("battlefield",), controller=actor))
    return price, partial(FixedPaymentChoice.shares_card_type, target.types), target


def prepare_shared_return(effect, context):
    if context.actor != context.stack_controller:
        raise SemanticChoiceError("Only the resolving controller may sacrifice")
    price, matches, card = _price(effect, context.actor, context.query, resumed=False)
    return prepare_fixed_payment_cost(price, {**effect, "_return_identity": card.logical_object_id},
                                      context, object_filter=matches)


def complete_shared_return(continuation, response, query):
    effect = continuation.effect
    actor = effect["_choice_actor"]
    if actor != continuation.semantic_frame.controller:
        raise SemanticChoiceError("The sacrifice payer changed")
    price, matches, card = _price(effect, actor, query, resumed=True)
    paid = complete_fixed_payment_cost(price, effect, response, query, object_filter=matches)
    if not paid.intents:
        return paid
    return SemanticChoiceCompletion(intents=paid.intents, prepend_effects=(
        FrozenMap(paid_return(actor, card.ref, card.logical_object_id)),))
