from __future__ import annotations

"""Original-source Equipment quantity for a controller-upkeep token result."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..native_rules import native
from ..query_effect_amount_model import (
    PUBLIC_QUERY_AMOUNT_KIND, SOURCE_EQUIPMENT_COUNT_CAPABILITY, SOURCE_EQUIPMENT_COUNT_QUANTITY,
    PublicQueryAmountSpec,
)
from ..replacement.immutable import FrozenMap
from .cumulative_object_upkeep import CONTROLLER_UPKEEP


SOURCE_EQUIPMENT_CONTEXT = "source_equipment_quantity"


def source_equipment_token_program_is_closed(program) -> bool:
    is_upkeep = (
        (program.event, program.active_zone) == ("step.begin", "battlefield")
        and FrozenMap(program.event_condition or {}) == FrozenMap(CONTROLLER_UPKEEP)
    )
    is_self_attack = (
        (program.event, program.active_zone) == ("creature.attacks", "battlefield")
        and FrozenMap(program.event_condition or {}) == FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
    )
    if (
        not (is_upkeep or is_self_attack)
        or program.target_schema is not None or program.cost_schema is not None
        or program.handlers or program.trigger_limit is not None or len(program.effects) != 1
    ):
        return False
    effect, = program.effects
    amount = effect.get("quantity")
    return (
        effect.get("op") == "create_token"
        and effect.get("controller") == "$controller"
        and isinstance(amount, Mapping) and amount.get("kind") == PUBLIC_QUERY_AMOUNT_KIND
        and PublicQueryAmountSpec.from_dict(amount).quantity == SOURCE_EQUIPMENT_COUNT_QUANTITY
    )


def _identity(source) -> ContinuousObjectIdentity:
    return ContinuousObjectIdentity(source.object_id, source.logical_object_id)


def source_equipment_trigger_context(program, source, event):
    if SOURCE_EQUIPMENT_COUNT_CAPABILITY not in program.capability_dependencies:
        return {}
    if event not in {"step.begin", "creature.attacks"} or not source_equipment_token_program_is_closed(program):
        raise ValueError("Source Equipment counts require their original upkeep or self-attack trigger")
    return {SOURCE_EQUIPMENT_CONTEXT: {"source": _identity(source).to_dict(), "last_known": None}}


def _binding(context):
    value = context.get(SOURCE_EQUIPMENT_CONTEXT)
    if not isinstance(value, Mapping) or set(value) != {"source", "last_known"}:
        raise ValueError("Source Equipment count requires its recorded source identity")
    identity = ContinuousObjectIdentity.from_dict(value["source"])
    if context.get("source_logical_object_id") != identity.logical_object_id:
        raise ValueError("Source Equipment count has a different source incarnation")
    count = value["last_known"]
    if count is not None and (type(count) is not int or count < 0):
        raise ValueError("Last known Equipment count must be a nonnegative integer")
    return identity, count


def source_equipment_departure_context(host, context, departing):
    identity, _ = _binding(context)
    source = departing.get(identity.object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or _identity(source) != identity):
        return None
    return {**context, SOURCE_EQUIPMENT_CONTEXT: {
        "source": identity.to_dict(), "last_known": native.native_source_equipment_count(host, source),
    }}


def resolve_source_equipment_count(host, item, controller):
    if item.kind != "triggered_ability" or item.context.get("event") not in {"step.begin", "creature.attacks"} or controller != item.controller:
        raise ValueError("Source Equipment count requires its locked trigger controller")
    identity, last_known = _binding(item.context)
    if item.source_object_id != identity.object_id:
        raise ValueError("Source Equipment count lost its original trigger source")
    source = host.state.cards.get(identity.object_id)
    if (source is not None and source.zone == "battlefield" and not source.phased_out
            and _identity(source) == identity):
        return native.native_source_equipment_count(host, source)
    if last_known is None:
        raise ValueError("Source Equipment count requires its departure snapshot")
    return last_known
