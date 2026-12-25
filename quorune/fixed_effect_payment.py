from __future__ import annotations

"""Closed resolution-time costs for the existing payment owner."""

from dataclasses import dataclass

from .native_rules import native
FixedEffectPaymentContracts = native.FixedEffectPaymentContracts
FixedEffectPaymentModel = native.FixedEffectPaymentModel
from typing import Any, Mapping

from .object_predicate import ObjectQuerySpec, object_query_capabilities
from .creature_subtypes import canonical_creature_subtype
from .counter_names import normalized_counter_name
from .replacement.immutable import FrozenMap, thaw_value
from .rules.blight_model import BLIGHT_CAPABILITY, BLIGHT_PAYMENT_VERSION, blight_creature_predicate
from .rules.controlled_return import CONTROLLED_RETURN_CAPABILITY, ControlledReturn
from .rules.hybrid_resolution_payment import (
    HYBRID_RESOLUTION_PAYMENT_CAPABILITY, HYBRID_RESOLUTION_PAYMENT_KIND,
    HYBRID_RESOLUTION_PAYMENT_VERSION, hybrid_resolution_mana_options,
)
from .rules.mandatory_sacrifice_reanimation import (
    MANDATORY_ARTIFACT_REANIMATION_VERSION, MANDATORY_CREATURE_SACRIFICE_VERSION,
    MANDATORY_REANIMATION_PAYMENT_VERSIONS, MANDATORY_SACRIFICE_REANIMATION_CAPABILITY,
)


FIXED_EFFECT_PAYMENT_MECHANIC = "fixed-optional-mana-payment"
FIXED_EFFECT_PAYMENT_CAPABILITY = "effect.choice.optional_fixed_mana_payment"
MANA_DISCARD_PAYMENT_CAPABILITY = 'effect.choice.optional_mana_discard_payment'
ANOTHER_SACRIFICE_PAYMENT_CAPABILITY = 'cost.sacrifice.another_fixed_resolution'
SOURCE_SACRIFICE_PAYMENT_CAPABILITY = 'cost.sacrifice.fixed_source_resolution'
MANDATORY_DISCARD_PAYMENT_CAPABILITY = "cost.discard.mandatory_fixed_resolution"
MANDATORY_DISCARD_PAYMENT_VERSION = 8
MANDATORY_ARTIFACT_SACRIFICE_CAPABILITY = "cost.sacrifice.mandatory_fixed_artifact_resolution"
MANDATORY_ARTIFACT_SACRIFICE_PAYMENT_VERSION = 16
MANDATORY_CREATURE_SOURCE_FALLBACK_CAPABILITY = "trigger.source.mandatory_creature_sacrifice_fallback"
MANDATORY_CREATURE_SOURCE_FALLBACK_PAYMENT_VERSION = 19
_MANDATORY_SACRIFICES = {
    22: ("creature", "cost.sacrifice.mandatory_non_demon_resolution"),
    MANDATORY_CREATURE_SOURCE_FALLBACK_PAYMENT_VERSION: ("creature", MANDATORY_CREATURE_SOURCE_FALLBACK_CAPABILITY),
    MANDATORY_ARTIFACT_SACRIFICE_PAYMENT_VERSION: ("artifact", MANDATORY_ARTIFACT_SACRIFICE_CAPABILITY),
    MANDATORY_ARTIFACT_REANIMATION_VERSION: ("artifact", MANDATORY_ARTIFACT_SACRIFICE_CAPABILITY),
    MANDATORY_CREATURE_SACRIFICE_VERSION: ("creature", MANDATORY_SACRIFICE_REANIMATION_CAPABILITY),
}
EQUIPPED_DEATH_LIFE_PRICE_VERSION = 14
OPPONENT_SOURCE_POWER_MANA_PRICE_VERSION = 15
RETURN_PAYMENT_KIND = "return_owner_hand"
RETURN_PAYMENT_VERSION = 11
ENTRY_PERMANENT_TAP_PAYMENT_VERSION = 20
ENTRY_PERMANENT_TAP_PAYMENT_CAPABILITY = "cost.tap.any_permanent_source_entry"
_MANA_KEYS = frozenset({"GENERIC", "W", "U", "B", "R", "G", "C"})


def creature_or_vehicle_sacrifice_predicate(controller: str) -> ObjectQuerySpec:
    return FixedEffectPaymentModel.creature_or_vehicle(controller)


@dataclass(frozen=True, slots=True)
class FixedEffectPaymentSpec:
    kind: str
    amount: int = 1
    requirements: FrozenMap | None = None
    predicate: ObjectQuerySpec | None = None
    schema_version: int = 2
    counter_name: str | None = None
    source_ref: str | None = None
    hybrid_symbols: tuple[str, ...] = ()

    @property
    def mandatory(self) -> bool:
        return FixedEffectPaymentModel.mandatory(self)

    @property
    def mandatory_sacrifice_type(self):
        return FixedEffectPaymentModel.mandatory_type(self)

    def __post_init__(self) -> None:
        FixedEffectPaymentModel.validate(self)

    def to_dict(self) -> dict[str, Any]:
        return FixedEffectPaymentModel.encode(self)

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any], *, allow_mandatory: bool = False,
        allow_source_fallback: bool = False,
        allow_entry_permanent_tap: bool = False,
    ) -> FixedEffectPaymentSpec:
        return cls(**FixedEffectPaymentModel.unpack(
            value, allow_mandatory, allow_source_fallback, allow_entry_permanent_tap,
        ))

    @property
    def hybrid_mana_options(self):
        return hybrid_resolution_mana_options(self.requirements, self.hybrid_symbols)

    @property
    def capabilities(self) -> tuple[str, ...]:
        return FixedEffectPaymentModel.capabilities(self)



EQUIPPED_DEATH_LIFE_DRAW_FIELD = "equipped_death_life_draw"
_EQUIPPED_CREATURE_DEATH = {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}
_EQUIPPED_DEATH_LIFE_DRAW_DEPENDENCIES = (
    FIXED_EFFECT_PAYMENT_CAPABILITY,
    "attachment.reference.current_or_lki",
    "casting.additional_cost.fixed_life_payment",
    "trigger.event.normalized_zone_change",
    "zone.draw.library_to_hand",
)


def equipped_death_life_draw_effect():
    return FixedEffectPaymentContracts.equipped_effect()


def equipped_death_life_draw_dependencies(effect):
    return FixedEffectPaymentContracts.equipped_dependencies(effect)


def equipped_death_life_draw_program_dependencies(program):
    return FixedEffectPaymentContracts.equipped_program(program)


def bind_equipped_death_life_draw(item, raw):
    return FixedEffectPaymentContracts.bind_equipped(item, raw)



MANDATORY_SOURCE_COUNTER_FOLLOWUP_VERSION = 16
MANDATORY_SOURCE_COUNTER_FOLLOWUP_MECHANIC = "mandatory-source-counter-followup"


def uses_mandatory_source_counter_followup(value: Any) -> bool:
    return FixedEffectPaymentContracts.marks_counter(value)


def mandatory_source_counter_followup_parts(value, *, resolved: bool = False):
    return FixedEffectPaymentContracts.counter_parts(value, resolved)


def mandatory_sacrifice_predicate(controller, permanent_type):
    return FixedEffectPaymentModel.sacrifice_predicate(controller, permanent_type)


def mandatory_artifact_sacrifice_predicate(controller):
    return FixedEffectPaymentModel.sacrifice_predicate(controller, "artifact")


def mandatory_artifact_sacrifice_result_parts(value, *, resolved=False):
    return FixedEffectPaymentContracts.artifact_parts(value, resolved)


def fixed_payment_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    return FixedEffectPaymentContracts.payload_dependencies(value)
