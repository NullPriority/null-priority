"""Resolve an atomic exchange, then quote the acquired subject's current price."""

from ..continuous_effect_state import ResolutionEffectSource
from ..replacement.immutable import FrozenMap
from ..rules.creature_exchange_payment import FIELD, QUOTE
from ..semantic_runtime.control_intents import ExchangePermanentControlIntent
from ..semantic_runtime.energy_payment import PayEnergyIntent
from ..semantic_runtime.intents import ZoneMoveIntent
from ..zone_trigger_events import ZoneTransitionKind
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


_EXCHANGE_FIELDS = {"op", "player", "source", "target", FIELD}
_QUOTE_FIELDS = {"op", "player", "source", "target", QUOTE}
_RESUMED_QUOTE_FIELDS = _QUOTE_FIELDS | {"_energy_price", "_choice_actor", "_stack_label"}


def prepare_creature_exchange(effect, context):
    if (set(effect) != _EXCHANGE_FIELDS or type(effect.get(FIELD)) is not int or effect[FIELD] != 1
            or effect.get("player") != context.actor or context.actor != context.stack_controller):
        raise SemanticChoiceError("The creature exchange requires its exact original trigger")
    snapshot = context.query.resolution_source
    stack = context.query.stack_object(context.stack_ref)
    source_ref, target_ref = effect["source"], effect["target"]
    left = context.query.object(source_ref, zones=("battlefield",)) if source_ref is not None else None
    right = context.query.object(target_ref, zones=("battlefield",)) if target_ref is not None else None
    if left is None or right is None:
        return SemanticChoicePreparation(
            request=None, continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue("The original subjects are no longer available."),
        )
    if (snapshot is None or left.logical_object_id != snapshot.logical_object_id or left.phased_out
            or stack is None or stack.kind != "triggered_ability" or stack.targets != (target_ref,)
            or not _matches_original_target(stack, right)
            or right.phased_out or "creature" not in right.types or right.controller == context.actor):
        raise SemanticChoiceError("The creature exchange lost its original source or legal target")
    exchange = ExchangePermanentControlIntent(
        context.actor, (source_ref, target_ref), ResolutionEffectSource(**snapshot.to_dict()), context.stack_label,
        energy_followup=True,
    )
    return SemanticChoicePreparation(
        request=None, continuation_effect=FrozenMap(effect), preparation_intents=(exchange,),
        auto_continue=AutoContinue("Apply the committed creature exchange.", committed_effects_from_result=0),
    )


def _matches_original_target(stack, target):
    snapshot = stack.target_snapshots.get(target.ref, {})
    counter = snapshot.get("zone_change_counter")
    return (snapshot.get("object_id") == target.object_id and type(counter) is int
            and target.logical_object_id == f"{target.object_id}@{counter}")


def _quote_subject(effect, query):
    target = query.object(effect["target"], zones=("battlefield",))
    if target is None or target.phased_out or target.logical_object_id != effect[QUOTE]:
        raise SemanticChoiceError("The energy quote lost the original exchanged permanent")
    if target.mana_value < 0 or not float(target.mana_value).is_integer():
        raise SemanticChoiceError("The exchanged permanent requires one current mana value")
    return target


def prepare_creature_exchange_payment(effect, context):
    if (set(effect) != _QUOTE_FIELDS or effect.get("player") != context.actor
            or context.actor != context.stack_controller or context.actor not in context.query.active_seats):
        raise SemanticChoiceError("The exchanged permanent's energy quote has an invalid player or shape")
    target = _quote_subject(effect, context.query)
    amount = int(target.mana_value)
    if context.query.player_counter(context.actor, "energy") < amount:
        return SemanticChoicePreparation(
            request=None, continuation_effect=FrozenMap(effect),
            preparation_intents=_sacrifice_exchanged_subject(context.actor, target, reason=context.stack_label),
            auto_continue=AutoContinue("The energy price could not be paid."),
        )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=f"Pay {amount} energy or decline and sacrifice the exchanged permanent if you control it.",
            choice=ScalarChoice(field_name="choice", legal_values=("pay", "decline")),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_option",
                                      "target": target.ref, "energy_price": amount}),
        ),
        continuation_effect=FrozenMap({**dict(effect), "_energy_price": amount,
                                      "_choice_actor": context.actor, "_stack_label": context.stack_label}),
    )


def complete_creature_exchange_payment(continuation, response, query):
    effect = continuation.effect
    actor = effect.get("_choice_actor")
    if set(effect) != _RESUMED_QUOTE_FIELDS or actor != effect.get("player") or actor not in query.active_seats:
        raise SemanticChoiceError("The original controller must choose the exchange payment")
    target = _quote_subject(effect, query)
    amount = effect["_energy_price"]
    if type(amount) is not int or target.mana_value != amount:
        raise SemanticChoiceError("The exchanged permanent's energy price changed")
    selection = response.get("choice")
    reason = effect["_stack_label"]
    if selection == "pay":
        if query.player_counter(actor, "energy") < amount:
            raise SemanticChoiceError("The quoted energy cost cannot be paid")
        intents = (PayEnergyIntent(actor, actor, amount, reason),) if amount else ()
    elif selection == "decline":
        intents = _sacrifice_exchanged_subject(actor, target, reason=reason)
    else:
        raise SemanticChoiceError("Choose to pay the quoted energy or decline")
    return SemanticChoiceCompletion(intents=intents)


def _sacrifice_exchanged_subject(actor, target, *, reason):
    if target.controller != actor or target.sacrifice_prohibited:
        return ()
    return (ZoneMoveIntent(
        actor=actor, object_ref=target.ref, expected_zones=("battlefield",), destination="graveyard",
        reason=reason, controlled_only=True, optional_if_missing=True,
        expected_zone_change_counter=int(target.logical_object_id.rpartition("@")[2]),
        transition_kind=ZoneTransitionKind.SACRIFICE,
    ),)
