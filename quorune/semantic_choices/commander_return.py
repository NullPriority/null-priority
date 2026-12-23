from __future__ import annotations

"""Choose a currently owned physical commander and move through the zone owner."""

from ..replacement.immutable import FrozenMap
from ..rules.commander_return_choice import (
    COMMANDER_RETURN_FIELD, is_commander_battlefield_entry_effect, is_commander_return_effect,
)
from ..rules.selected_commander_entry import selected_commander_entry_effect
from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
from .commander_choice import CommanderOffer
from .model import AutoContinue, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation
from .model import automatic_preparation, intent_completion


def _eligible_commanders(query, actor):
    rows = sorted(
        (row for row in query.objects(zones=("command",), owner=actor)
         if row.commander and not row.token and row.known_to_actor),
        key=lambda row: row.ref,
    )
    if any(row.owner != actor for row in rows):
        raise SemanticChoiceError("Commander return candidates changed their original public identities")
    return tuple(rows)


def _movement(actor, reference, label):
    return MoveObjectsSimultaneouslyIntent(
        actor=actor, object_refs=(reference,), expected_zones=("command",),
        destination="hand", reason=label, owned_only=True,
    )


def prepare_commander_return(effect, context):
    actor = context.actor
    optional_entry = is_commander_battlefield_entry_effect(effect, actor=actor)
    if (not optional_entry and not is_commander_return_effect(effect, actor=actor)) or actor != context.stack_controller:
        raise SemanticChoiceError("Commander return belongs to the controller of the resolving ability")
    rows = _eligible_commanders(context.query, actor)
    offer = CommanderOffer(rows, ("command",), optional=optional_entry)
    if not rows or not optional_entry and len(rows) == 1:
        intents = (_movement(actor, rows[0].ref, context.stack_label),) if rows else ()
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=intents,
            reason="Resolve the command-zone return with at most one commander",
        )
    return SemanticChoicePreparation(
        request=offer.request(
            context, effect["op"],
            "You may put one of your commanders onto the battlefield." if optional_entry
            else "Choose one of your commanders to put into your hand.",
            owner_relation="actor",
        ),
        continuation_effect=FrozenMap({
            **dict(effect), "_return_candidates": offer.snapshot(),
            "_stack_label": context.stack_label,
        }),
    )


def complete_commander_return(continuation, response, query):
    effect = continuation.effect
    actor = continuation.semantic_frame.controller
    fields = {"op", "player", COMMANDER_RETURN_FIELD}
    if set(effect) != fields | {"_return_candidates", "_stack_label"}:
        raise SemanticChoiceError("Commander return continuation has invalid fields")
    base = {key: effect[key] for key in fields}
    optional_entry = is_commander_battlefield_entry_effect(base, actor=actor)
    if (not optional_entry and not is_commander_return_effect(base, actor=actor)
            or actor not in query.active_seats
            or type(effect["_stack_label"]) is not str or not effect["_stack_label"]):
        raise SemanticChoiceError("Commander return continuation lost its resolving controller")
    rows = _eligible_commanders(query, actor)
    offer = CommanderOffer(rows, ("command",), optional=optional_entry)
    chosen = offer.select(effect["_return_candidates"], response)
    if chosen is None:
        return SemanticChoiceCompletion()
    if optional_entry:
        selected = selected_commander_entry_effect(chosen.ref, chosen.logical_object_id, actor)
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(selected),))
    return intent_completion(intent=_movement(actor, chosen.ref, effect["_stack_label"]))
