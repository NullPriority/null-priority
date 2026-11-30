"""Seal a mandatory private choice over the controller's hand or live library top."""

from ..public_zone_moves import PublicBattlefieldController
from ..replacement.immutable import FrozenMap
from ..rules.hand_or_top_reveal import RevealSelectedHandCardIntent, exact_reveal_effect
from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent, RevealLibraryCardsIntent
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


_IDENTITY_FIELD = "_hand_or_top_identities"
_SOURCE_FIELD = "_hand_or_top_source"
_TOP = "top"


def _current_rows(query, actor):
    rows = sorted(query.objects(zones=("hand",), owner=actor), key=lambda row: row.ref)
    hand = {
        f"hand:{row.ref}": row
        for row in rows
        if row.physical_card and not row.token and not row.face_down and row.known_to_actor
    }
    refs = query.library_refs(actor, top_first=True)
    if not refs:
        return hand
    top = query.object(refs[0], zones=("library",))
    if top is None or top.owner != actor or not top.physical_card or top.token or top.face_down:
        raise SemanticChoiceError("The controller's current physical library top is unavailable")
    return {_TOP: top, **hand}


def _identity(row):
    return row.object_id, row.logical_object_id, row.ref


def prepare_hand_or_top_reveal(effect, context):
    actor = context.actor
    if (actor != context.stack_controller or actor not in context.query.active_seats
            or not exact_reveal_effect(effect, player=actor)):
        raise SemanticChoiceError("Hand-or-top reveal belongs to the resolving controller")
    rows = _current_rows(context.query, actor)
    if not rows:
        return SemanticChoicePreparation(
            None, FrozenMap(effect), auto_continue=AutoContinue("There is no available card to reveal"),
        )
    options = tuple({
        "id": value,
        "label": ("Reveal the top card of your library" if value == _TOP
                  else f"Reveal {row.printed_name} from your hand"),
    } for value, row in rows.items())
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Reveal a card from your hand or the top of your library.",
            choice=ScalarChoice(field_name="choice", legal_values=tuple(rows)),
            public_context=FrozenMap({"operation": effect["op"], "stack": context.stack_ref, "options": options}),
        ),
        continuation_effect=FrozenMap({
            **effect, _IDENTITY_FIELD: {value: _identity(row) for value, row in rows.items()},
            _SOURCE_FIELD: context.source_ref or context.stack_ref,
        }),
    )


def complete_hand_or_top_reveal(continuation, response, query):
    actor = continuation.semantic_frame.controller
    effect = continuation.effect
    original = {key: value for key, value in effect.items() if key not in {_IDENTITY_FIELD, _SOURCE_FIELD}}
    choice = response.get("choice")
    if not exact_reveal_effect(original, player=actor) or type(choice) is not str:
        raise SemanticChoiceError("Choose one originally offered card to reveal")
    row = _current_rows(query, actor).get(choice)
    if row is None or _identity(row) != effect[_IDENTITY_FIELD].get(choice):
        raise SemanticChoiceError("The selected card no longer has its offered incarnation")

    reason = continuation.note or "Reveal a card"
    if choice == _TOP:
        reveal = RevealLibraryCardsIntent(
            actor, actor, actor, (row.ref,), reason, public=True, announce_public_top=True,
        )
    else:
        reveal = RevealSelectedHandCardIntent(
            actor, continuation.stack_ref, effect[_SOURCE_FIELD], row.object_id, row.logical_object_id, row.ref,
        )
    intents = (reveal,)
    if "creature" in row.types:
        intents += (MoveObjectsSimultaneouslyIntent(
            actor, (row.ref,), (row.zone,), "battlefield", reason,
            owned_only=True, battlefield_controller=PublicBattlefieldController.ACTOR,
        ),)
    return SemanticChoiceCompletion(intents=intents)
