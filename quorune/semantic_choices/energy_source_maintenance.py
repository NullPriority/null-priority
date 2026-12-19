from __future__ import annotations

"""Scheduled source maintenance: sacrifice this permanent unless you pay fixed {E}."""

from typing import Any, Mapping

from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_CAPABILITY
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.energy_payment import ENERGY_PAYMENT_CAPABILITY, PayEnergyIntent
from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
from ..source_maintenance import SOURCE_MAINTENANCE_CAPABILITY
from ..zone_trigger_events import ZoneTransitionKind
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


ENERGY_SOURCE_MAINTENANCE_CAPABILITY = "trigger.source.energy_maintenance"
ENERGY_SOURCE_MAINTENANCE_TEMPLATE = "first-main-sacrifice-unless-pay-energy-v1"
ENERGY_SOURCE_MAINTENANCE_MECHANIC = "fixed-energy-source-maintenance"
ENERGY_SOURCE_MAINTENANCE_SCHEMA_VERSION = 63

_BASE_FIELDS = {"op", "schema_version", "player", "source", "energy_cost"}
_LOCAL_FIELDS = {"_choice_actor", "_stack_label", "_source_logical_object_id"}


def instruction(
    amount: int = 1,
    *,
    player: str = "$controller",
    source: str | None = "$source.zone_object",
) -> dict[str, Any]:
    if type(amount) is not int or amount <= 0:
        raise ValueError("Energy maintenance requires a positive fixed energy cost")
    return {
        "op": "offer_optional_mana_payment",
        "schema_version": ENERGY_SOURCE_MAINTENANCE_SCHEMA_VERSION,
        "player": player,
        "source": source,
        "energy_cost": amount,
    }


def is_energy_source_maintenance(effect: Any) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == "offer_optional_mana_payment"
        and effect.get("schema_version") == ENERGY_SOURCE_MAINTENANCE_SCHEMA_VERSION
    )


def requirements(effects: Any, target_schema: Any) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or set(effect) != _BASE_FIELDS:
        return ()
    amount = effect.get("energy_cost")
    if (
        type(amount) is not int
        or amount <= 0
        or effect != instruction(amount)
    ):
        return ()
    return (
        ENERGY_SOURCE_MAINTENANCE_CAPABILITY,
        ENERGY_PAYMENT_CAPABILITY,
        FIXED_EFFECT_PAYMENT_CAPABILITY,
        SOURCE_MAINTENANCE_CAPABILITY,
        "zone.change.destination_replacement",
    )


def bind(host: Any, item: Any, effect: Mapping[str, Any]) -> Mapping[str, Any]:
    if not is_energy_source_maintenance(effect):
        return effect
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Missing trusted energy maintenance program")
    deps = requirements(program.effects, program.target_schema)
    if (
        not deps
        or not set(deps) <= set(program.capability_dependencies)
        or program.event != "step.begin"
        or program.active_zone != "battlefield"
        or program.handlers
        or program.cost_schema is not None
    ):
        raise ValueError("Unbound energy maintenance trigger")
    amount = program.effects[0]["energy_cost"]
    source_id = item.source_object_id
    source_card = host.state.cards.get(source_id) if source_id else None
    logical_id = str(item.context.get("source_logical_object_id") or "")
    if not logical_id and source_card is not None:
        logical_id = source_card.logical_object_id
    bound_source = (
        source_card.ref
        if (
            source_card is not None
            and source_card.zone == "battlefield"
            and not source_card.phased_out
            and logical_id
            and source_card.logical_object_id == logical_id
        )
        else None
    )
    if effect != instruction(amount, player=item.controller, source=bound_source):
        # Allow unbound $source.zone_object before source reference substitution.
        if effect != instruction(amount, player=item.controller, source="$source.zone_object"):
            raise ValueError("Changed energy maintenance instruction")
    return {
        **dict(instruction(amount, player=item.controller, source=bound_source)),
        "_choice_actor": item.controller,
        "_stack_label": item.label,
        "_source_logical_object_id": logical_id,
    }


def _validated(effect: Mapping[str, Any], actor: str, query: SemanticChoiceQuery) -> int:
    if set(effect) != _BASE_FIELDS | _LOCAL_FIELDS:
        raise SemanticChoiceError("Energy maintenance continuation fields are malformed")
    amount = effect.get("energy_cost")
    if (
        type(amount) is not int
        or amount <= 0
        or effect.get("op") != "offer_optional_mana_payment"
        or effect.get("schema_version") != ENERGY_SOURCE_MAINTENANCE_SCHEMA_VERSION
        or effect.get("player") != actor
        or actor not in query.active_seats
        or any(type(effect[key]) is not str or not effect[key] for key in ("_choice_actor", "_stack_label", "_source_logical_object_id"))
        or effect["_choice_actor"] != actor
    ):
        raise SemanticChoiceError("Energy maintenance identity or cost is malformed")
    return amount


def _original_battlefield_source(effect: Mapping[str, Any], query: SemanticChoiceQuery):
    ref = effect.get("source")
    if not isinstance(ref, str) or not ref:
        return None
    source = query.object(ref, zones=("battlefield",))
    if source is None or source.phased_out or source.logical_object_id != effect["_source_logical_object_id"]:
        return None
    return source


def _sacrifice_intents(effect: Mapping[str, Any], query: SemanticChoiceQuery):
    actor = effect["_choice_actor"]
    source = _original_battlefield_source(effect, query)
    if source is None or source.controller != actor:
        return ()
    return (
        MoveObjectsSimultaneouslyIntent(
            actor=actor,
            object_refs=(source.ref,),
            expected_zones=("battlefield",),
            destination="graveyard",
            reason=effect["_stack_label"],
            transition_kind=ZoneTransitionKind.SACRIFICE,
            controlled_only=True,
        ),
    )


def prepare(effect: Mapping[str, Any], context: SemanticChoiceContext) -> SemanticChoicePreparation:
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("Energy maintenance requires the resolving controller")
    amount = _validated(effect, actor, context.query)
    if effect["_source_logical_object_id"] != context.source_logical_object_id:
        raise SemanticChoiceError("Energy maintenance lost its trigger incarnation")
    source = _original_battlefield_source(effect, context.query)
    if source is None or source.controller != actor:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(reason="The source is no longer controlled on the battlefield."),
        )
    balance = context.query.player_counter(actor, "energy")
    if balance < amount:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            preparation_intents=_sacrifice_intents(effect, context.query),
            auto_continue=AutoContinue(reason="Insufficient energy to maintain the source; sacrificing."),
        )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=f"Pay {amount} energy to keep this enchantment, or decline to sacrifice it.",
            choice=ScalarChoice("choice", ("pay", "decline")),
            public_context=FrozenMap(
                {"stack": context.stack_ref, "source": source.ref, "energy_cost": amount}
            ),
        ),
        continuation_effect=FrozenMap(effect),
    )


def complete(
    continuation: SemanticChoiceContinuation,
    response: Mapping[str, Any],
    query: SemanticChoiceQuery,
) -> SemanticChoiceCompletion:
    effect = continuation.effect
    actor = continuation.semantic_frame.controller
    amount = _validated(effect, actor, query)
    choice = response.get("choice")
    if choice not in ("pay", "decline"):
        raise SemanticChoiceError("Choose pay or decline for energy maintenance")
    if choice == "decline":
        return SemanticChoiceCompletion(intents=_sacrifice_intents(effect, query))
    if query.player_counter(actor, "energy") < amount:
        raise SemanticChoiceError("Insufficient energy to pay the maintenance cost")
    return SemanticChoiceCompletion(
        intents=(PayEnergyIntent(actor, actor, amount, effect["_stack_label"]),)
    )


__all__ = [
    "ENERGY_SOURCE_MAINTENANCE_CAPABILITY",
    "ENERGY_SOURCE_MAINTENANCE_MECHANIC",
    "ENERGY_SOURCE_MAINTENANCE_SCHEMA_VERSION",
    "ENERGY_SOURCE_MAINTENANCE_TEMPLATE",
    "bind",
    "complete",
    "instruction",
    "is_energy_source_maintenance",
    "prepare",
    "requirements",
]
