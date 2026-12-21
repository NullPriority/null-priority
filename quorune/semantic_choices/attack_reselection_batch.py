"""Sequentially offer optional recipient reselection for each attacking creature (CR 508.7)."""

from ..attack_reselection import ReselectAttackIntent
from ..replacement.immutable import FrozenMap
from ..rules.attack_reselection_batch import FIELD
from ..rules.attacking_card_entry import AttackingEntryRecipient
from .attack_reselection import _recipients
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _pending_attackers(query):
    rows = [
        card for card in query.objects(zones=("battlefield",))
        if card.attacking and "creature" in card.types and not card.phased_out
    ]
    rows.sort(key=lambda card: card.ref)
    return tuple((card.ref, card.object_id, card.logical_object_id) for card in rows)


def _prepare_next(base_effect, pending, context_actor, stack_ref, query):
    for index, (ref, object_id, logical_id) in enumerate(pending):
        card = query.object(ref, zones=("battlefield",))
        if (card is None or card.object_id != object_id or card.logical_object_id != logical_id
                or not card.attacking or "creature" not in card.types or card.phased_out):
            continue
        recipients = _recipients(query, card)
        values = ("decline", *recipients)
        remaining = pending[index + 1:]
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose what attacking creature {ref} attacks, or decline.",
                choice=ScalarChoice(field_name="choice", legal_values=values),
                public_context=FrozenMap({
                    "stack": stack_ref,
                    "operation": "choose_option",
                    "attacker": ref,
                    "options": [{"id": opt, "label": opt} for opt in values],
                }),
            ),
            continuation_effect=FrozenMap({
                **base_effect,
                "_choice_actor": context_actor,
                "_current_attacker_ref": ref,
                "_current_attacker_id": object_id,
                "_reselection_identity": logical_id,
                "_legal_values": values,
                "_recipients": {key: value.to_dict() for key, value in recipients.items()},
                "_pending_attackers": remaining,
            }),
        )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(base_effect),
        auto_continue=AutoContinue(reason="There are no attacking creatures left to reselect."),
    )


def prepare_reselection_batch(effect, context):
    base = {key: value for key, value in effect.items() if not key.startswith("_")}
    if (set(base) != {"op", "player", FIELD}
            or base["op"] != "choose_option"
            or (base[FIELD] is not True and base[FIELD] != "targets")
            or base["player"] != context.actor
            or context.actor != context.stack_controller):
        raise SemanticChoiceError("Malformed batch attack reselection")
    pending = (
        tuple(tuple(row) for row in effect["_pending_attackers"])
        if "_pending_attackers" in effect
        else _pending_attackers(context.query)
    )
    if base[FIELD] == "targets":
        stack = context.query.stack_object(context.stack_ref)
        if stack is None or stack.controller != context.actor or len(stack.targets) > 2:
            raise SemanticChoiceError("Missing original attacking targets")
        pending = tuple(row for row in pending if row[0] in stack.targets)
    return _prepare_next(base, pending, context.actor, context.stack_ref, context.query)


def complete_reselection_batch(continuation, response, query):
    effect = continuation.effect
    actor = effect.get("_choice_actor") or effect.get("player")
    if effect.get("player") != actor or actor not in query.active_seats:
        raise SemanticChoiceError("Batch attack reselection lost its active controller")
    choice = response.get("choice")
    legal = effect.get("_legal_values", ())
    if type(choice) is not str or choice not in legal:
        raise SemanticChoiceError("Invalid attack recipient")
    intents = ()
    if choice != "decline":
        ref = effect.get("_current_attacker_ref")
        object_id = effect.get("_current_attacker_id")
        logical_id = effect.get("_reselection_identity")
        card = query.object(ref, zones=("battlefield",)) if type(ref) is str else None
        if (card is None or card.object_id != object_id or card.logical_object_id != logical_id
                or not card.attacking or "creature" not in card.types or card.phased_out):
            raise SemanticChoiceError("Stale attacking creature")
        recipient = AttackingEntryRecipient.from_dict(effect["_recipients"][choice])
        if _recipients(query, card).get(choice) != recipient:
            raise SemanticChoiceError("Stale attack recipient")
        intents = (ReselectAttackIntent(actor, card.object_id, card.logical_object_id, recipient),)
    remaining = tuple(tuple(row) for row in effect.get("_pending_attackers", ()))
    if not remaining:
        return SemanticChoiceCompletion(intents=intents)
    base = {key: value for key, value in effect.items() if not key.startswith("_")}
    return SemanticChoiceCompletion(
        intents=intents,
        repeat_effect=FrozenMap({**base, "_pending_attackers": remaining}),
    )
