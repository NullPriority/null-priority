from __future__ import annotations

"""Closed scalar producers consumed by the existing result-amount boundary."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping

from .query_effect_amount_model import PublicQueryAmountError
from .public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
from .multikicker_model import FixedManaMultikickerSpec
from .public_history_query_model import (
    TOKEN_CREATION_FACT, PublicHistoryQuerySpec,
)
from .upkeep_hand_difference_model import UpkeepHandDifferenceSpec,UPKEEP_HAND_DIFFERENCE_CAPABILITY

SCALAR_AMOUNT_KIND = "scalar_effect_amount"
SCALAR_AMOUNT_CAPABILITY = "quantity_expression.scalar_effect_amount"
SCALAR_AMOUNT_MECHANIC = "scalar-effect-amount"
GRAVEYARD_TARGET_MANA_VALUE_CAPABILITY = "quantity_expression.graveyard_target_mana_value"
TARGET_CREATURE_POWER_CAPABILITY = "quantity_expression.target_creature_power"
TARGET_CREATURE_POWER_VERSION = 16
SCALAR_REFERENCE_CONTEXT = "scalar_reference_snapshots"
TARGET_HAND_COUNT_MECHANIC='target-player-hand-count-amount'
TARGET_HAND_COUNT_CAPABILITY='quantity_expression.target_player_hand_count'
TARGET_HAND_EXCESS_VERSION = 22
PAID_SACRIFICE_STAT_MECHANIC = 'paid-sacrifice-creature-stat'
PAID_SACRIFICE_STAT_CAPABILITY = 'quantity_expression.paid_sacrifice_creature_stat'
PAID_SACRIFICE_STAT_CONTEXT = 'paid_sacrifice_creature_stats'
PAID_SACRIFICE_MANA_VALUE_MECHANIC = 'paid-sacrifice-mana-value'
PAID_SACRIFICE_MANA_VALUE_CAPABILITY = 'quantity_expression.paid_sacrifice_mana_value'
PAID_SACRIFICE_MANA_VALUE_CONTEXT = 'paid_sacrifice_mana_value'
PAID_REVEALED_CREATURE_CAPABILITY = "quantity_expression.paid_revealed_creature"
PAID_REVEALED_CREATURE_CONTEXT = "paid_revealed_creature"
PAID_REVEALED_CREATURE_VERSION = 17
SOURCE_COUNTER_KIND_COUNT_VERSION = 18
SOURCE_COUNTER_KIND_COUNT_CAPABILITY = "quantity_expression.source_counter_kind_count"
SOURCE_MUTATION_COUNT_VERSION = 19
SOURCE_MUTATION_COUNT_CAPABILITY = "quantity_expression.source_mutation_count"
PAID_ACTIVATION_DAMAGE_MANA_VALUE_VERSION = 20
PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY = "quantity_expression.paid_activation_damage_mana_value"
SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION = 21
SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY = "quantity_expression.sacrificed_source_counter_total"


class ScalarAmountOrigin(StrEnum):
    PAID_ACTIVATION_CREATURE = 'paid_activation_creature_stat'
    PAID_ACTIVATION_DAMAGE_MANA_VALUE = "paid_activation_damage_mana_value"
    PAID_SACRIFICE_CREATURE = 'paid_sacrifice_creature_stat'
    PAID_SACRIFICE_MANA_VALUE = 'paid_sacrifice_mana_value'
    PAID_REVEALED_CREATURE = "paid_revealed_creature_characteristic"
    REFLEXIVE_PAID_CREATURE = 'reflexive_paid_creature_stat'
    CAST_SPELL_MANA_VALUE = 'committed_cast_spell_mana_value'
    CAST_MANA_COLOR_COUNT = 'cast_mana_color_count'
    MULTIKICKER_COUNT = 'multikicker_count'
    TARGET_HAND_COUNT='target_player_hand_count'
    TARGET_HAND_EXCESS = "target_opponent_hand_excess"
    UPKEEP_HAND_DIFFERENCE='upkeep_participant_hand_difference'
    PUBLIC_AGGREGATE = 'public_characteristic_aggregate'
    SOURCE = "source_characteristic"
    TARGET = "target_characteristic"
    TARGET_CREATURE_POWER = "target_creature_power"
    TARGET_GRAVEYARD_MANA_VALUE = "target_graveyard_mana_value"
    EVENT_OBJECT = "event_object_characteristic"
    EVENT_AMOUNT = "committed_event_amount"
    HISTORY = "public_turn_history"
    HISTORY_COUNT = "public_turn_history_count"
    CONTROLLER_COMMANDER_CAST_COUNT = "controller_commander_cast_count"
    CONTROLLER_SPEED = "controller_speed"
    CAST_SPELL_X_VALUE = "committed_cast_spell_x_value"


CHARACTERISTICS = frozenset({"power", "toughness", "mana_value"})
from .other_spell_history_model import OTHER_CAST_MANA_VALUE_CAPABILITY, OTHER_CAST_MANA_VALUE_FACT
from .native_rules import native


CONTROLLER_DAMAGE_RECEIVED_FACT = "damage_received"
CONTROLLER_EXCESS_DRAWS_FACT = "cards_drawn_after_first"
HISTORY_FACTS = frozenset({
    CONTROLLER_DAMAGE_RECEIVED_FACT, CONTROLLER_EXCESS_DRAWS_FACT, OTHER_CAST_MANA_VALUE_FACT,
    "life_gained", "life_lost", "spells_cast", "cards_drawn",
    "permanents_sacrificed", "creatures_died", "creatures_entered",
    "cards_discarded", TOKEN_CREATION_FACT,
})


_descriptor = native.ScalarAmountDescriptor


@dataclass(frozen=True, slots=True)
class ScalarEffectAmountSpec:
    origin: ScalarAmountOrigin
    characteristic: str | None = None
    history_fact: str | None = None
    coefficient: int = 1
    binding_id: str | None = None
    schema_version: int = 1
    counter_name: str | None = None
    aggregate: PublicCharacteristicAggregateSpec | None = None
    multikicker: FixedManaMultikickerSpec | None = None
    target_group: str | None = None
    history_count: PublicHistoryQuerySpec | None = None
    double_for_subtype: str | None = None
    hand_difference: UpkeepHandDifferenceSpec | None = None
    offset: int | None = None

    def __post_init__(self):
        _descriptor.validate(self, HISTORY_FACTS)

    @property
    def producer_identity(self) -> dict[str, Any]:
        return _descriptor.producer_identity(self)

    @property
    def history_count_capabilities(self) -> tuple[str, ...]:
        return _descriptor.history_count_capabilities(self)

    @property
    def referenced_quantity_capabilities(self) -> tuple[str, ...]:
        return _descriptor.referenced_quantity_capabilities(self)

    def to_dict(self) -> dict[str, Any]:
        return _descriptor.to_dict(self)

    @property
    def reads_source_counters(self) -> bool:
        return _descriptor.reads_source_counters(self)

    @property
    def reads_source_mutation_count(self) -> bool:
        return _descriptor.reads_source_mutation_count(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ScalarEffectAmountSpec":
        return _descriptor.from_dict(cls, value)


def scalar_amount_specs(value: Any) -> tuple[ScalarEffectAmountSpec, ...]:
    return _descriptor.scalar_amount_specs(value, ScalarEffectAmountSpec)


@dataclass(frozen=True, slots=True)
class PaidCreatureStatSnapshot:
    logical_object_id: str
    power: int
    toughness: int
    schema_version: int = 1

    def __post_init__(self):
        _descriptor.validate_snapshot(self, "stats")

    def to_dict(self):
        return _descriptor.snapshot_to_dict(self, "stats")

    @classmethod
    def from_dict(cls, value):
        return _descriptor.snapshot_from_dict(cls, value, "stats", cls is PaidCreatureStatSnapshot)


@dataclass(frozen=True, slots=True)
class PaidSacrificeManaValueSnapshot:
    logical_object_id: str
    mana_value: int
    schema_version: int = 1

    def __post_init__(self):
        _descriptor.validate_snapshot(self, "mana")

    def to_dict(self):
        return _descriptor.snapshot_to_dict(self, "mana")

    @classmethod
    def from_dict(cls, value):
        return _descriptor.snapshot_from_dict(cls, value, "mana", cls is PaidSacrificeManaValueSnapshot)


@dataclass(frozen=True, slots=True)
class PaidRevealedCreatureSnapshot:
    stack_ref: str
    logical_object_id: str
    mana_value: int
    power: int | None
    schema_version: int = 1

    def __post_init__(self):
        _descriptor.validate_snapshot(self, "reveal")

    def to_dict(self):
        return _descriptor.snapshot_to_dict(self, "reveal")

    @classmethod
    def from_dict(cls, value):
        return _descriptor.snapshot_from_dict(cls, value, "reveal", False)


def direct_player_amount_target_is_closed(schema):
    return _descriptor.direct_player_amount_target_is_closed(schema)


def scope_scalar_amount_bindings(value: Any, source_scope: str) -> Any:
    return _descriptor.scope_scalar_amount_bindings(value, source_scope)
