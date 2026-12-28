"""Core enums, constants, and standalone characteristic-definition specs."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from .creature_subtypes import canonical_creature_subtype
from .native_rules import native as _native_codecs
from .object_predicate import ObjectQuerySpec


class CharacteristicFragmentError(ValueError):
    """A typed dynamic-characteristic fragment is malformed."""


class CharacteristicCountKind(str, Enum):
    CONTROLLER_BATTLEFIELD_ARTIFACTS = (
        "controller_battlefield_artifacts"
    )
    OWNER_GRAVEYARD_CREATURE_CARDS = "owner_graveyard_creature_cards"
    OWNER_GRAVEYARD_LAND_CARDS = "owner_graveyard_land_cards"


class PowerToughnessCalculation(str, Enum):
    PER_MATCHING_OBJECT = "per_matching_object"
    FIXED_IF_THRESHOLD = "fixed_if_threshold"


class CharacteristicQuantityScope(str, Enum):
    """Closed seat/object relation for one characteristic quantity."""

    CONTROLLER_ZONE = "controller_zone"
    LINKED_OPPONENT_HAND = "linked_opponent_hand"
    LINKED_OPPONENT_DEFINITION = "linked_opponent_definition"
    LINKED_PLAYER_GRAVEYARD = "linked_player_graveyard"
    SOURCE_LINKED_EXILE = "source_linked_exile"
    LINKED_GRAVEYARD_CHARACTERISTIC_COUNT = "linked_graveyard_characteristic_count"
    OPPONENT_ZONES = "opponent_zones"
    ALL_ZONES = "all_zones"
    ATTACHED_TO_SOURCE = "attached_to_source"
    ATTACHED_TO_RECIPIENT = "attached_to_recipient"
    EQUIPMENT_ON_CONTROLLED_CREATURES = "equipment_on_controlled_creatures"
    SOURCE_COUNTER = "source_counter"
    CONTROLLER_OPPONENT_COUNT = "controller_opponent_count"
    CONTROLLER_LIFE_TOTAL = "controller_life_total"
    CONTROLLER_GREEN_MANA = "controller_green_mana"
    CONTROLLER_UNSPENT_MANA = "controller_unspent_mana"
    CONTROLLER_TURN_LIFE_LOSS = "controller_turn_life_loss"
    DEFINING_LIFE_TOTAL = "defining_life_total"
    DEFINING_HALF_MAXIMUM_OPPONENT_LIFE = "defining_half_maximum_opponent_life"
    CONTROLLER_TRANSFORMED_PERMANENTS = "controller_transformed_permanents"
    CONTROLLED_CREATURE_AURAS = "controlled_creature_auras"
    OPPONENT_POISON_COUNTERS = "opponent_poison_counters"
    OPPONENTS_BELOW_HALF_STARTING_LIFE = "opponents_below_half_starting_life"
    PLAYERS_AT_OR_BELOW_HALF_STARTING_LIFE = "players_at_or_below_half_starting_life"
    OWNED_COMMANDERS = "owned_commanders"
    ATTACHED_OBJECT = "attached_object"
    CONTROLLER_COMMANDER_CAST_COUNT = "controller_commander_cast_count"
    ATTACKING_DEFENDER_ZONE = "attacking_defender_zone"
    COMBAT_STATE_BASIC_LAND_ZONE = "combat_state_basic_land_zone"
    OPPONENT_CHOSEN_COLOR_PERMANENTS = "opponent_chosen_color_permanents"
    DEFINING_EXPERIENCE_COUNT = "defining_experience_count"


class CharacteristicQuantityReduction(str, Enum):
    MAXIMUM_ZONE_SIZE = 'maximum_zone_size'
    OBJECT_COUNT = "object_count"
    DISTINCT_BASIC_LAND_TYPES = "distinct_basic_land_types"
    DISTINCT_PUBLIC_NAMES = "distinct_public_names"
    DISTINCT_CARD_TYPES = "distinct_card_types"
    DISTINCT_COLORS = "distinct_colors"
    MAXIMUM_MANA_VALUE = "maximum_mana_value"
    TOTAL_MANA_VALUE = "total_mana_value"
    TOTAL_COUNTERS = "total_counters"
    NAMED_COUNTER_TOTAL = "named_counter_total"
    SUM_QUANTITIES = "sum_quantities"
    COLORED_MANA_SYMBOLS = "colored_mana_symbols"
    DEVOTION = "devotion"


DEFINING_LIFE_SCOPES = frozenset({
    CharacteristicQuantityScope.DEFINING_LIFE_TOTAL,
    CharacteristicQuantityScope.DEFINING_HALF_MAXIMUM_OPPONENT_LIFE,
})
CONTROLLER_GREEN_MANA_CAPABILITY = "quantity_expression.controller_unspent_green_mana"
CONTROLLED_CREATURE_AURAS_CAPABILITY = "quantity_expression.controlled_creature_auras"
CONTROLLER_TURN_LIFE_LOSS_MODIFIER_TEMPLATE = "continuous-self-controller-turn-life-loss-v1"
SOURCE_LINKED_EXILE_QUANTITY_VERSION = 13
SOURCE_LINKED_EXILE_MODIFIER_TEMPLATE = "continuous-source-linked-exile-count-v1"
CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION = 14
CHOSEN_COLOR_DEFINITION_CAPABILITY = "quantity_expression.opponent_chosen_color_permanents"
CHOSEN_COLOR_DEFINITION_TEMPLATE = "continuous-opponent-chosen-color-definition-v1"
DEFINING_EXPERIENCE_COUNT_VERSION = 15
DEFINING_EXPERIENCE_COUNT_CAPABILITY = "quantity_expression.controller_experience"
LINKED_GRAVEYARD_CHARACTERISTIC_VERSION = 16
CONTROLLER_TURN_LIFE_LOSS_CAPABILITIES = (
    "condition.history.fixed_public_query", "quantity_expression.current_player_value",
)
PUBLIC_NAMED_COUNT_CAPABILITY = "quantity_expression.public_named_count"
DISTINCT_PUBLIC_NAMES_CAPABILITY = "quantity_expression.distinct_public_names"
NAMED_ATTACHED_EQUIPMENT_CAPABILITY = "condition.attachment.named_equipment_on_controlled_creature"
NAMED_COUNTER_TOTAL_CAPABILITY = "quantity_expression.public_named_counter_total"
ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY = "quantity_expression.attacking_defender_land_count"
COMBAT_STATE_BASIC_LAND_COUNT_CAPABILITY = "quantity_expression.combat_state_basic_land_count"

LINKED_OPPONENT_HAND_QUERY = ObjectQuerySpec(zones=("hand",))
DISTINCT_LAND_NAMES_QUERY = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
DISTINCT_DEMON_NAMES_QUERY = ObjectQuerySpec(
    zones=("battlefield",), types_all=("creature",), subtypes_all=("demon",),
)
LINKED_OPPONENT_TAPPED_LANDS_QUERY = ObjectQuerySpec(zones=("battlefield",), types_all=("land",), tapped=True)
LINKED_OPPONENT_CREATURES_QUERY = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
LINKED_OPPONENT_NONBASIC_LANDS_QUERY = ObjectQuerySpec(
    zones=("battlefield",), types_all=("land",), excluded_supertypes=("basic",),
)
LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY = ObjectQuerySpec(
    zones=("graveyard",), types_all=("creature",), colors_all=("G",), token=False,
)
_LINKED_OPPONENT_DEFINITION_QUERIES = (
    LINKED_OPPONENT_HAND_QUERY, LINKED_OPPONENT_TAPPED_LANDS_QUERY, LINKED_OPPONENT_CREATURES_QUERY,
    LINKED_OPPONENT_NONBASIC_LANDS_QUERY, LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY,
)


@dataclass(frozen=True, slots=True)
class ColorlessCharacteristicDefinitionSpec:
    """One closed all-zone layer-5 colorless definition."""

    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CharacteristicFragmentError(
                "Unsupported colorless characteristic-definition schema version"
            )

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version}

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "ColorlessCharacteristicDefinitionSpec":
        fields = _native_codecs.decode_colorless_characteristic_definition_spec(value)
        if fields is None:
            raise CharacteristicFragmentError('Colorless characteristic definitions have a closed schema')
        return cls(**fields)


FIXED_CREATURE_SUBTYPES_CAPABILITY = "continuous.characteristics.fixed_creature_subtypes_definition"
FIXED_CREATURE_SUBTYPES_HANDLER = "ability.static.fixed-creature-subtypes-definition.v1"


@dataclass(frozen=True, slots=True)
class FixedCreatureSubtypeDefinitionSpec:
    subtypes: tuple[str, ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CharacteristicFragmentError("Fixed creature subtype definitions use schema one")
        if (
            type(self.subtypes) is not tuple
            or len(self.subtypes) < 2
            or any(type(value) is not str or canonical_creature_subtype(value) != value for value in self.subtypes)
            or tuple(sorted(set(self.subtypes))) != self.subtypes
        ):
            raise CharacteristicFragmentError(
                "Fixed creature subtype definitions require distinct canonical subtypes in sorted order"
            )

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "subtypes": list(self.subtypes)}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedCreatureSubtypeDefinitionSpec":
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "subtypes"} or type(value["subtypes"]) is not list:
            raise CharacteristicFragmentError("Fixed creature subtype definitions have a closed schema")
        return cls(tuple(value["subtypes"]), schema_version=value["schema_version"])


@dataclass(frozen=True, slots=True)
class AllCreatureTypesCharacteristicDefinitionSpec:
    """One closed all-zone layer-4 all-creature-types definition."""

    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CharacteristicFragmentError(
                "Unsupported all-creature-types definition schema version"
            )

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version}

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "AllCreatureTypesCharacteristicDefinitionSpec":
        fields = _native_codecs.decode_all_creature_types_characteristic_definition_spec(value)
        if fields is None:
            raise CharacteristicFragmentError('All-creature-types definitions have a closed schema')
        return cls(**fields)


@dataclass(frozen=True, slots=True)
class ConditionalKeywordSpec:
    """One closed keyword condition evaluated from public match state."""

    keyword: str
    opponent_life_at_most: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CharacteristicFragmentError(
                "Unsupported conditional-keyword schema version"
            )
        if self.keyword != "Haste":
            raise CharacteristicFragmentError(
                "Conditional-keyword fragments currently support Haste"
            )
        if (
            type(self.opponent_life_at_most) is not int
            or self.opponent_life_at_most < 0
        ):
            raise CharacteristicFragmentError(
                "Conditional-keyword life thresholds must be nonnegative integers"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "keyword": self.keyword,
            "opponent_life_at_most": self.opponent_life_at_most,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ConditionalKeywordSpec":
        fields = _native_codecs.decode_conditional_keyword_spec(value)
        if fields is None:
            raise CharacteristicFragmentError('Conditional-keyword fragments have a closed schema')
        return cls(**fields)


@dataclass(frozen=True, slots=True)
class DynamicPowerToughnessSpec:
    """One closed count-derived layer-7 characteristic modifier."""

    count_kind: CharacteristicCountKind
    calculation: PowerToughnessCalculation
    power: int
    toughness: int
    minimum_count: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CharacteristicFragmentError(
                "Unsupported dynamic power/toughness schema version"
            )
        if not isinstance(self.count_kind, CharacteristicCountKind):
            raise CharacteristicFragmentError(
                "Unsupported dynamic characteristic count kind"
            )
        if not isinstance(self.calculation, PowerToughnessCalculation):
            raise CharacteristicFragmentError(
                "Unsupported dynamic power/toughness calculation"
            )
        if type(self.power) is not int or type(self.toughness) is not int:
            raise CharacteristicFragmentError(
                "Dynamic power/toughness modifiers must be integers"
            )
        if self.power == 0 and self.toughness == 0:
            raise CharacteristicFragmentError(
                "Dynamic power/toughness must modify at least one value"
            )
        if type(self.minimum_count) is not int or self.minimum_count < 0:
            raise CharacteristicFragmentError(
                "Dynamic power/toughness minimum_count must be nonnegative"
            )
        if (
            self.calculation is PowerToughnessCalculation.PER_MATCHING_OBJECT
            and self.minimum_count != 0
        ):
            raise CharacteristicFragmentError(
                "Per-object modifiers do not carry a threshold"
            )
        if (
            self.calculation is PowerToughnessCalculation.FIXED_IF_THRESHOLD
            and self.minimum_count <= 0
        ):
            raise CharacteristicFragmentError(
                "Threshold modifiers require a positive minimum_count"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "count_kind": self.count_kind.value,
            "calculation": self.calculation.value,
            "power": self.power,
            "toughness": self.toughness,
            "minimum_count": self.minimum_count,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DynamicPowerToughnessSpec":
        expected = {
            "schema_version",
            "count_kind",
            "calculation",
            "power",
            "toughness",
            "minimum_count",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise CharacteristicFragmentError(
                "Dynamic power/toughness fragments have a closed schema"
            )
        try:
            count_kind = CharacteristicCountKind(value["count_kind"])
            calculation = PowerToughnessCalculation(value["calculation"])
        except (TypeError, ValueError) as exc:
            raise CharacteristicFragmentError(
                "Unsupported dynamic power/toughness vocabulary"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            count_kind=count_kind,
            calculation=calculation,
            power=value["power"],
            toughness=value["toughness"],
            minimum_count=value["minimum_count"],
        )


__all__ = [
    AllCreatureTypesCharacteristicDefinitionSpec,
    ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY,
    CHOSEN_COLOR_DEFINITION_CAPABILITY,
    CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION,
    CHOSEN_COLOR_DEFINITION_TEMPLATE,
    COMBAT_STATE_BASIC_LAND_COUNT_CAPABILITY,
    CONTROLLED_CREATURE_AURAS_CAPABILITY,
    CONTROLLER_GREEN_MANA_CAPABILITY,
    CONTROLLER_TURN_LIFE_LOSS_CAPABILITIES,
    CONTROLLER_TURN_LIFE_LOSS_MODIFIER_TEMPLATE,
    CharacteristicCountKind,
    CharacteristicFragmentError,
    CharacteristicQuantityReduction,
    CharacteristicQuantityScope,
    ColorlessCharacteristicDefinitionSpec,
    ConditionalKeywordSpec,
    DEFINING_EXPERIENCE_COUNT_CAPABILITY,
    DEFINING_EXPERIENCE_COUNT_VERSION,
    DEFINING_LIFE_SCOPES,
    DISTINCT_DEMON_NAMES_QUERY,
    DISTINCT_LAND_NAMES_QUERY,
    DISTINCT_PUBLIC_NAMES_CAPABILITY,
    DynamicPowerToughnessSpec,
    FIXED_CREATURE_SUBTYPES_CAPABILITY,
    FIXED_CREATURE_SUBTYPES_HANDLER,
    FixedCreatureSubtypeDefinitionSpec,
    LINKED_GRAVEYARD_CHARACTERISTIC_VERSION,
    LINKED_OPPONENT_CREATURES_QUERY,
    LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY,
    LINKED_OPPONENT_HAND_QUERY,
    LINKED_OPPONENT_NONBASIC_LANDS_QUERY,
    LINKED_OPPONENT_TAPPED_LANDS_QUERY,
    NAMED_ATTACHED_EQUIPMENT_CAPABILITY,
    NAMED_COUNTER_TOTAL_CAPABILITY,
    PUBLIC_NAMED_COUNT_CAPABILITY,
    PowerToughnessCalculation,
    SOURCE_LINKED_EXILE_MODIFIER_TEMPLATE,
    SOURCE_LINKED_EXILE_QUANTITY_VERSION,
    _LINKED_OPPONENT_DEFINITION_QUERIES,
]
