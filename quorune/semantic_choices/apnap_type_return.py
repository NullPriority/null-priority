"""Public APNAP creature-type choices followed by a single graveyard return batch."""

from dataclasses import replace

from ..creature_subtypes import canonical_creature_subtype
from collections.abc import Mapping

from ..public_zone_moves import PublicBattlefieldController, PublicZoneMoveObject
from ..rules.apnap_type_return import (
    APNAP_OWN_CREATURE_RETURN_FIELD, APNAP_OWN_CREATURE_RETURN_STATE, apnap_own_creature_return_effect,
)
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.zone_move_intent import MultiownerFrontFaceGraveyardReturnIntent
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _stage(effect, query, stack_ref):
    order = tuple(query.apnap_order)
    choices = effect.get("_type_return_choices", ())
    if (not order or not isinstance(choices, (tuple, list)) or len(choices) >= len(order)
            or any(type(value) is not str or canonical_creature_subtype(value) != value for value in choices)):
        raise SemanticChoiceError("The public type choices changed their APNAP order")
    if choices and (tuple(effect.get("_type_return_order", ())) != order
                    or effect.get("_type_return_stack") != stack_ref
                    or effect.get("player") != order[len(choices)]):
        raise SemanticChoiceError("The typed return lost its original choices")
    return order, tuple(choices)


def prepare_type_return(effect, context, request):
    order, choices = _stage(effect, context.query, context.stack_ref)
    actor = order[len(choices)]
    if context.actor != actor:
        raise SemanticChoiceError("Only the current APNAP chooser may select a type")
    base = request(context.stack_ref)
    return SemanticChoicePreparation(
        request=replace(base, public_context=FrozenMap({
            **base.public_context, "previous_choices": [
                {"player": seat, "creature_type": kind} for seat, kind in zip(order, choices)
            ],
        })),
        continuation_effect=FrozenMap({
            **effect, "player": actor, "_type_return_order": order,
            "_type_return_stack": context.stack_ref, "_type_return_choices": choices,
        }),
    )


def chosen_type_graveyard_return_intents(query, *, actor, owners, chosen_types, reason):
    refs = tuple(row.ref for seat in owners for row in query.objects(zones=("graveyard",), owner=seat)
                 if row.physical_card and not row.face_down and "creature" in row.types
                 and (chosen_types.intersection(row.subtypes) or "changeling" in {k.casefold() for k in row.keywords}))
    if not refs:
        return ()
    return (MultiownerFrontFaceGraveyardReturnIntent(
        actor=actor, object_refs=refs,
        expected_zones=("graveyard",), destination="battlefield", reason=reason,
        battlefield_controller=PublicBattlefieldController.OWNER,
    ),)


def complete_type_return(continuation, response, query):
    effect = continuation.effect
    order, choices = _stage(effect, query, continuation.stack_ref)
    raw = response.get("creature_type")
    choice = canonical_creature_subtype(raw) if type(raw) is str else None
    if (set(response) - {"creature_type", "action", "action_id", "choice_schema"}
            or response.get("action", "choose") != "choose" or choice is None):
        raise SemanticChoiceError("Choose one creature type from the public catalog")
    actor = order[len(choices)]
    record = RecordChoiceIntent(actor, "choice.creature_type", f"{actor} chose {choice}.",
                                FrozenMap({"player": actor, "creature_type": choice}))
    choices = (*choices, choice)
    if len(choices) < len(order):
        return SemanticChoiceCompletion(intents=(record,), repeat_effect=FrozenMap({
            **effect, "_type_return_choices": choices, "player": order[len(choices)],
        }))
    intents = chosen_type_graveyard_return_intents(
        query, actor=continuation.semantic_frame.controller, owners=order, chosen_types=set(choices),
        reason="Selected creature type union",
    )
    return SemanticChoiceCompletion(intents=(record, *intents))

def _is_owned_graveyard_creature(row, seat):
    return (row.zone == "graveyard" and row.owner == seat and row.physical_card and not row.token
            and not row.face_down and "creature" in row.types)


def _apnap_creature_return_cards(query, seat):
    return tuple(sorted(
        (row for row in query.objects(zones=("graveyard",)) if _is_owned_graveyard_creature(row, seat)),
        key=lambda row: row.ref,
    ))


def _apnap_own_creature_return_stage(effect, query, stack_ref):
    initial = apnap_own_creature_return_effect()
    order = tuple(query.apnap_order)
    if not order or type(effect.get(APNAP_OWN_CREATURE_RETURN_FIELD)) is not int:
        raise SemanticChoiceError("APNAP creature return requires its original active player order")
    offered = {seat: cards for seat in order if (cards := _apnap_creature_return_cards(query, seat))}
    current = tuple(offered)
    if effect == {**initial, "player": order[0]}:
        return offered, ()
    state = effect.get(APNAP_OWN_CREATURE_RETURN_STATE)
    if (not isinstance(state, Mapping) or set(state) != {"stack", "order", "eligible", "chosen"}
            or state["stack"] != stack_ref or not isinstance(state["order"], (tuple, list))
            or tuple(state["order"]) != order or not isinstance(state["eligible"], (tuple, list))
            or tuple(state["eligible"]) != current or not isinstance(state["chosen"], (tuple, list))
            or len(state["chosen"]) >= len(current)
            or effect != {**initial, "player": current[len(state["chosen"])], APNAP_OWN_CREATURE_RETURN_STATE: state}):
        raise SemanticChoiceError("APNAP creature return changed its original stack, order or chooser")
    try:
        chosen = tuple(PublicZoneMoveObject.from_dict(row) for row in state["chosen"])
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError("The selected creature card identities are malformed") from exc
    for seat, card in zip(current, chosen):
        if card not in tuple(PublicZoneMoveObject.from_row(row) for row in offered[seat]):
            raise SemanticChoiceError("A previous choice lost its original owned creature card")
    return offered, chosen


def _apnap_own_creature_return_effect(stack_ref, order, eligible, chosen):
    return FrozenMap({
        **apnap_own_creature_return_effect(), "player": eligible[len(chosen)],
        APNAP_OWN_CREATURE_RETURN_STATE: {
            "stack": stack_ref, "order": order, "eligible": eligible, "chosen": [card.to_dict() for card in chosen],
        },
    })


def prepare_apnap_own_creature_return(effect, context):
    if effect.get("player") != context.actor:
        raise SemanticChoiceError("Only the current APNAP player may choose their own creature card")
    offered, chosen = _apnap_own_creature_return_stage(effect, context.query, context.stack_ref)
    if not offered:
        return SemanticChoicePreparation(None, FrozenMap(effect),
            auto_continue=AutoContinue("No graveyard has an eligible creature card"))
    order = tuple(offered)
    staged = _apnap_own_creature_return_effect(context.stack_ref, tuple(context.query.apnap_order), order, chosen)
    actor = order[len(chosen)]
    if context.actor != actor:
        return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=AutoContinue(
            "The active player has no eligible creature card", prepend_effects=(staged,),
        ))
    options = offered[actor]
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose one creature card from your graveyard.",
            choice=ObjectChoice("card", tuple(row.ref for row in options), ("graveyard",), owner_relation="actor"),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": "choose_option",
                "objects": [{"id": row.ref, "owner": row.owner, "name": row.printed_name} for row in options],
                "previous_choices": [{"player": card.owner, "card": card.ref} for card in chosen],
            }),
        ),
        continuation_effect=staged,
    )


def complete_apnap_own_creature_return(continuation, response, query):
    effect = continuation.effect
    if APNAP_OWN_CREATURE_RETURN_STATE not in effect:
        raise SemanticChoiceError("APNAP creature return requires its issued chooser continuation")
    offered, chosen = _apnap_own_creature_return_stage(effect, query, continuation.stack_ref)
    order = tuple(offered)
    actor = order[len(chosen)]
    ref = response.get("card")
    if (set(response) - {"card", "action", "action_id", "choice_schema", "label"}
            or response.get("action", "choose") != "choose" or type(ref) is not str):
        raise SemanticChoiceError("Choose exactly one offered creature card")
    row = next((row for row in offered[actor] if row.ref == ref), None)
    if row is None:
        raise SemanticChoiceError("Choose a current creature card in your own graveyard")
    chosen = (*chosen, PublicZoneMoveObject.from_row(row))
    record = RecordChoiceIntent(actor, "choice.graveyard_return", f"{actor} chose a creature card.",
                                FrozenMap({"player": actor, "card": row.ref}))
    if len(chosen) < len(order):
        return SemanticChoiceCompletion(intents=(record,), repeat_effect=(
            _apnap_own_creature_return_effect(continuation.stack_ref, tuple(query.apnap_order), order, chosen)
        ))
    result = MultiownerFrontFaceGraveyardReturnIntent(
        actor=continuation.semantic_frame.controller, object_refs=tuple(card.ref for card in chosen),
        expected_zones=("graveyard",), destination="battlefield", reason="APNAP creature return",
        battlefield_controller=PublicBattlefieldController.OWNER,
    )
    return SemanticChoiceCompletion(intents=(record, result))
