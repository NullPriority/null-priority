from __future__ import annotations

"""Closed scalar producers consumed by the existing result-amount boundary."""

from dataclasses import dataclass
from enum import StrEnum
import re
from typing import Any, Mapping

from .query_effect_amount_model import PublicQueryAmountError
from .counter_names import normalized_counter_name
from .creature_subtypes import canonical_creature_subtype
from .public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
from .multikicker_model import FixedManaMultikickerSpec
from .public_history_query_model import (
    NONTOKEN_CREATURE_ENTRY_QUERY_VERSION, TOKEN_CREATION_FACT, PublicHistoryQuerySpec,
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
    CAST_SPELL_COLOR_COUNT = "committed_cast_spell_color_count"
    CAST_MANA_COLOR_COUNT = 'cast_mana_color_count'
    MULTIKICKER_COUNT = 'multikicker_count'
    TARGET_HAND_COUNT='target_player_hand_count'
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


CHARACTERISTICS = frozenset({"power", "toughness", "mana_value"})
from .other_spell_history_model import OTHER_CAST_MANA_VALUE_CAPABILITY, OTHER_CAST_MANA_VALUE_FACT

CONTROLLER_DAMAGE_RECEIVED_FACT = "damage_received"
CONTROLLER_EXCESS_DRAWS_FACT = "cards_drawn_after_first"
HISTORY_FACTS = frozenset({
    CONTROLLER_DAMAGE_RECEIVED_FACT, CONTROLLER_EXCESS_DRAWS_FACT, OTHER_CAST_MANA_VALUE_FACT, TOKEN_CREATION_FACT,
    "life_gained", "life_lost", "spells_cast", "cards_drawn",
    "permanents_sacrificed", "creatures_died", "creatures_entered",
    "cards_discarded",
})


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
        if type(self.schema_version) is not int or self.schema_version not in range(1, SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION + 1):
            raise PublicQueryAmountError("Unsupported scalar effect amount version")
        paid_damage = self.origin is ScalarAmountOrigin.PAID_ACTIVATION_DAMAGE_MANA_VALUE
        if (self.schema_version == PAID_ACTIVATION_DAMAGE_MANA_VALUE_VERSION) != paid_damage:
            raise PublicQueryAmountError("Paid activation mana-value damage requires its explicit scalar version")
        if paid_damage and (
            type(self.offset) is not int or self.offset != 2
            or self.characteristic != "mana_value" or self.coefficient != 1 or self.binding_id is not None
        ):
            raise PublicQueryAmountError("Paid activation mana-value damage requires exactly two plus its paid value")
        if not paid_damage and self.offset is not None:
            raise PublicQueryAmountError("Existing scalar versions cannot carry a damage offset")
        if (self.schema_version == 13) != (self.origin is ScalarAmountOrigin.PAID_ACTIVATION_CREATURE):
            raise PublicQueryAmountError('Paid activation stats require their explicit scalar version')
        if self.schema_version == 13 and (self.characteristic not in ('power', 'toughness')
                or self.binding_id is not None):
            raise PublicQueryAmountError('Paid activation stats read one sealed power or toughness')
        _validate_graveyard_target_mana_value(self)
        if (self.schema_version == TARGET_CREATURE_POWER_VERSION) != (self.origin is ScalarAmountOrigin.TARGET_CREATURE_POWER):
            raise PublicQueryAmountError("Target creature power requires its explicit scalar version")
        if self.origin is ScalarAmountOrigin.TARGET_CREATURE_POWER and (
            self.characteristic != "power" or self.coefficient != 1 or self.binding_id is not None
        ):
            raise PublicQueryAmountError("Target creature power requires one unscaled current power")
        _validate_reflexive_paid_power(self)
        _validate_upkeep_hand_difference(self)
        _validate_paid_sacrifice_mana_value(self)
        _validate_paid_revealed_creature(self)
        if (self.schema_version == 10) != (self.origin is ScalarAmountOrigin.HISTORY_COUNT):
            raise PublicQueryAmountError("History counts require their explicit scalar version")
        if self.schema_version == 10:
            query = self.history_count
            if not isinstance(query, PublicHistoryQuerySpec):
                raise PublicQueryAmountError("The scalar result requires a typed history count")
            if query.is_opponent_threshold_query:
                if self.coefficient != 1 or self.binding_id is not None:
                    raise PublicQueryAmountError("An opponent threshold must be current and unscaled")
            elif ((query.event not in {"creature_died", "permanent_died"}
                    and query.schema_version != NONTOKEN_CREATURE_ENTRY_QUERY_VERSION)
                    or query.reduction != "count"):
                raise PublicQueryAmountError("The scalar result requires a typed history count")
        elif self.history_count is not None:
            raise PublicQueryAmountError("This scalar origin cannot carry a history count")
        if (self.schema_version == 9) != (self.origin is ScalarAmountOrigin.PAID_SACRIFICE_CREATURE):
            raise PublicQueryAmountError('Paid sacrifice stats require their explicit scalar version')
        if self.schema_version == 9 and (self.characteristic not in ('power', 'toughness') or self.binding_id is not None):
            raise PublicQueryAmountError('Paid sacrifice amounts read a sealed power or toughness')
        if (self.schema_version==8)!=(self.origin is ScalarAmountOrigin.CAST_SPELL_MANA_VALUE):
            raise PublicQueryAmountError('Cast spell mana value requires its explicit scalar version')
        if self.schema_version==8 and self.characteristic!='mana_value':
            raise PublicQueryAmountError('Cast spell scalar reads only its committed mana value')
        if (self.schema_version == 6) != (self.origin is ScalarAmountOrigin.CAST_MANA_COLOR_COUNT):
            raise PublicQueryAmountError('Spent mana colors require their explicit scalar version')
        if (self.schema_version == 5) != (self.origin is ScalarAmountOrigin.MULTIKICKER_COUNT):
            raise PublicQueryAmountError('Multikicker count requires its explicit scalar version')
        if self.schema_version == 5:
            if not isinstance(self.multikicker, FixedManaMultikickerSpec):
                raise PublicQueryAmountError('Multikicker count requires its linked fixed cost instance')
        elif self.multikicker is not None:
            raise PublicQueryAmountError('Other scalar origins cannot carry a Multikicker instance')
        if (self.schema_version in {4,7})!=(self.origin is ScalarAmountOrigin.TARGET_HAND_COUNT):
            raise PublicQueryAmountError('Target hand count requires its explicit scalar version')
        if self.schema_version==7:
            if type(self.target_group) is not str or re.fullmatch(r'target_[0-9]+',self.target_group) is None:
                raise PublicQueryAmountError('Scoped hand count requires one canonical target group')
        elif self.target_group is not None:
            raise PublicQueryAmountError('Legacy scalar amounts cannot carry a target group')
        if (self.schema_version==3)!=(self.origin is ScalarAmountOrigin.PUBLIC_AGGREGATE):
            raise PublicQueryAmountError('Aggregate scalar origin requires its explicit version')
        if self.schema_version==3:
            if not isinstance(self.aggregate,PublicCharacteristicAggregateSpec):
                raise PublicQueryAmountError('Aggregate scalar requires its typed public query')
            from .public_characteristic_aggregate_model import OTHER_CREATURE_MAXIMUM_VERSION
            if self.aggregate.schema_version == OTHER_CREATURE_MAXIMUM_VERSION:
                raise PublicQueryAmountError("Source-excluding maximum requires its dedicated mana output")
            if self.aggregate.schema_version == 3 and (self.coefficient != 1 or self.binding_id is not None):
                raise PublicQueryAmountError("Other permanent mana value requires an unscaled resolution amount")
        elif self.aggregate is not None:
            raise PublicQueryAmountError('Legacy scalar amounts cannot carry an aggregate')
        counter_origin = self.schema_version == 2
        if counter_origin:
            if self.origin is not ScalarAmountOrigin.SOURCE or self.characteristic is not None or self.history_fact is not None:
                raise PublicQueryAmountError("Counter scalar requires only its source origin")
            if type(self.counter_name) is not str or normalized_counter_name(self.counter_name) != self.counter_name:
                raise PublicQueryAmountError("Counter scalar requires a canonical counter name")
        elif self.counter_name is not None:
            raise PublicQueryAmountError("Legacy scalar amounts do not carry counters")
        if self.schema_version in {SOURCE_COUNTER_KIND_COUNT_VERSION, SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION}:
            if (self.origin is not ScalarAmountOrigin.SOURCE or self.characteristic is not None
                    or type(self.coefficient) is not int or self.coefficient != 1 or self.binding_id is not None):
                raise PublicQueryAmountError("Counter quantities require an unscaled source count")
            counter_origin = True
        if self.reads_source_mutation_count:
            _validate_source_mutation_count(self)
            counter_origin = True
        if not isinstance(self.origin, ScalarAmountOrigin):
            raise PublicQueryAmountError("Scalar amount requires a typed origin")
        if type(self.coefficient) is not int or self.coefficient not in {-2, -1, 1, 2}:
            raise PublicQueryAmountError("Scalar result coefficient is outside the closed vocabulary")
        if self.binding_id is not None and (type(self.binding_id) is not str or not self.binding_id):
            raise PublicQueryAmountError("Scalar declaration identity must be nonempty")
        if self.origin is ScalarAmountOrigin.CAST_SPELL_COLOR_COUNT and (
            self.schema_version != 1 or self.coefficient != 1 or self.binding_id is not None
        ):
            raise PublicQueryAmountError("Cast colors require the unscaled original cast")
        characteristic_origin = self.origin in {
            ScalarAmountOrigin.SOURCE, ScalarAmountOrigin.TARGET, ScalarAmountOrigin.EVENT_OBJECT,
            ScalarAmountOrigin.CAST_SPELL_MANA_VALUE, ScalarAmountOrigin.PAID_SACRIFICE_CREATURE,
            ScalarAmountOrigin.REFLEXIVE_PAID_CREATURE,
            ScalarAmountOrigin.PAID_ACTIVATION_CREATURE,
            ScalarAmountOrigin.PAID_ACTIVATION_DAMAGE_MANA_VALUE,
            ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE,
            ScalarAmountOrigin.PAID_REVEALED_CREATURE,
            ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE, ScalarAmountOrigin.TARGET_CREATURE_POWER,
        }
        if not counter_origin and characteristic_origin != (type(self.characteristic) is str and self.characteristic in CHARACTERISTICS):
            raise PublicQueryAmountError("Scalar characteristic does not match its origin")
        if (not characteristic_origin or counter_origin) and self.characteristic is not None:
            raise PublicQueryAmountError("This scalar origin has no characteristic")
        if self.origin is ScalarAmountOrigin.HISTORY:
            if type(self.history_fact) is not str or self.history_fact not in HISTORY_FACTS:
                raise PublicQueryAmountError("Scalar history fact is unsupported")
        elif self.history_fact is not None:
            raise PublicQueryAmountError("Only history amounts carry a history fact")

    @property
    def producer_identity(self) -> dict[str, Any]:
        return {"origin": self.origin.value, "characteristic": self.characteristic,
                "history_fact": self.history_fact, **({"counter_name":self.counter_name} if self.schema_version==2 else {}),
                **({'aggregate':self.aggregate.to_dict()} if self.schema_version==3 else {}),
                **({'multikicker':self.multikicker.to_dict()} if self.schema_version==5 else {}),
                **({'target_group':self.target_group} if self.schema_version==7 else {}),
                **({"history_count": self.history_count.to_dict()} if self.history_count is not None else {}),
                **({"double_for_subtype": self.double_for_subtype} if self.schema_version == 11 else {}),
                **({"hand_difference":self.hand_difference.to_dict()} if self.schema_version==14 else {}),
                **({"offset": self.offset} if self.schema_version == PAID_ACTIVATION_DAMAGE_MANA_VALUE_VERSION else {})}

    @property
    def history_count_capabilities(self) -> tuple[str, ...]:
        return self.history_count.capability_dependencies if self.history_count is not None else ()

    @property
    def referenced_quantity_capabilities(self) -> tuple[str, ...]:
        if self.origin is ScalarAmountOrigin.CAST_SPELL_COLOR_COUNT:
            from .cast_event_amounts import CAST_COLOR_COUNT_CAPABILITY
            return (CAST_COLOR_COUNT_CAPABILITY,)
        from .commander_cast_count_model import COMMANDER_CAST_COUNT_CAPABILITY
        from .public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY

        public_history = (PUBLIC_HISTORY_QUERY_CAPABILITY,) if self.history_fact in {
            CONTROLLER_DAMAGE_RECEIVED_FACT, TOKEN_CREATION_FACT,
        } else ()
        cast_value = (PUBLIC_HISTORY_QUERY_CAPABILITY, OTHER_CAST_MANA_VALUE_CAPABILITY
                      ) if self.history_fact == OTHER_CAST_MANA_VALUE_FACT else ()
        draw_history = ("zone.draw.library_to_hand",) if self.history_fact == CONTROLLER_EXCESS_DRAWS_FACT else ()
        return tuple(sorted({*self.history_count_capabilities, *public_history, *cast_value, *draw_history,
            *((PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY,)
              if self.origin is ScalarAmountOrigin.PAID_ACTIVATION_DAMAGE_MANA_VALUE else ()),
            *((SOURCE_COUNTER_KIND_COUNT_CAPABILITY,) if self.schema_version == SOURCE_COUNTER_KIND_COUNT_VERSION else ()),
            *((SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY,)
              if self.schema_version == SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION else ()),
            *((SOURCE_MUTATION_COUNT_CAPABILITY,) if self.reads_source_mutation_count else ()),
            *((GRAVEYARD_TARGET_MANA_VALUE_CAPABILITY,) if self.origin is ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE else ()),
            *((TARGET_CREATURE_POWER_CAPABILITY,) if self.origin is ScalarAmountOrigin.TARGET_CREATURE_POWER else ()),
            *((PAID_REVEALED_CREATURE_CAPABILITY,) if self.origin is ScalarAmountOrigin.PAID_REVEALED_CREATURE else ()),
            *((UPKEEP_HAND_DIFFERENCE_CAPABILITY,) if self.origin is ScalarAmountOrigin.UPKEEP_HAND_DIFFERENCE else ()),
            *((COMMANDER_CAST_COUNT_CAPABILITY,) if self.origin is ScalarAmountOrigin.CONTROLLER_COMMANDER_CAST_COUNT else ()),
            *(("damage.batch.fixed_set",) if self.aggregate is not None and self.aggregate.schema_version == 3 else ()),
            *(self.aggregate.capability_dependencies if self.aggregate is not None else ())}))

    def to_dict(self) -> dict[str, Any]:
        return {"kind": SCALAR_AMOUNT_KIND, "schema_version": self.schema_version,
                **self.producer_identity, "coefficient": self.coefficient,
                "binding_id": self.binding_id}

    @property
    def reads_source_counters(self) -> bool:
        return self.counter_name is not None or self.schema_version in {
            SOURCE_COUNTER_KIND_COUNT_VERSION, SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION,
        }

    @property
    def reads_source_mutation_count(self) -> bool:
        return self.schema_version == SOURCE_MUTATION_COUNT_VERSION

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ScalarEffectAmountSpec":
        fields = {"kind", "schema_version", "origin", "characteristic", "history_fact", "coefficient", "binding_id"}
        if isinstance(value,Mapping) and value.get('schema_version')==2:
            fields.add('counter_name')
        if isinstance(value,Mapping) and value.get('schema_version')==3:
            fields.add('aggregate')
        if isinstance(value,Mapping) and value.get('schema_version')==5:
            fields.add('multikicker')
        if isinstance(value,Mapping) and value.get('schema_version')==7:
            fields.add('target_group')
        if isinstance(value, Mapping) and value.get("schema_version") == 10:
            fields.add("history_count")
        if isinstance(value, Mapping) and value.get("schema_version") == 11:
            fields.add("double_for_subtype")
        if isinstance(value,Mapping) and value.get("schema_version")==14:
            fields.add("hand_difference")
        if isinstance(value, Mapping) and value.get("schema_version") == PAID_ACTIVATION_DAMAGE_MANA_VALUE_VERSION:
            fields.add("offset")
        if not isinstance(value, Mapping) or set(value) != fields or value.get("kind") != SCALAR_AMOUNT_KIND:
            raise PublicQueryAmountError("Scalar amount fields are incomplete or unknown")
        try:
            origin = ScalarAmountOrigin(value["origin"])
        except (TypeError, ValueError) as exc:
            raise PublicQueryAmountError("Scalar amount origin is unsupported") from exc
        try:
            multikicker = FixedManaMultikickerSpec.from_dict(value['multikicker']) if value['schema_version']==5 else None
            aggregate=PublicCharacteristicAggregateSpec.from_dict(value['aggregate']) if value['schema_version']==3 else None
            history_count = PublicHistoryQuerySpec.from_dict(value["history_count"]) if value["schema_version"] == 10 else None
            difference=UpkeepHandDifferenceSpec.from_dict(value["hand_difference"]) if value["schema_version"]==14 else None
            return cls(origin=origin, characteristic=value["characteristic"], history_fact=value["history_fact"],
                       coefficient=value["coefficient"], binding_id=value["binding_id"], schema_version=value["schema_version"],
                       counter_name=value.get("counter_name"), aggregate=aggregate, multikicker=multikicker,
                       target_group=value.get("target_group"), history_count=history_count,
                       double_for_subtype=value.get("double_for_subtype"), hand_difference=difference,
                       offset=value.get("offset"))
        except (TypeError,ValueError) as exc:
            raise PublicQueryAmountError(str(exc)) from exc



def _validate_source_mutation_count(spec: ScalarEffectAmountSpec) -> None:
    if (spec.origin is not ScalarAmountOrigin.SOURCE or spec.characteristic is not None
            or type(spec.coefficient) is not int or spec.coefficient != 1 or spec.binding_id is not None):
        raise PublicQueryAmountError("The mutation count requires an unscaled source composition reference")


def _validate_graveyard_target_mana_value(spec: ScalarEffectAmountSpec) -> None:
    if (spec.schema_version == 15) != (spec.origin is ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE):
        raise PublicQueryAmountError('Graveyard-target mana value requires its explicit scalar version')
    if spec.schema_version == 15 and (
            spec.characteristic != 'mana_value' or spec.coefficient != 1 or spec.binding_id is not None):
        raise PublicQueryAmountError('Graveyard-target amount reads one unscaled intrinsic mana value')


def _validate_upkeep_hand_difference(spec: ScalarEffectAmountSpec) -> None:
    if (spec.schema_version==14)!=(spec.origin is ScalarAmountOrigin.UPKEEP_HAND_DIFFERENCE):
        raise PublicQueryAmountError("Upkeep hand difference requires its explicit scalar version")
    if spec.schema_version==14:
        if not isinstance(spec.hand_difference,UpkeepHandDifferenceSpec) or spec.coefficient!=1 or spec.binding_id is not None:
            raise PublicQueryAmountError("Upkeep hand difference reads one current uncached public hand count")
    elif spec.hand_difference is not None:
        raise PublicQueryAmountError("Legacy scalar versions cannot carry an upkeep hand difference")


def _validate_paid_sacrifice_mana_value(spec: ScalarEffectAmountSpec) -> None:
    if (spec.schema_version == 12) != (spec.origin is ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE):
        raise PublicQueryAmountError('Paid sacrifice mana value requires its explicit scalar version')
    if spec.schema_version == 12 and (
        spec.characteristic != 'mana_value' or spec.binding_id is not None or spec.coefficient != 1
    ):
        raise PublicQueryAmountError('Paid sacrifice amounts read one sealed mana value')


def _validate_paid_revealed_creature(spec: ScalarEffectAmountSpec) -> None:
    is_revealed = spec.origin is ScalarAmountOrigin.PAID_REVEALED_CREATURE
    if (spec.schema_version == PAID_REVEALED_CREATURE_VERSION) != is_revealed:
        raise PublicQueryAmountError("Paid reveal amounts require their explicit scalar version")
    if is_revealed and (
        spec.characteristic not in {"mana_value", "power"} or spec.binding_id is not None
        or spec.coefficient not in {1, -1}
        or (spec.characteristic == "power" and spec.coefficient != 1)
    ):
        raise PublicQueryAmountError("Paid reveal amounts read one bound mana value or power")


def _validate_reflexive_paid_power(spec: ScalarEffectAmountSpec) -> None:
    if (spec.schema_version == 11) != (spec.origin is ScalarAmountOrigin.REFLEXIVE_PAID_CREATURE):
        raise PublicQueryAmountError("Reflexive paid power requires its explicit scalar version")
    subtype = spec.double_for_subtype
    if spec.schema_version == 11:
        if spec.characteristic != "power" or spec.binding_id is not None or spec.coefficient != 1:
            raise PublicQueryAmountError("Reflexive paid damage reads one sealed power")
        if subtype is not None and canonical_creature_subtype(subtype) != subtype:
            raise PublicQueryAmountError("Reflexive damage multiplier requires a canonical creature subtype")
    elif subtype is not None:
        raise PublicQueryAmountError("Only reflexive paid power can carry a subtype multiplier")


def scalar_amount_specs(value: Any) -> tuple[ScalarEffectAmountSpec, ...]:
    if isinstance(value, Mapping):
        if value.get("kind") == SCALAR_AMOUNT_KIND:
            return (ScalarEffectAmountSpec.from_dict(value),)
        return tuple(spec for child in value.values() for spec in scalar_amount_specs(child))
    if isinstance(value, (list, tuple)):
        return tuple(spec for child in value for spec in scalar_amount_specs(child))
    return ()


@dataclass(frozen=True, slots=True)
class PaidCreatureStatSnapshot:
    logical_object_id: str
    power: int
    toughness: int
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.logical_object_id) is not str or not self.logical_object_id
                or type(self.power) is not int or type(self.toughness) is not int
                or type(self.schema_version) is not int or self.schema_version != 1):
            raise PublicQueryAmountError('Paid sacrifice requires a creature incarnation and exact signed stats')

    def to_dict(self):
        return {'schema_version': self.schema_version, 'logical_object_id': self.logical_object_id,
                'power': self.power, 'toughness': self.toughness}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'logical_object_id', 'power', 'toughness'}:
            raise PublicQueryAmountError('Paid sacrifice stats are unavailable or malformed')
        return cls(**value)


@dataclass(frozen=True, slots=True)
class PaidSacrificeManaValueSnapshot:
    logical_object_id: str
    mana_value: int
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.logical_object_id) is not str or not self.logical_object_id
                or type(self.mana_value) is not int or self.mana_value < 0
                or type(self.schema_version) is not int or self.schema_version != 1):
            raise PublicQueryAmountError('Paid sacrifice requires an incarnation and exact mana value')

    def to_dict(self):
        return {'schema_version': self.schema_version, 'logical_object_id': self.logical_object_id,
                'mana_value': self.mana_value}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'logical_object_id', 'mana_value'}:
            raise PublicQueryAmountError('Paid sacrifice mana value is unavailable or malformed')
        return cls(**value)


@dataclass(frozen=True, slots=True)
class PaidRevealedCreatureSnapshot:
    stack_ref: str
    logical_object_id: str
    mana_value: int
    power: int | None
    schema_version: int = 1

    def __post_init__(self):
        if (
            not all(type(value) is str and value for value in (self.stack_ref, self.logical_object_id))
            or type(self.mana_value) is not int or self.mana_value < 0
            or (self.power is not None and type(self.power) is not int)
            or type(self.schema_version) is not int or self.schema_version != 1
        ):
            raise PublicQueryAmountError("Paid reveal requires a stack, hand incarnation, and exact characteristics")

    def to_dict(self):
        return {
            "schema_version": self.schema_version, "stack_ref": self.stack_ref,
            "logical_object_id": self.logical_object_id, "mana_value": self.mana_value, "power": self.power,
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {
            "schema_version", "stack_ref", "logical_object_id", "mana_value", "power",
        }:
            raise PublicQueryAmountError("Paid reveal characteristics are unavailable or malformed")
        return cls(**value)


def direct_player_amount_target_is_closed(schema):
    return (isinstance(schema,Mapping) and set(schema)<={'zones','categories','count','player_relation'}
        and schema.get('zones')==['player'] and schema.get('categories')==['player']
        and type(schema.get('count')) is int and schema['count']==1
        and schema.get('player_relation','any') in {'any','opponent'})


def scope_scalar_amount_bindings(value: Any, source_scope: str) -> Any:
    if isinstance(value, Mapping):
        result = {key: scope_scalar_amount_bindings(child, source_scope) for key, child in value.items()}
        if result.get("kind") == SCALAR_AMOUNT_KIND and result.get("binding_id"):
            result["binding_id"] = f"{source_scope}:{result['binding_id']}"
        return result
    if isinstance(value, (list, tuple)):
        return type(value)(scope_scalar_amount_bindings(child, source_scope) for child in value)
    return value
