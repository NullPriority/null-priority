"""Select a public recipient using the attacker's controller, not the chooser."""
from ..attack_reselection import ReselectAttackIntent
from ..replacement.immutable import FrozenMap
from ..rules.attacking_card_entry import AttackingEntryRecipient
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
)
from .model import automatic_preparation, intent_completion, requested_preparation
from .token_destination_plans import legal_attacking_destinations


def _recipients(query, attacker):
    result = {}
    # Both preparation and completion receive fresh controller-scoped facts.
    # Retain the established ordering and the public-object incarnation check.
    candidates = getattr(query, "reselection_candidates", None)
    allowed = None if candidates is None else frozenset(candidates.get(attacker.controller, ()))
    for ref in legal_attacking_destinations(query, attacker.controller):
        if allowed is not None and ref not in allowed:
            continue
        permanent = None if ref in query.active_seats else query.object(ref, zones=("battlefield",))
        result[ref] = AttackingEntryRecipient(ref, permanent.logical_object_id if permanent else None)
    return result


def prepare_reselection(effect, context):
    ref = effect["reselect_attack"]
    if (set(effect) != {"op", "player", "reselect_attack"} or effect["op"] != "choose_option"
            or effect["player"] != context.actor or context.actor != context.stack_controller):
        raise SemanticChoiceError("Malformed attack reselection")
    card = context.query.object(ref, zones=("battlefield",)) if ref else None
    if card is None or not card.attacking or "creature" not in card.types:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="The target is no longer attacking",
        )
    recipients = _recipients(context.query, card)
    values = ("decline", *recipients)
    return requested_preparation(
        prompt="Choose what the attacking creature attacks, or decline.",
        choice=ScalarChoice(field_name="choice", legal_values=values),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_option",
            "options": [{"id": ref, "label": ref} for ref in values]}),
        continuation_effect=FrozenMap({**effect, "_legal_values": values,
            "_reselection_identity": card.logical_object_id,
            "_recipients": {key: value.to_dict() for key, value in recipients.items()}}),
    )


def complete_reselection(continuation, response, query):
    effect = continuation.effect
    choice = response.get("choice")
    if type(choice) is not str or choice not in effect["_legal_values"]:
        raise SemanticChoiceError("Invalid attack recipient")
    if choice == "decline":
        return SemanticChoiceCompletion()
    card = query.object(effect["reselect_attack"], zones=("battlefield",))
    if (card is None or card.logical_object_id != effect["_reselection_identity"]
            or not card.attacking or "creature" not in card.types):
        raise SemanticChoiceError("Stale attacking creature")
    recipient = AttackingEntryRecipient.from_dict(effect["_recipients"][choice])
    if _recipients(query, card).get(choice) != recipient:
        raise SemanticChoiceError("Stale attack recipient")
    return intent_completion(
        intent=ReselectAttackIntent(
            effect["player"], card.object_id, card.logical_object_id, recipient),
    )
