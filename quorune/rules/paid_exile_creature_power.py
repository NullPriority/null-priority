from __future__ import annotations

"""Sealed graveyard-exile creature power receipt for Corpse Explosion."""

from collections.abc import Mapping
from typing import Any

from ..object_predicate import ObjectQuerySpec
from ..object_query import exact_numeric_characteristic
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import PaidCreatureStatSnapshot


PAID_EXILE_POWER_CONTEXT = "paid_exile_creature_stats"
PAID_EXILE_POWER_FIELD = "paid_exile_creature_power"
PAID_EXILE_POWER_TEMPLATE = "damage-paid-exile-power-each-creature-planeswalker-v1"
_REQUIRED_CAPABILITIES = (
    "damage.amount.positive",
    "damage.batch.fixed_set",
    "damage.result.multitype_permanent",
    "damage.source.stack_current_or_lki",
)


def corpse_explosion_effect() -> dict[str, Any]:
    return {
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": {"kind": PAID_EXILE_POWER_FIELD, "schema_version": 1},
        "groups": [
            {
                "kind": "permanents",
                "controller_relation": "any",
                "target_controller": None,
                "query": ObjectQuerySpec(
                    zones=("battlefield",),
                    types_any=("creature", "planeswalker"),
                ).to_dict(),
            }
        ],
    }


def is_paid_exile_power_damage(effect: Any) -> bool:
    if not isinstance(effect, Mapping) or effect.get("op") != "damage_fixed_set":
        return False
    amount = effect.get("amount")
    return isinstance(amount, Mapping) and amount.get("kind") == PAID_EXILE_POWER_FIELD


def paid_exile_power_damage_capabilities(
    effect: Mapping[str, Any],
    target_schema: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    if (
        not is_paid_exile_power_damage(effect)
        or target_schema is not None
        or FrozenMap(effect) != FrozenMap(corpse_explosion_effect())
        or type(effect["amount"].get("schema_version")) is not int
    ):
        return ()
    return _REQUIRED_CAPABILITIES


def is_closed_paid_exile_power_spell(program):
    """The damage receipt is meaningful only for the exact additional exile price."""
    if len(program.effects) != 1 or not is_paid_exile_power_damage(program.effects[0]):
        return False
    from ..additional_cost_vocabulary import EXILE_ONE_FROM_GRAVEYARD_COST
    from .casting_additional_costs import FixedZoneChangeAdditionalCost

    required = paid_exile_power_damage_capabilities(program.effects[0], program.target_schema)
    price = FixedZoneChangeAdditionalCost(
        EXILE_ONE_FROM_GRAVEYARD_COST, "exile_cards",
        ObjectQuerySpec(zones=("graveyard",), owner="$actor", known_to_actor=True, types_all=("creature",)),
    )
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers or program.event_condition is not None
            or FrozenMap(program.cost_schema or {}) != FrozenMap({"additional_costs": [price.to_descriptor()]})):
        return False
    return {*required, "casting.additional_cost.zone_change.fixed_exile"} <= set(program.capability_dependencies)


def capture_paid_exile_creature_stats(
    paid: Any,
    effective_data: Mapping[str, Any],
    previous: PaidCreatureStatSnapshot | None,
) -> PaidCreatureStatSnapshot:
    if previous is not None:
        raise ValueError("Paid exile power requires exactly one exiled creature card")
    return PaidCreatureStatSnapshot(
        paid.logical_object_id,
        exact_numeric_characteristic(paid, effective_data, "power"),
        exact_numeric_characteristic(paid, effective_data, "toughness"),
    )


def bind_paid_exile_power_damage(
    state: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    if not is_paid_exile_power_damage(effect):
        return effect
    if not paid_exile_power_damage_capabilities(effect, None):
        raise ValueError("Paid exile power damage requires its exact closed effect payload")
    context = getattr(item, "context", None)
    raw = context.get(PAID_EXILE_POWER_CONTEXT) if isinstance(context, Mapping) else None
    if not isinstance(raw, Mapping):
        raise ValueError("Paid exile power damage is missing the exiled creature snapshot")
    snapshot = PaidCreatureStatSnapshot.from_dict(raw)
    if snapshot.power is None:
        raise ValueError("The exiled creature card has no defined power")
    if snapshot.power <= 0:
        return None
    return {**effect, "amount": snapshot.power}
