from __future__ import annotations

"""Immutable static activation-cost predicates and ordered mana prices."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .characteristic_fragments import (
    CharacteristicQuantityReduction, CharacteristicQuantityScope, CharacteristicQuantitySpec,
    characteristic_quantity_capabilities,
)
from .continuous_conditions import (
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact,
)
from .object_predicate import ObjectQuerySpec, object_query_capabilities
from .public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
from .target_cost_subject import TargetCostSubjectSpec
from .power_up_model import (
    MANA_KEYS, apply_ordinary_mana_reduction, reduce_power_up_requirements,
    stock_frozen_mana_reads, stock_mana_fields,
)
from .native_rules import native as _native
from .replacement.immutable import FrozenMap, thaw_value
from .activation_target_values import TargetActivationReduction, TARGET_ACTIVATION_VALUE_CAPABILITY


ACTIVATION_GENERIC_COST_CAPABILITY = 'activation.mana_cost.static_generic'
ACTIVATION_GENERIC_COST_HANDLER = 'modification.activation-cost.fixed-generic.v1'
ACTIVATION_GENERIC_COST_EVENT = 'activation.mana_cost.modify'
ABILITY_LOCAL_MANA_REDUCTION_CAPABILITY = 'activation.mana_cost.ability_local_public_count'
ABILITY_LOCAL_PUBLIC_VALUE_CAPABILITY = 'activation.mana_cost.ability_local_public_value'
OPPONENT_CONTROLLED_ACTIVATION_CAPABILITY = 'activation.mana_cost.opponent_controlled_count'


class ActivationManaCostData(Protocol):
    mana: Mapping[str, int]
    announced_x_symbols: int | None
    generic_reduction_per_legendary_creature: int


_prices = _native.ActivationPriceModels


@dataclass(frozen=True, slots=True)
class ConditionalActivationReduction:
    generic: int
    condition: FixedPublicStateConditionSpec

    def __post_init__(self) -> None:
        _prices.validate_modifier(self, "conditional")

    def to_dict(self) -> dict[str, Any]:
        return _prices.serialize_modifier(self, "conditional")

    @classmethod
    def from_dict(cls, value):
        return _prices.read_modifier(cls, value, "conditional")


@dataclass(frozen=True, slots=True)
class OpponentControlledActivationReduction:
    """One opponent individually controls enough current nonbasic lands."""
    generic: int
    minimum: int
    opponent_controlled_query: ObjectQuerySpec = ObjectQuerySpec(
        zones=('battlefield',), types_all=('land',), excluded_supertypes=('basic',))

    def __post_init__(self) -> None:
        _prices.validate_modifier(self, "opponent")

    def to_dict(self) -> dict[str, Any]:
        return _prices.serialize_modifier(self, "opponent")

    @classmethod
    def from_dict(cls, value):
        return _prices.read_modifier(cls, value, "opponent")


@dataclass(frozen=True, slots=True)
class AbilityLocalPublicManaAdjustment:
    """A closed public condition reduces mana, or hand size increases generic."""

    mana: FrozenMap
    direction: str
    condition: FixedPublicStateConditionSpec | None = None
    quantity: CharacteristicQuantitySpec | None = None

    def __post_init__(self) -> None:
        _prices.validate_modifier(self, "public")

    def to_dict(self) -> dict[str, Any]:
        return _prices.serialize_modifier(self, "public")

    @classmethod
    def from_dict(cls, value):
        return _prices.read_modifier(cls, value, "public")


@dataclass(frozen=True, slots=True)
class AbilityLocalRadReduction:
    """Reduce the generic activated price once per rad counter on its actor."""

    def to_dict(self) -> dict[str, Any]:
        return _prices.serialize_modifier(self, "rad")

    @classmethod
    def from_dict(cls, value):
        return _prices.read_modifier(cls, value, "rad")


AbilityLocalManaReduction = (CharacteristicQuantitySpec | ConditionalActivationReduction
    | PublicCharacteristicAggregateSpec | AbilityLocalPublicManaAdjustment | TargetActivationReduction
    | OpponentControlledActivationReduction | AbilityLocalRadReduction)


def validate_ability_local_mana_reduction(quantity: AbilityLocalManaReduction) -> None:
    return _prices.validate_local(quantity)


def ability_local_mana_reduction_from_dict(value: Mapping[str, Any]) -> AbilityLocalManaReduction:
    return _prices.read_local(value)


def ability_local_reduction_origin_is_supported(zones, discard_source, reduction) -> bool:
    return _prices.supports_origin(zones, discard_source, reduction)


def ability_local_mana_reduction_capabilities(reduction: AbilityLocalManaReduction, zone: str) -> tuple[str, ...]:
    return _prices.local_dependencies(reduction, zone)


def base_activation_requirements(
    ability: ActivationManaCostData, *, legendary_creatures: int = 0, announced_x: int = 0,
) -> dict[str, int]:
    return _prices.base_mana(ability, legendary_creatures, announced_x)


OTHER_EQUIPMENT_ACTIVATION_SUBJECT = 'other_equipment'
OTHER_EQUIPMENT_ACTIVATION_PREDICATE = ObjectQuerySpec(zones=('battlefield',), subtypes_all=('equipment',))


@dataclass(frozen=True, slots=True)
class FixedActivationCostModifierSpec:
    generic_adjustment: int
    predicate: ObjectQuerySpec = ObjectQuerySpec()
    subject_relation: str = 'query'
    controller_relation: str = 'any'
    ability_scope: str = 'all'
    minimum_mana: int = 0
    schema_version: int = 1
    target_condition: TargetCostSubjectSpec | None = None
    source_is_provider: bool = False
    multiplier: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        _prices.validate_modifier(self, "fixed")

    def to_dict(self) -> dict[str, Any]:
        return _prices.serialize_modifier(self, "fixed")

    @classmethod
    def from_dict(cls, value):
        return _prices.read_modifier(cls, value, "fixed")


TARGETED_ACTIVATION_COST_HANDLER = 'modification.activation-cost.targeted-generic.v2'
TARGETED_ACTIVATION_COST_CAPABILITY = 'activation.mana_cost.target_dependent_generic'
PUBLIC_QUANTITY_ACTIVATION_COST_HANDLER = 'modification.activation-cost.public-quantity.v3'
PUBLIC_QUANTITY_ACTIVATION_COST_CAPABILITY = 'activation.mana_cost.public_quantity'


@dataclass(frozen=True, slots=True)
class ActivationCostModifierSource:
    component_id: str
    spec: FixedActivationCostModifierSpec
    eligible_refs: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        _prices.validate_modifier(self, "source")

    def applies(self, targets):
        return _prices.applies_to_targets(self, targets)


@dataclass(frozen=True, slots=True)
class ActivationManaReduction:
    mana: FrozenMap
    minimum_mana: int = 0

    def __post_init__(self) -> None:
        _prices.validate_modifier(self, "reduction")


@dataclass(frozen=True, slots=True)
class ActivationCostPrice:
    order: str
    requirements: FrozenMap


_NATIVE_PRICES = getattr(_native, 'stock_ordinary_activation_prices', None)
_FIXED_PRICE_FIELDS = (
    FixedActivationCostModifierSpec.generic_adjustment, FixedActivationCostModifierSpec.minimum_mana,
)
_OWN_PRICE_FIELDS = (ActivationManaReduction.mana, ActivationManaReduction.minimum_mana)


def _stock_price_steps(modifiers, own_reductions) -> bool:
    if type(modifiers) is not tuple or type(own_reductions) is not tuple:
        return False
    if modifiers:
        fields = vars(FixedActivationCostModifierSpec)
        if ('__getattribute__' in fields or '__getattr__' in fields
                or fields.get('generic_adjustment') is not _FIXED_PRICE_FIELDS[0]
                or fields.get('minimum_mana') is not _FIXED_PRICE_FIELDS[1]):
            return False
    if own_reductions:
        fields = vars(ActivationManaReduction)
        if ('__getattribute__' in fields or '__getattr__' in fields
                or fields.get('mana') is not _OWN_PRICE_FIELDS[0]
                or fields.get('minimum_mana') is not _OWN_PRICE_FIELDS[1]):
            return False
        return stock_frozen_mana_reads()
    return True


def activation_cost_prices(
    requirements: Mapping[str, int], modifiers: Sequence[FixedActivationCostModifierSpec], *,
    own_reductions: Sequence[ActivationManaReduction] = (), snow_payment: int = 0,
) -> tuple[ActivationCostPrice, ...]:
    """Return the represented prices in order through the native solver."""
    return _prices.calculate_prices(requirements, modifiers, own_reductions, snow_payment)
