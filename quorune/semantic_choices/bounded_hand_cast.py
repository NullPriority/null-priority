from __future__ import annotations

"""A principal-private choice to cast one current hand spell or decline."""

from collections.abc import Mapping
from ..bounded_hand_cast_model import COMBAT_COMMANDER_VERSION, NONHAND_PERMANENT_VERSION, BoundedHandCastSpec, ResolveBoundedHandCastIntent
from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..rules.hand_inspection import InspectHandIntent
from .model import (
    AutoContinue, CastOrDeclineChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _inspected_hand(query, owner):
    return tuple(sorted(query.objects(zones=("hand",), owner=owner), key=lambda row: row.ref))


def _hand_identities(rows):
    return tuple((row.ref, row.logical_object_id) for row in rows)


def _land_fallback(spec, actor):
    if spec.schema_version == NONHAND_PERMANENT_VERSION:
        from ..object_predicate import ObjectQuerySpec

        return (FrozenMap({
            "op": "put_card_from_hand", "player": actor, "tapped": False,
            "query": ObjectQuerySpec(zones=("hand",), types_all=("land",)).canonical_dict(),
            "prompt": "You may put a land card from your hand onto the battlefield.",
        }),)
    return ()


def prepare_bounded_hand_cast(effect, context):
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError('The hand free cast requires its original resolving controller')
    try:
        spec = BoundedHandCastSpec.from_effect(effect, actor=context.actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    options = tuple(context.query.authorized_cast_options())
    preparation = ()
    continuation = dict(effect)
    private_context = {'stack': context.stack_ref, 'operation': effect['op'], 'cast_options': options}
    prompt = 'Cast one eligible spell from your hand without paying its mana cost?'
    if spec.schema_version == COMBAT_COMMANDER_VERSION:
        prompt = "Cast your commander from the command zone without paying its mana cost?"
    if spec.hand_owner in context.query.active_seats:
        owner = spec.hand_owner
        rows = _inspected_hand(context.query, owner)
        preparation = (InspectHandIntent(
            actor=context.actor, player=owner, refs=tuple(row.ref for row in rows),
            reason=context.stack_label, public=False, source_stack_ref=context.stack_ref,
        ),)
        continuation["_inspected_hand_identities"] = _hand_identities(rows)
        private_context.update(
            target=owner, objects=[{"id": row.ref, "name": row.printed_name} for row in rows],
        )
        prompt = f"Cast one eligible spell from {owner}'s hand without paying its mana cost?"
    if not options:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason='The current hand offers no legal free cast.',
            prepend_effects=_land_fallback(spec, context.actor),
            intents=preparation,
        )
    return requested_preparation(
        prompt=prompt,
        choice=CastOrDeclineChoice(options),
        public_context=FrozenMap(private_context),
        continuation_effect=FrozenMap({**continuation, '_options_fingerprint': discover_options_fingerprint(options)}),
        preparation_intents=preparation,
    )


def _submitted_cast(response):
    choice = response.get('choice')
    nested = response.get('cast')
    flat = {key: value for key, value in response.items()
            if key not in {'action', 'action_id', 'cast', 'choice', 'choice_schema'}}
    if choice == 'decline' and nested is None and not flat:
        return None
    if (choice != 'cast' or nested is not None and not isinstance(nested, Mapping)
            or nested is not None and nested.keys() & flat.keys()):
        raise SemanticChoiceError('Choose one current hand free cast or decline')
    return FrozenMap({**(nested or {}), **flat})


def complete_bounded_hand_cast(continuation, response, query):
    effect = continuation.effect
    raw = {key: value for key, value in effect.items() if key not in {
        "_options_fingerprint", "_inspected_hand_identities",
    }}
    try:
        actor = effect['player']
        spec = BoundedHandCastSpec.from_effect(raw, actor=actor)
        if spec.hand_owner is not None and (
            actor != continuation.semantic_frame.controller
            or spec.hand_owner not in query.active_seats
            or effect.get("_inspected_hand_identities") != _hand_identities(_inspected_hand(query, spec.hand_owner))
        ):
            raise ValueError("The original inspected hand changed before the cast choice")
        options = tuple(query.authorized_cast_options())
        fingerprint = effect['_options_fingerprint']
        if actor not in query.active_seats or not options or discover_options_fingerprint(options) != fingerprint:
            raise ValueError('The hand free cast options changed')
        intent = ResolveBoundedHandCastIntent(actor, continuation.stack_ref, spec, fingerprint, _submitted_cast(response))
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return intent_completion(
        intent=intent,
        prepend_effects=_land_fallback(spec, actor) if intent.response is None else (),
    )
