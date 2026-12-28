from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .characteristic_fragment_models import (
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
)
from .characteristic_quantity_spec import CharacteristicQuantitySpec
from .counter_names import CounterStateError, normalized_counter_name
from .creature_subtypes import canonical_creature_subtype
from .native_rules import native as _native_codecs
from .object_predicate import ObjectQueryError, ObjectQuerySpec, object_query_capabilities


@dataclass(frozen=True, slots=True)
class QueryCharacteristicModifierSpec:
    """One query-counted layer-6/layer-7c self characteristic modifier."""

    quantity: CharacteristicQuantitySpec
    calculation: PowerToughnessCalculation
    power: int
    toughness: int
    minimum_count: int = 0
    add_abilities: tuple[str, ...] = ()
    schema_version: int = 1
    controller_turn_only: bool = False

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2):
            raise CharacteristicFragmentError(
                "Unsupported query characteristic modifier schema version"
            )
        if type(self.controller_turn_only) is not bool or self.controller_turn_only != (self.schema_version == 2):
            raise CharacteristicFragmentError("Only version two requires the current controller's turn")
        if not isinstance(self.quantity, CharacteristicQuantitySpec):
            raise CharacteristicFragmentError(
                "Query characteristic modifiers require a typed quantity"
            )
        if not isinstance(self.calculation, PowerToughnessCalculation):
            raise CharacteristicFragmentError(
                "Unsupported query characteristic calculation"
            )
        if type(self.power) is not int or type(self.toughness) is not int:
            raise CharacteristicFragmentError(
                "Query characteristic modifiers require integer amounts"
            )
        if type(self.minimum_count) is not int or self.minimum_count < 0:
            raise CharacteristicFragmentError(
                "Query characteristic minimum_count must be nonnegative"
            )
        abilities = tuple(self.add_abilities)
        if (
            any(type(value) is not str or not value for value in abilities)
            or len(set(abilities)) != len(abilities)
        ):
            raise CharacteristicFragmentError(
                "Query characteristic abilities must be unique strings"
            )
        object.__setattr__(self, "add_abilities", abilities)
        if self.quantity.scope is CharacteristicQuantityScope.SOURCE_LINKED_EXILE and (
            self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
            or (self.power, self.toughness) != (2, 2) or self.minimum_count or abilities or self.controller_turn_only
        ):
            raise CharacteristicFragmentError("Each associated exiled card adds the exact +2/+2 to its source")
        if self.quantity.scope is CharacteristicQuantityScope.LINKED_OPPONENT_HAND and (
            self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
            or (self.power, self.toughness) != (-1, -1)
            or self.minimum_count or abilities or self.controller_turn_only
        ):
            raise CharacteristicFragmentError("The linked hand count supplies its exact additive reduction")
        if self.quantity.schema_version == 6 and abilities:
            raise CharacteristicFragmentError('Keyword-layer counts cannot supply a same-layer ability grant')
        if self.quantity.scope is CharacteristicQuantityScope.CONTROLLER_TRANSFORMED_PERMANENTS and (
            self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
            or self.power != 1 or self.toughness != 0 or abilities
        ):
            raise CharacteristicFragmentError("Transformed permanents supply one additive source power per object")
        if self.quantity.scope is CharacteristicQuantityScope.CONTROLLER_GREEN_MANA and (
            self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
            or (self.power, self.toughness) != (1, 1)
            or self.minimum_count or abilities or self.controller_turn_only
        ):
            raise CharacteristicFragmentError("Unspent green mana supplies exactly one additive power and toughness")
        if self.quantity.scope is CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA and not (
            (
                self.calculation is PowerToughnessCalculation.PER_MATCHING_OBJECT
                and (self.power, self.toughness) == (1, 1)
                and not self.minimum_count and not abilities and not self.controller_turn_only
            )
            or (
                self.calculation is PowerToughnessCalculation.FIXED_IF_THRESHOLD
                and (self.power, self.toughness) == (0, 0)
                and self.minimum_count > 0 and bool(abilities) and not self.controller_turn_only
            )
        ):
            raise CharacteristicFragmentError(
                "Unspent mana supplies +1/+1 per mana or a threshold-gated fixed keyword grant"
            )
        if self.quantity.scope is CharacteristicQuantityScope.CONTROLLER_TURN_LIFE_LOSS and (
            self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
            or (self.power, self.toughness) != (1, 0)
            or self.minimum_count or abilities or self.controller_turn_only
        ):
            raise CharacteristicFragmentError("Controller turn life loss supplies exactly one additive source power per life lost")
        if self.quantity.scope in {
            CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE, CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION,
            CharacteristicQuantityScope.LINKED_PLAYER_GRAVEYARD, *DEFINING_LIFE_SCOPES,
            CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS,
        }:
            raise CharacteristicFragmentError("Definition quantities must define the source's statistics")
        if self.quantity.scope is CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE and (
            self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
            or self.power != 1
            or self.toughness != 0
        ):
            raise CharacteristicFragmentError(
                "An attacking defender land count supplies one additive power modifier"
            )
        if self.power == 0 and self.toughness == 0 and not abilities:
            raise CharacteristicFragmentError(
                "Query characteristic modifiers must change characteristics"
            )
        if self.controller_turn_only:
            self._validate_controller_turn_land_modifier()
        elif self.calculation is PowerToughnessCalculation.PER_MATCHING_OBJECT:
            if self.minimum_count != 0 or abilities:
                raise CharacteristicFragmentError(
                    "Per-object modifiers cannot carry a threshold or abilities"
                )
        elif self.minimum_count <= 0:
            raise CharacteristicFragmentError(
                "Threshold modifiers require a positive minimum_count"
            )

    def _validate_controller_turn_land_modifier(self) -> None:
        from .basic_land_types import BASIC_LAND_MANA

        query = self.quantity.query
        if (self.calculation is not PowerToughnessCalculation.PER_MATCHING_OBJECT
                or self.power != 1 or self.toughness != 0 or self.minimum_count <= 0 or self.add_abilities
                or query is None or len(query.subtypes_all) != 1 or query.subtypes_all[0] not in BASIC_LAND_MANA
                or self.quantity != CharacteristicQuantitySpec(
                    CharacteristicQuantityScope.CONTROLLER_ZONE,
                    query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",),
                                          subtypes_all=query.subtypes_all),
                )):
            raise CharacteristicFragmentError(
                "Controller-turn power modifiers require one current basic land subtype and a positive threshold"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "quantity": self.quantity.to_dict(),
            "calculation": self.calculation.value,
            "power": self.power,
            "toughness": self.toughness,
            "minimum_count": self.minimum_count,
            "add_abilities": list(self.add_abilities),
            **({"controller_turn_only": True} if self.controller_turn_only else {}),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "QueryCharacteristicModifierSpec":
        expected = {
            "schema_version",
            "quantity",
            "calculation",
            "power",
            "toughness",
            "minimum_count",
            "add_abilities",
        }
        if isinstance(value, Mapping) and value.get("schema_version") == 2:
            expected.add("controller_turn_only")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise CharacteristicFragmentError(
                "Query characteristic modifiers have a closed schema"
            )
        try:
            calculation = PowerToughnessCalculation(value["calculation"])
            quantity = CharacteristicQuantitySpec.from_dict(value["quantity"])
            raw_abilities = value["add_abilities"]
            if not isinstance(raw_abilities, (list, tuple)):
                raise TypeError("add_abilities must be an array")
            abilities = tuple(raw_abilities)
        except (TypeError, ValueError, CharacteristicFragmentError) as exc:
            raise CharacteristicFragmentError(
                "Query characteristic modifier vocabulary is unsupported"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            quantity=quantity,
            calculation=calculation,
            power=value["power"],
            toughness=value["toughness"],
            minimum_count=value["minimum_count"],
            add_abilities=abilities,
            controller_turn_only=value.get("controller_turn_only", False),
        )


@dataclass(frozen=True, slots=True)
class QueryPowerToughnessDefinitionSpec:
    """One all-zone query-derived layer-7a power/toughness definition."""

    quantity: CharacteristicQuantitySpec
    define_power: bool
    define_toughness: bool
    schema_version: int = 1
    power_adjustment: int = 0
    toughness_adjustment: int = 0

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2}:
            raise CharacteristicFragmentError(
                "Unsupported query power/toughness definition schema version"
            )
        if any(type(value) is not int or value < 0 for value in (self.power_adjustment, self.toughness_adjustment)) or (
            self.schema_version == 1 and (self.power_adjustment or self.toughness_adjustment)
        ):
            raise CharacteristicFragmentError("Definition offsets require fixed nonnegative versioned integers")
        if not isinstance(self.quantity, CharacteristicQuantitySpec):
            raise CharacteristicFragmentError(
                "Query power/toughness definitions require a typed quantity"
            )
        if (
            self.quantity.schema_version in {4, 6, 9}
            or self.quantity.scope is CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE
        ):
            raise CharacteristicFragmentError('Current modifier values do not define characteristic values in layer 7a')
        if (
            type(self.define_power) is not bool
            or type(self.define_toughness) is not bool
        ):
            raise CharacteristicFragmentError(
                "Query power/toughness definition fields must be boolean"
            )
        if not self.define_power and not self.define_toughness:
            raise CharacteristicFragmentError(
                "Query power/toughness definitions require at least one field"
            )
        if self.quantity.scope in DEFINING_LIFE_SCOPES and (
            self.schema_version != 1 or not self.define_power or not self.define_toughness
        ):
            raise CharacteristicFragmentError("A defining life total sets both exact statistics without offsets")
        if self.quantity.scope is CharacteristicQuantityScope.DEFINING_EXPERIENCE_COUNT and (
            self.schema_version != 1 or not self.define_power or not self.define_toughness
        ):
            raise CharacteristicFragmentError("A defining experience count sets both exact statistics without offsets")
        if (not self.define_power and self.power_adjustment) or (not self.define_toughness and self.toughness_adjustment):
            raise CharacteristicFragmentError("Disabled definition fields cannot carry offsets")
        if self.quantity.scope is CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE and (
            self.schema_version != 1 or not self.define_power or not self.define_toughness
        ):
            raise CharacteristicFragmentError("The combat-state land count defines both source stats without offsets")
        if self.quantity.scope is CharacteristicQuantityScope.SOURCE_LINKED_EXILE:
            raise CharacteristicFragmentError("Linked exile counts support additive source modifiers only")
        if self.quantity.scope is CharacteristicQuantityScope.LINKED_GRAVEYARD_CHARACTERISTIC_COUNT and (
            self.schema_version != 1 or not self.define_power or not self.define_toughness
        ):
            raise CharacteristicFragmentError("Cards linked to the graveyard ability define both statistics")
        if self.quantity.scope is CharacteristicQuantityScope.LINKED_PLAYER_GRAVEYARD and (
            self.schema_version != 1 or not self.define_power or not self.define_toughness
        ):
            raise CharacteristicFragmentError("A linked-player graveyard count defines both stats without offsets")
        if self.quantity.scope is CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS and (
            self.schema_version != 1 or not self.define_power or not self.define_toughness
        ):
            raise CharacteristicFragmentError("The chosen-color public count defines both exact source statistics")
        if self.quantity.scope is CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION and (
            self.schema_version != 1 or not self.define_power
            or self.define_toughness == (self.quantity.query in (
                LINKED_OPPONENT_TAPPED_LANDS_QUERY, LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY,
            ))
        ):
            raise CharacteristicFragmentError("A linked opponent definition uses its exact printed statistic fields")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "quantity": self.quantity.to_dict(),
            "define_power": self.define_power,
            "define_toughness": self.define_toughness,
            **({"power_adjustment": self.power_adjustment, "toughness_adjustment": self.toughness_adjustment} if self.schema_version == 2 else {}),
        }

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "QueryPowerToughnessDefinitionSpec":
        expected = {
            "schema_version",
            "quantity",
            "define_power",
            "define_toughness",
        }
        extended = {*expected, "power_adjustment", "toughness_adjustment"}
        if not isinstance(value, Mapping) or set(value) not in (expected, extended) or ((value.get("schema_version") == 2) != (set(value) == extended)):
            raise CharacteristicFragmentError(
                "Query power/toughness definitions have a closed schema"
            )
        try:
            quantity = CharacteristicQuantitySpec.from_dict(value["quantity"])
        except (TypeError, ValueError, CharacteristicFragmentError) as exc:
            raise CharacteristicFragmentError(
                "Query power/toughness definition vocabulary is unsupported"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            quantity=quantity,
            define_power=value["define_power"],
            define_toughness=value["define_toughness"],
            power_adjustment=value.get("power_adjustment", 0),
            toughness_adjustment=value.get("toughness_adjustment", 0),
        )


def nonowner_control_quantity_capabilities(value: Any) -> tuple[str, ...]:
    """Find the existing owner predicate on a typed public quantity."""
    if isinstance(value, Mapping):
        query = value.get("query")
        if (not {"scope", "counter_name", "exclude_source"} <= set(value)
                or not isinstance(query, Mapping) or "controlled_by_nonowner" not in query):
            return ()
        value = CharacteristicQuantitySpec.from_dict(value)
    if not isinstance(value, CharacteristicQuantitySpec) or value.query is None or not value.query.controlled_by_nonowner:
        return ()
    return object_query_capabilities(value.query)


OWNED_COMMANDER_AMOUNT_CAPABILITY = "quantity_expression.owned_commander_mana_value"


def _player_quantity_capabilities(value: Mapping[str, Any]) -> tuple[str, ...]:
    own: tuple[str, ...] = ()
    if value.get("scope") == "controller_opponent_count":
        own = (*own, "quantity_expression.public_player_count")
    if type(value.get("scope")) is str and value["scope"] in DEFINING_LIFE_SCOPES:
        CharacteristicQuantitySpec.from_dict(value)
        own = (*own, "quantity_expression.current_player_value")
    if value.get("scope") == CharacteristicQuantityScope.DEFINING_EXPERIENCE_COUNT.value:
        CharacteristicQuantitySpec.from_dict(value)
        own = (*own, DEFINING_EXPERIENCE_COUNT_CAPABILITY)
    if value.get("kind") == "unique_player_maximum" or value.get("fact") == "unique_player_maximum":
        own = (*own, "condition.player.unique_maximum")
    if value.get("fact") == "opponent_has_greater_metric":
        own = (*own, "condition.player.opponent_greater_metric")
    if value.get("fact") == "controller_unlocked_room_doors":
        from .continuous_conditions import FixedPublicStateConditionSpec
        from .shared_type_doors import ROOM_UNLOCKED_COUNT_CAPABILITY

        FixedPublicStateConditionSpec.from_dict(value)
        own = (*own, ROOM_UNLOCKED_COUNT_CAPABILITY)
    if value.get("scope") == CharacteristicQuantityScope.OWNED_COMMANDERS.value:
        CharacteristicQuantitySpec.from_dict(value)
        own = (*own, OWNED_COMMANDER_AMOUNT_CAPABILITY)
    return own


def characteristic_quantity_capabilities(value: Any) -> tuple[str, ...]:
    """Derive producer authority from nested typed quantity descriptors."""
    if isinstance(value, CharacteristicQuantitySpec):
        value = value.to_dict()
    if isinstance(value, Mapping):
        from .public_zone_quantity_model import public_zone_quantity_dependencies
        zone_capabilities=public_zone_quantity_dependencies(value)
        devotion = value.get('reduction') == 'devotion' or (value.get('kind') == 'devotion' and 'color' in value)
        own = (*zone_capabilities, *nonowner_control_quantity_capabilities(value),
               *(('state_query.devotion.current',) if devotion else ()))
        from .live_battlefield_quantity_model import (
            LIVE_BATTLEFIELD_QUANTITY_KIND, OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION, LiveBattlefieldQuantitySpec,
        )

        if (value.get("kind") == LIVE_BATTLEFIELD_QUANTITY_KIND
                and value.get("schema_version") == OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION):
            own = (*own, *LiveBattlefieldQuantitySpec.from_dict(value).capability_dependencies)
        if value.get('schema_version')==6 and {'scope','query','counter_name','exclude_source'}<=set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own=(*own,'quantity_expression.keyword_layer_count')
        if value.get("scope") in ("linked_opponent_hand", "linked_opponent_definition") and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            from .entry_designations import ENTRY_DESIGNATION_CAPABILITY

            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, ENTRY_DESIGNATION_CAPABILITY)
        if value.get("scope") == CharacteristicQuantityScope.SOURCE_LINKED_EXILE.value and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, "zone.exile_until_source_departure.fixed")
        if value.get("scope") == CharacteristicQuantityScope.LINKED_GRAVEYARD_CHARACTERISTIC_COUNT.value and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, "zone.exile.linked_ability_pair")
        if value.get("scope") == CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS.value and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            from .entry_designations import ENTRY_DESIGNATION_CAPABILITY

            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, ENTRY_DESIGNATION_CAPABILITY, CHOSEN_COLOR_DEFINITION_CAPABILITY)
        if value.get("scope") == CharacteristicQuantityScope.CONTROLLER_TRANSFORMED_PERMANENTS.value:
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, "quantity_expression.controlled_transformed_permanents")
        if value.get("scope") == "attacking_defender_zone" and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY)
        if value.get("scope") == "combat_state_basic_land_zone" and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, COMBAT_STATE_BASIC_LAND_COUNT_CAPABILITY)
        if value.get("reduction") == "named_counter_total" and {
            "scope", "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, NAMED_COUNTER_TOTAL_CAPABILITY)
        if value.get("reduction") == CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES.value:
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, DISTINCT_PUBLIC_NAMES_CAPABILITY)
        if value.get('schema_version')==7 and {'scope','query','counter_name','exclude_source'}<=set(value):
            quantity = CharacteristicQuantitySpec.from_dict(value)
            own=(*own,PUBLIC_NAMED_COUNT_CAPABILITY)
            if quantity.scope is CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES:
                own=(*own,NAMED_ATTACHED_EQUIPMENT_CAPABILITY)
        if value.get('schema_version') == 8 and {'scope','query','counter_name','exclude_source'} <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            from .commander_cast_count_model import COMMANDER_CAST_COUNT_CAPABILITY
            own = (*own, COMMANDER_CAST_COUNT_CAPABILITY)
        if value.get("kind") == "public_query_effect_amount":
            from .query_effect_amount_model import source_relative_count_capabilities

            own = (*own, *source_relative_count_capabilities(value))
        own = (*own, *_player_quantity_capabilities(value))
        if (value.get('schema_version')==4 and {'scope','query','counter_name','exclude_source'}<=set(value)
                and type(value['scope']) is str
                and value['scope'] in {'controller_life_total','opponent_poison_counters','attached_object'}):
            if value['scope'] in {'controller_life_total','opponent_poison_counters'}:
                own=(*own,'quantity_expression.current_player_value')
            if value["scope"] == "attached_object":
                own = (*own, "quantity_expression.attached_object_value")
                if value.get("reduction") == "total_counters":
                    from .counter_snapshot import COUNTER_TOTAL_CAPABILITY

                    own = (*own, COUNTER_TOTAL_CAPABILITY)
        scope = value.get("scope")
        if scope == CharacteristicQuantityScope.CONTROLLED_CREATURE_AURAS.value and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, CONTROLLED_CREATURE_AURAS_CAPABILITY)
        if type(scope) is str and scope in {
            CharacteristicQuantityScope.CONTROLLER_GREEN_MANA.value,
            CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA.value,
        } and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, CONTROLLER_GREEN_MANA_CAPABILITY)
        if type(scope) is str and scope in {"opponents_below_half_starting_life", "players_at_or_below_half_starting_life"} and {
            "query", "counter_name", "exclude_source",
        } <= set(value):
            CharacteristicQuantitySpec.from_dict(value)
            own = (*own, "quantity_expression.player_half_starting_life_threshold")
        if value.get('kind') == 'live_battlefield_quantity':
            from .live_battlefield_quantity_model import LiveBattlefieldQuantitySpec
            live = LiveBattlefieldQuantitySpec.from_dict(value)
            own = (*own, *live.capability_dependencies)
        if value.get('kind')=='controller_is_monarch':own=(*own,'variant.monarch.designate')
        from .continuous_conditions import (
            greatest_artifact_mana_value_condition_dependencies, greatest_creature_power_condition_dependencies,
        )
        from .initiative_model import dungeon_status_dependencies
        own = (
            *own, *dungeon_status_dependencies(value), *greatest_creature_power_condition_dependencies(value),
            *greatest_artifact_mana_value_condition_dependencies(value),
        )
        if (value.get('kind')=='controller_has_citys_blessing'
                and {'schema_version','amount','counter_name'}<=set(value)):
            own=(*own,'player.designation.citys_blessing')
        if value.get('kind')=='controller_max_speed':own=(*own,'variant.speed.player')
        if value.get("kind") == "public_power_aggregate_at_least":
            from .continuous_conditions import FixedPublicStateConditionSpec
            from .public_characteristic_aggregate_model import PUBLIC_POWER_THRESHOLD_CAPABILITY

            condition = FixedPublicStateConditionSpec.from_dict(value)
            own = (*own, PUBLIC_POWER_THRESHOLD_CAPABILITY, *condition.aggregate.capability_dependencies)
        if (value.get('origin') == 'public_characteristic_aggregate'
                or value.get('kind') == 'public_characteristic_aggregate' and 'aggregate' in value):
            from .public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec

            aggregate = PublicCharacteristicAggregateSpec.from_dict(value.get('aggregate'))
            own = (*own, *aggregate.capability_dependencies)
        return tuple(sorted({*own, *(cap for child in value.values() for cap in characteristic_quantity_capabilities(child))}))
    if isinstance(value, (list, tuple)):
        return tuple(sorted({cap for child in value for cap in characteristic_quantity_capabilities(child)}))
    return ()


__all__ = [
    "AllCreatureTypesCharacteristicDefinitionSpec",
    "CharacteristicCountKind",
    "CharacteristicFragmentError",
    "CharacteristicQuantityScope",
    "CharacteristicQuantitySpec",
    "ColorlessCharacteristicDefinitionSpec",
    "ConditionalKeywordSpec",
    "DynamicPowerToughnessSpec",
    "PowerToughnessCalculation",
    "QueryCharacteristicModifierSpec",
    "QueryPowerToughnessDefinitionSpec",
]
