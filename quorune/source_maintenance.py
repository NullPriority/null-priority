from __future__ import annotations

"""Closed source defaults around a fixed resolution payment."""

from dataclasses import dataclass
from typing import Any, Mapping

from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .fixed_effect_payment import (
    ENTRY_PERMANENT_TAP_PAYMENT_VERSION, FIXED_EFFECT_PAYMENT_CAPABILITY,
    MANDATORY_CREATURE_SOURCE_FALLBACK_CAPABILITY,
    MANDATORY_CREATURE_SOURCE_FALLBACK_PAYMENT_VERSION, RETURN_PAYMENT_KIND, FixedEffectPaymentSpec,
    mandatory_sacrifice_predicate,
)
from .replacement.immutable import FrozenMap
from .rules.effect_shape_walkers import nested_effects
from .rules.hybrid_resolution_payment import HYBRID_RESOLUTION_PAYMENT_KIND


SOURCE_MAINTENANCE_CAPABILITY = "trigger.source.fixed_maintenance"
SOURCE_MAINTENANCE_MECHANIC = "fixed-source-maintenance"
SOURCE_TAP_LIFE_DECLINE_CAPABILITY = "effect.choice.source_tap_fixed_life_decline"
_MAINTENANCE_FIELDS = {"op", "schema_version", "player", "source", "payment"}


@dataclass(frozen=True, slots=True)
class SourceMaintenanceSpec:
    payment: FixedEffectPaymentSpec | None = None
    schema_version: int = 3
    decline: str = "sacrifice"

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 3:
            raise ValueError("Source maintenance requires version 3")
        if self.payment is not None and not isinstance(self.payment, FixedEffectPaymentSpec):
            raise ValueError("Source maintenance requires a fixed typed payment")
        if self.payment is not None and self.payment.kind == HYBRID_RESOLUTION_PAYMENT_KIND:
            raise ValueError("Source maintenance has no hybrid payment authority")
        if self.payment is not None and self.payment.kind == RETURN_PAYMENT_KIND:
            raise ValueError("Source maintenance has no permanent return authority")
        if self.payment is not None and self.payment.mandatory and (
            self.payment.schema_version != MANDATORY_CREATURE_SOURCE_FALLBACK_PAYMENT_VERSION
            or self.decline != "sacrifice"
        ):
            raise ValueError("Only the required creature sacrifice has a source maintenance fallback")
        if type(self.decline) is not str or self.decline not in {"sacrifice", "tap"}:
            raise ValueError("Source maintenance has an unknown decline result")
        if self.decline == "tap" and (
            self.payment is None or self.payment.kind != "life" or self.payment.amount < 1
        ):
            raise ValueError("The default self-tap requires one positive fixed life price")

    @classmethod
    def creature_sacrifice_with_source_fallback(cls):
        return cls(FixedEffectPaymentSpec(
            "sacrifice", predicate=mandatory_sacrifice_predicate("$controller", "creature"),
            schema_version=MANDATORY_CREATURE_SOURCE_FALLBACK_PAYMENT_VERSION,
        ))

    def effect(self) -> dict[str, Any]:
        return {
            "op": "offer_optional_mana_payment", "schema_version": 3,
            "player": "$controller", "source": "$source.zone_object",
            "payment": self.payment.to_dict() if self.payment else None,
            **({"decline": "tap"} if self.decline == "tap" else {}),
        }

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any]) -> "SourceMaintenanceSpec":
        if not isinstance(effect, Mapping) or set(effect) not in (_MAINTENANCE_FIELDS, _MAINTENANCE_FIELDS | {"decline"}):
            raise ValueError("Source maintenance effect fields are malformed")
        if "decline" in effect and effect["decline"] != "tap":
            raise ValueError("Only a default self-tap adds an explicit decline field")
        if effect.get("op") != "offer_optional_mana_payment":
            raise ValueError("Source maintenance requires the registered payment operation")
        if type(effect['player']) is not str or not effect['player'] or (
            effect['source'] is not None and (type(effect['source']) is not str or not effect['source'])
        ):
            raise ValueError("Source maintenance requires a player and source reference")
        payment = effect["payment"]
        return cls(
            payment=FixedEffectPaymentSpec.from_dict(
                payment, allow_source_fallback=True, allow_entry_permanent_tap=True,
            ) if payment is not None else None,
            schema_version=effect["schema_version"],
            decline=effect.get("decline", "sacrifice"),
        )

    @property
    def capabilities(self) -> tuple[str, ...]:
        return tuple(sorted({
            SOURCE_MAINTENANCE_CAPABILITY, FIXED_EFFECT_PAYMENT_CAPABILITY,
            *(("permanent.tap.effect", SOURCE_TAP_LIFE_DECLINE_CAPABILITY)
              if self.decline == "tap" else ("zone.change.destination_replacement",)),
            *(self.payment.capabilities if self.payment else ()),
        }))


def source_maintenance_node_capabilities(
    effect: Mapping[str, Any],
    *,
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: set[str],
) -> tuple[str, ...]:
    """Bind only source maintenance for the controller and its source incarnation."""
    if target_schema is not None or SOURCE_MAINTENANCE_MECHANIC not in mechanic_ids:
        return ()
    try:
        spec = SourceMaintenanceSpec.from_effect(effect)
    except (KeyError, TypeError, ValueError):
        return ()
    if effect["player"] != "$controller" or effect["source"] != "$source.zone_object":
        return ()
    payment = spec.payment
    if payment is not None and (
        payment.kind in {"discard", "exile", "mana_discard"} and payment.predicate.owner != "$controller"
        or payment.kind in {"sacrifice", "tap"} and payment.predicate.controller != "$controller"
        or payment.kind in {"remove_source_counter", "source_sacrifice"} and payment.source_ref != "$source.zone_object"
    ):
        return ()
    return spec.capabilities


def controller_upkeep_condition():
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "upkeep"},
    ]}


def _uses_mandatory_creature_source_fallback(effect):
    payment = effect.get("payment")
    return (effect.get("op") == "offer_optional_mana_payment" and isinstance(payment, Mapping)
            and payment.get("schema_version") == MANDATORY_CREATURE_SOURCE_FALLBACK_PAYMENT_VERSION)


def mandatory_creature_source_fallback_program_dependencies(program):
    if (MANDATORY_CREATURE_SOURCE_FALLBACK_CAPABILITY not in program.capability_dependencies
            and not any(_uses_mandatory_creature_source_fallback(effect)
                        for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    spec = SourceMaintenanceSpec.creature_sacrifice_with_source_fallback()
    if (len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(spec.effect())
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_upkeep_condition())):
        raise ValueError("Required creature sacrifice needs its original controller upkeep and exact source fallback")
    return spec.capabilities


def uses_entry_permanent_tap_payment(effect: Mapping[str, Any]) -> bool:
    """Recognize the dedicated payment before generic wrapper interpretation."""
    payment = effect.get("payment")
    return (effect.get("op") == "offer_optional_mana_payment" and isinstance(payment, Mapping)
            and payment.get("schema_version") == ENTRY_PERMANENT_TAP_PAYMENT_VERSION)


def entry_permanent_tap_runtime_dependencies(program, effect) -> tuple[str, ...]:
    required = source_maintenance_node_capabilities(
        effect, target_schema=program.target_schema, mechanic_ids=set(program.coverage),
    )
    if (not required or tuple(program.effects) != (effect,) or program.event != "permanent.enter.self"
            or program.active_zone != "battlefield" or program.event_condition is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The entry tap payment requires the exact original self-entry sacrifice trigger")
    return required
