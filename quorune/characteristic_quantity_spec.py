"""Cycle-safe public quantity specification model for characteristic modifiers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from .characteristic_fragment_models import (
    CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION, CharacteristicFragmentError, CharacteristicQuantityReduction, CharacteristicQuantityScope,
    DEFINING_EXPERIENCE_COUNT_VERSION, DEFINING_LIFE_SCOPES, DISTINCT_DEMON_NAMES_QUERY, DISTINCT_LAND_NAMES_QUERY,
    LINKED_GRAVEYARD_CHARACTERISTIC_VERSION, LINKED_OPPONENT_CREATURES_QUERY, LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY,
    SOURCE_LINKED_EXILE_QUANTITY_VERSION, _LINKED_OPPONENT_DEFINITION_QUERIES,
)
from .counter_names import CounterStateError, normalized_counter_name
from .native_rules import native as _native_codecs
from .object_predicate import ObjectQueryError, ObjectQuerySpec

@dataclass(frozen=True, slots=True)
class CharacteristicQuantitySpec:
    """One cycle-safe public quantity used by a later-layer modifier."""

    scope: CharacteristicQuantityScope
    query: ObjectQuerySpec | None = None
    counter_name: str | None = None
    exclude_source: bool = False
    exclude_attached_object: bool = False
    schema_version: int = 1
    reduction: CharacteristicQuantityReduction = CharacteristicQuantityReduction.OBJECT_COUNT
    multiplier: int = 1
    offset: int = 0
    terms: tuple["CharacteristicQuantitySpec", ...] = ()
    mana_colors: tuple[str, ...] = ()
    literal_name: str | None = None

    def __post_init__(self) -> None:
        if (self.schema_version == LINKED_GRAVEYARD_CHARACTERISTIC_VERSION
                or self.scope is CharacteristicQuantityScope.LINKED_GRAVEYARD_CHARACTERISTIC_COUNT):
            if (type(self.schema_version) is not int or self.schema_version != LINKED_GRAVEYARD_CHARACTERISTIC_VERSION
                    or self.scope is not CharacteristicQuantityScope.LINKED_GRAVEYARD_CHARACTERISTIC_COUNT
                    or self.query is not None or self.counter_name is not None or self.exclude_source
                    or self.exclude_attached_object or self.terms or self.mana_colors or self.literal_name is not None
                    or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                    or self.multiplier != 1 or self.offset != 0):
                raise CharacteristicFragmentError("Linked graveyard exile requires its exact unscaled card count")
            return
        self._validate_reduction_version()
        self._validate_scope_and_exclusions()
        if self.schema_version == DEFINING_EXPERIENCE_COUNT_VERSION or self.scope is CharacteristicQuantityScope.DEFINING_EXPERIENCE_COUNT:
            if (self.schema_version != DEFINING_EXPERIENCE_COUNT_VERSION
                    or self.scope is not CharacteristicQuantityScope.DEFINING_EXPERIENCE_COUNT
                    or self.query is not None or self.counter_name is not None or self.exclude_source
                    or self.exclude_attached_object or self.terms or self.mana_colors
                    or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                    or self.multiplier != 1 or self.offset != 0):
                raise CharacteristicFragmentError("A defining experience count requires its exact unscaled quantity")
            return
        if (self.schema_version == CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION
                or self.scope is CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS):
            self._validate_chosen_color_definition_count()
            return
        if self.schema_version == SOURCE_LINKED_EXILE_QUANTITY_VERSION or self.scope is CharacteristicQuantityScope.SOURCE_LINKED_EXILE:
            self._validate_source_linked_exile_count()
            return
        if self.schema_version == 12 or self.scope is CharacteristicQuantityScope.LINKED_PLAYER_GRAVEYARD:
            if (
                self.schema_version != 12 or self.scope is not CharacteristicQuantityScope.LINKED_PLAYER_GRAVEYARD
                or self.query is not None or self.counter_name is not None or self.exclude_source
                or self.exclude_attached_object or self.terms or self.mana_colors
                or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                or self.multiplier != 1 or self.offset != 0
            ):
                raise CharacteristicFragmentError("A linked-player graveyard count requires its exact definition quantity")
            return
        if self.schema_version == 11 or self.scope in DEFINING_LIFE_SCOPES:
            if (self.schema_version != 11 or self.scope not in DEFINING_LIFE_SCOPES
                    or self.query is not None or self.counter_name is not None or self.exclude_source
                    or self.exclude_attached_object or self.terms or self.mana_colors
                    or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                    or self.multiplier != 1 or self.offset != 0):
                raise CharacteristicFragmentError("A defining life total requires its exact signed quantity")
            return
        if self.schema_version in {9, 10} or self.scope in {
            CharacteristicQuantityScope.LINKED_OPPONENT_HAND, CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION,
        }:
            self._validate_linked_opponent_quantity()
            return
        if self.scope in {
            CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE,
            CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE,
        }:
            self._validate_combat_land_count()
            return
        if self.schema_version == 8:
            from .commander_cast_count_model import validate_commander_cast_quantity
            try:
                validate_commander_cast_quantity(self)
            except ValueError as exc:
                raise CharacteristicFragmentError(str(exc)) from exc
            return
        if self.scope is CharacteristicQuantityScope.CONTROLLER_COMMANDER_CAST_COUNT:
            raise CharacteristicFragmentError("Commander cast counts require their explicit quantity version")
        if self.schema_version == 7 or self.scope is CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES:
            self._validate_named_count()
        if self.schema_version==5:
            from .public_zone_quantity_model import validate_public_zone_quantity
            try:validate_public_zone_quantity(self)
            except ValueError as exc:raise CharacteristicFragmentError(str(exc)) from exc
            return
        if self.schema_version == 4:
            self._validate_current_value()
            return
        if self.scope in {CharacteristicQuantityScope.CONTROLLER_LIFE_TOTAL,
                CharacteristicQuantityScope.CONTROLLER_TURN_LIFE_LOSS,
                CharacteristicQuantityScope.CONTROLLER_GREEN_MANA,
                CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA,
                CharacteristicQuantityScope.OWNED_COMMANDERS,
                CharacteristicQuantityScope.OPPONENT_POISON_COUNTERS, CharacteristicQuantityScope.ATTACHED_OBJECT,
                CharacteristicQuantityScope.OPPONENTS_BELOW_HALF_STARTING_LIFE,
                CharacteristicQuantityScope.PLAYERS_AT_OR_BELOW_HALF_STARTING_LIFE}:
            raise CharacteristicFragmentError('Current player and attached-object values require version 4')
        if self.scope in {CharacteristicQuantityScope.CONTROLLER_TRANSFORMED_PERMANENTS,
                          CharacteristicQuantityScope.CONTROLLED_CREATURE_AURAS}:
            raise CharacteristicFragmentError("Current battlefield counts require version 4")
        if self.schema_version == 3:
            self._validate_sum_terms()
            return
        if self.terms or self.reduction is CharacteristicQuantityReduction.SUM_QUANTITIES:
            raise CharacteristicFragmentError("Only an explicit quantity-sum version carries terms")
        if self.scope is CharacteristicQuantityScope.CONTROLLER_OPPONENT_COUNT:
            if (self.schema_version!=2 or self.query is not None or self.counter_name is not None
                    or self.exclude_source or self.exclude_attached_object
                    or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT):
                raise CharacteristicFragmentError('Opponent counts require a versioned public-roster quantity')
            return
        if self.scope is CharacteristicQuantityScope.SOURCE_COUNTER:
            self._validate_source_counter()
            return
        self._validate_object_query()

    def _validate_linked_opponent_quantity(self) -> None:
        hand = self.scope is CharacteristicQuantityScope.LINKED_OPPONENT_HAND
        if hand:
            valid = (self.schema_version, self.query, self.offset) == (9, None, 0)
        else:
            valid = (
                self.scope is CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION
                and self.schema_version == 10 and self.query in _LINKED_OPPONENT_DEFINITION_QUERIES
                and self.offset == int(self.query in (
                    LINKED_OPPONENT_CREATURES_QUERY, LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY,
                ))
            )
        if (not valid or self.counter_name is not None or self.exclude_source or self.exclude_attached_object
                or self.terms or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                or self.multiplier != 1):
            raise CharacteristicFragmentError("A linked opponent quantity requires its exact selected-player read")

    def _validate_combat_land_count(self) -> None:
        subtypes = ()
        if self.scope is CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE:
            from .basic_land_types import BASIC_LAND_MANA

            subtypes = self.query.subtypes_any if isinstance(self.query, ObjectQuerySpec) else ()
            if len(subtypes) != 1 or subtypes[0] not in BASIC_LAND_MANA:
                raise CharacteristicFragmentError("A combat-state land count requires one basic land subtype")
        if (
            self.schema_version != 2
            or self.query != ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_any=subtypes)
            or self.counter_name is not None
            or self.exclude_source
            or self.exclude_attached_object
            or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
            or self.multiplier != 1
            or self.offset != 0
            or self.terms
        ):
            raise CharacteristicFragmentError("An attacking defender quantity requires the closed current land count")

    def _validate_source_linked_exile_count(self) -> None:
        if (
            self.schema_version != SOURCE_LINKED_EXILE_QUANTITY_VERSION
            or self.scope is not CharacteristicQuantityScope.SOURCE_LINKED_EXILE
            or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
            or self.query is not None or self.counter_name is not None or self.exclude_source
            or self.exclude_attached_object or self.terms or self.mana_colors
            or self.multiplier != 1 or self.offset != 0
        ):
            raise CharacteristicFragmentError("Source-linked exile needs its exact unscaled current card count")

    def _validate_chosen_color_definition_count(self) -> None:
        if (
            self.schema_version != CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION
            or self.scope is not CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS
            or self.query is not None or self.counter_name is not None or self.terms
            or self.exclude_source or self.exclude_attached_object
            or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
            or self.multiplier != 1 or self.offset != 0
        ):
            raise CharacteristicFragmentError("A chosen-color definition counts the complete opposing public set")

    def _validate_reduction_version(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {
            1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, SOURCE_LINKED_EXILE_QUANTITY_VERSION,
            CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION, DEFINING_EXPERIENCE_COUNT_VERSION,
        }:
            raise CharacteristicFragmentError(
                "Unsupported characteristic quantity schema version"
            )
        if (self.literal_name is not None) != (self.schema_version == 7):
            raise CharacteristicFragmentError("Literal names require their public count version")
        if not isinstance(self.reduction, CharacteristicQuantityReduction) or (
            self.schema_version == 1 and (self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT or self.multiplier != 1 or self.offset != 0)
        ):
            raise CharacteristicFragmentError("Characteristic reduction requires its explicit versioned vocabulary")
        if self.reduction is CharacteristicQuantityReduction.MAXIMUM_ZONE_SIZE and self.schema_version!=5:
            raise CharacteristicFragmentError('Zone maxima require their explicit zone-cardinality version')
        if self.reduction is CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES and (
            self.schema_version != 2 or self.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or self.query not in (DISTINCT_LAND_NAMES_QUERY, DISTINCT_DEMON_NAMES_QUERY)
            or self.exclude_source or self.exclude_attached_object
        ):
            raise CharacteristicFragmentError("Distinct names require a reviewed controlled battlefield query")
        if type(self.multiplier) is not int or self.multiplier < 1 or type(self.offset) is not int or self.offset < 0:
            raise CharacteristicFragmentError("Characteristic reduction arithmetic requires positive multiplier and nonnegative fixed offset")
        if self.reduction in {CharacteristicQuantityReduction.COLORED_MANA_SYMBOLS, CharacteristicQuantityReduction.DEVOTION}:
            from .mana_symbol_counts import valid_symbol_references

            if not valid_symbol_references(
                self.mana_colors, devotion=self.reduction is CharacteristicQuantityReduction.DEVOTION
            ):
                raise CharacteristicFragmentError("Expected one symbol reference or canonical devotion colors")
            object.__setattr__(self, "mana_colors", tuple(self.mana_colors))
        elif self.mana_colors:
            raise CharacteristicFragmentError("Only colored symbol reductions carry mana colors")

    def _validate_named_count(self) -> None:
        name = self.literal_name
        if (type(name) is not str or not name or name != " ".join(name.split())
                or any(ord(character) < 32 for character in name)):
            raise CharacteristicFragmentError("A named count requires one canonical literal name")
        if self.scope is CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES:
            if (self.schema_version != 7 or self.query != ObjectQuerySpec(
                    zones=("battlefield",), types_all=("artifact",), subtypes_all=("equipment",))
                    or self.exclude_source or self.exclude_attached_object or self.counter_name is not None
                    or self.terms or self.multiplier != 1 or self.offset != 0
                    or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT):
                raise CharacteristicFragmentError("Named attached Equipment requires its exact battlefield count")
            return
        query = self.query
        if (not isinstance(query, ObjectQuerySpec) or query.zones not in {("battlefield",), ("graveyard",)}
                or self.scope not in {CharacteristicQuantityScope.CONTROLLER_ZONE,
                    CharacteristicQuantityScope.OPPONENT_ZONES, CharacteristicQuantityScope.ALL_ZONES}
                or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                or self.exclude_attached_object):
            raise CharacteristicFragmentError("Named counts require one public battlefield or graveyard collection")
        if query != ObjectQuerySpec(zones=query.zones, types_all=query.types_all, types_any=query.types_any,
                token=False if query.zones == ("graveyard",) else query.token):
            raise CharacteristicFragmentError("Named counts require a closed type filter and a card-only graveyard")

    def _validate_current_value(self) -> None:
        if (self.query is not None or self.counter_name is not None or self.exclude_source
                or self.exclude_attached_object or self.terms or self.mana_colors
                or self.multiplier != 1 or self.offset != 0):
            raise CharacteristicFragmentError('Current values require one unscaled closed public reference')
        if self.scope in {CharacteristicQuantityScope.CONTROLLER_LIFE_TOTAL,
                CharacteristicQuantityScope.CONTROLLER_TURN_LIFE_LOSS,
                CharacteristicQuantityScope.CONTROLLER_GREEN_MANA,
                CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA,
                CharacteristicQuantityScope.OPPONENT_POISON_COUNTERS,
                CharacteristicQuantityScope.OPPONENTS_BELOW_HALF_STARTING_LIFE,
                CharacteristicQuantityScope.PLAYERS_AT_OR_BELOW_HALF_STARTING_LIFE}:
            if self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT:
                raise CharacteristicFragmentError('Player values cannot carry an object reduction')
        elif self.scope in {CharacteristicQuantityScope.CONTROLLER_TRANSFORMED_PERMANENTS,
                            CharacteristicQuantityScope.CONTROLLED_CREATURE_AURAS}:
            if self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT:
                raise CharacteristicFragmentError("A current battlefield count requires an unscaled object count")
        elif self.scope is CharacteristicQuantityScope.OWNED_COMMANDERS:
            if self.reduction is not CharacteristicQuantityReduction.MAXIMUM_MANA_VALUE:
                raise CharacteristicFragmentError("Owned commanders require their greatest mana value")
        elif self.scope is CharacteristicQuantityScope.ATTACHED_OBJECT:
            if self.reduction not in {CharacteristicQuantityReduction.DISTINCT_COLORS,
                                      CharacteristicQuantityReduction.MAXIMUM_MANA_VALUE,
                                      CharacteristicQuantityReduction.TOTAL_COUNTERS}:
                raise CharacteristicFragmentError("Attached-object values require colors, mana value, or counters")
        else:
            raise CharacteristicFragmentError('Version 4 reserves its explicit current-value scopes')

    def _validate_scope_and_exclusions(self) -> None:
        if not isinstance(self.scope, CharacteristicQuantityScope):
            raise CharacteristicFragmentError(
                "Unsupported characteristic quantity scope"
            )
        if type(self.exclude_source) is not bool:
            raise CharacteristicFragmentError(
                "Characteristic quantity source exclusion must be boolean"
            )
        if type(self.exclude_attached_object) is not bool:
            raise CharacteristicFragmentError(
                "Characteristic quantity attached-object exclusion must be boolean"
            )
        if self.exclude_source and self.exclude_attached_object:
            raise CharacteristicFragmentError(
                "Characteristic quantities cannot exclude two relative objects"
            )

    def _validate_sum_terms(self) -> None:
        invalid_leaf = any(
            not isinstance(term, CharacteristicQuantitySpec)
            or term.schema_version not in {1, 2}
            or term.scope is CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE
            or (term.query is not None and term.query.zones == ("hand",))
            for term in self.terms
        )
        if (
            self.reduction is not CharacteristicQuantityReduction.SUM_QUANTITIES
            or self.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or self.query is not None or self.counter_name is not None
            or self.exclude_source or self.exclude_attached_object
            or len(self.terms) != 2 or invalid_leaf
        ):
            raise CharacteristicFragmentError("Quantity sums require exactly two closed nonhidden leaf quantities")
        object.__setattr__(self, "terms", tuple(self.terms))

    def _validate_source_counter(self) -> None:
        if self.reduction is CharacteristicQuantityReduction.TOTAL_COUNTERS:
            if (self.schema_version != 2 or self.counter_name is not None or self.query is not None
                    or self.exclude_source or self.exclude_attached_object):
                raise CharacteristicFragmentError('Source total counters require their explicit public reduction')
            return
        if (
            type(self.counter_name) is not str or not self.counter_name.strip()
            or self.query is not None or self.exclude_source
            or self.exclude_attached_object or self.schema_version not in {1, 2}
            or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
        ):
            raise CharacteristicFragmentError("Source-counter quantities require only one counter name")
        try:
            counter_name = normalized_counter_name(self.counter_name)
        except CounterStateError as exc:
            raise CharacteristicFragmentError(str(exc)) from exc
        object.__setattr__(self, "counter_name", counter_name)

    def _allows_nonartifact_noncolor_count(self, query: ObjectQuerySpec) -> bool:
        return (
            self.schema_version == 2
            and self.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
            and self.reduction is CharacteristicQuantityReduction.OBJECT_COUNT
            and self.multiplier == 1 and self.offset == 0
            and not self.exclude_source and not self.exclude_attached_object
            and len(query.colors_none) == 1
            and query == ObjectQuerySpec(
                zones=("battlefield",), types_all=("creature",), excluded_types=("artifact",),
                colors_none=query.colors_none,
            )
        )

    def _is_commander_mana_maximum(self, query: ObjectQuerySpec) -> bool:
        return (
            self.schema_version == 2 and self.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
            and self.reduction is CharacteristicQuantityReduction.MAXIMUM_MANA_VALUE
            and query == ObjectQuerySpec(zones=("battlefield",), commander=True)
            and not self.exclude_source and not self.exclude_attached_object
            and self.multiplier == 1 and self.offset == 0
        )

    def _validate_object_query(self) -> None:
        if self.reduction is CharacteristicQuantityReduction.NAMED_COUNTER_TOTAL:
            query = self.query
            controlled_creature_or_land = (
                self.counter_name == "+1/+1" and isinstance(query, ObjectQuerySpec)
                and query.types_all in {("creature",), ("land",)}
                and query == ObjectQuerySpec(zones=("battlefield",), types_all=query.types_all)
            )
            controlled_saga = (
                self.counter_name == "lore" and not self.exclude_source
                and query == ObjectQuerySpec(zones=("battlefield",), subtypes_any=("saga",))
            )
            if (
                self.schema_version != 2
                or self.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
                or self.exclude_attached_object
                or self.multiplier != 1
                or self.offset != 0
                or not (controlled_creature_or_land or controlled_saga)
            ):
                raise CharacteristicFragmentError(
                    "Named counter totals require a closed controlled permanent query"
                )
            return
        if self.reduction is CharacteristicQuantityReduction.TOTAL_COUNTERS and (
                not isinstance(self.query, ObjectQuerySpec) or self.query.zones != ('battlefield',)):
            raise CharacteristicFragmentError('Total counters require current public battlefield objects')
        if self.counter_name is not None or not isinstance(
            self.query, ObjectQuerySpec
        ):
            raise CharacteristicFragmentError(
                "Object quantities require one typed object query"
            )
        query = self.query
        if self.schema_version == 6 and (
                query.zones != ('battlefield',) or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                or self.multiplier != 1 or self.offset != 0 or self.scope not in {
                    CharacteristicQuantityScope.CONTROLLER_ZONE, CharacteristicQuantityScope.OPPONENT_ZONES,
                    CharacteristicQuantityScope.ALL_ZONES} or query.numeric_characteristic is not None
                or query.any_of or query.state_predicate is not None):
            raise CharacteristicFragmentError('Keyword-layer quantities require one closed battlefield object count')
        if self.reduction is CharacteristicQuantityReduction.DEVOTION and (
            self.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or query != ObjectQuerySpec(zones=('battlefield',))
            or self.exclude_source or self.exclude_attached_object
        ):
            raise CharacteristicFragmentError('Devotion requires the complete controlled permanent domain')
        if self.scope is CharacteristicQuantityScope.ATTACHED_TO_RECIPIENT and (
            self.schema_version != 2 or self.exclude_source or self.exclude_attached_object
            or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
        ):
            raise CharacteristicFragmentError('Recipient attachment counts require their versioned fixed query')
        if self.schema_version == 2 and (
            query.state_predicate is not None
            or query.tapped is not None or query.minimum_color_count is not None
            or query.excluded_controllers
        ):
            raise CharacteristicFragmentError("Collection reductions require a closed layer-5 public query")
        if query.zones == ('hand',) and self.schema_version == 2 and (
                query != ObjectQuerySpec(zones=('hand',))
                or self.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
                or self.reduction is not CharacteristicQuantityReduction.OBJECT_COUNT
                or self.exclude_source or self.exclude_attached_object):
            raise CharacteristicFragmentError('Hand arithmetic exposes only the unfiltered controller hand size')
        if self.reduction is CharacteristicQuantityReduction.DISTINCT_CARD_TYPES and (
            query.zones != ("graveyard",) or query.token is not False
        ):
            raise CharacteristicFragmentError("Distinct graveyard card types require the card-only domain")
        if self.reduction is CharacteristicQuantityReduction.DISTINCT_BASIC_LAND_TYPES and (
            query.zones != ("battlefield",) or query.types_all != ("land",)
        ):
            raise CharacteristicFragmentError("Basic land type reduction requires current battlefield lands")
        if (
            len(query.zones) != 1
            or query.zones[0] not in {"battlefield", "graveyard", "hand"}
            or query.owner is not None
            or (query.commander is not None and not self._is_commander_mana_maximum(query))
            or query.controller is not None
            or query.exclude_ref is not None
            or query.known_to_actor is not None
            or (query.keywords_all and self.schema_version != 6)
            or (query.colors_none and not self._allows_nonartifact_noncolor_count(query))
            or (query.keywords_none and self.schema_version != 6)
            or query.numeric_characteristic is not None
            or (query.any_of and any(part.exclude_ref is not None for part in query.any_of))
            or query.include_phased_out
        ):
            raise CharacteristicFragmentError(
                "Characteristic quantities require one closed public zone query"
            )
        if query.zones == ("hand",) and any(
            (
                query.types_all,
                query.types_any,
                query.excluded_types,
                query.subtypes_all,
                query.subtypes_any,
                query.excluded_subtypes,
                query.supertypes_all,
                query.colors_all,
                query.colors_any,
                query.colorless is not None,
                query.token is not None,
            )
        ):
            raise CharacteristicFragmentError(
                "Hand quantities expose only the raw controller hand size"
            )
        if (
            self.scope is CharacteristicQuantityScope.ATTACHED_TO_SOURCE
            and query.zones != ("battlefield",)
        ):
            raise CharacteristicFragmentError(
                "Attachment quantities require a battlefield query"
            )
        allowed_zones = {
            CharacteristicQuantityScope.CONTROLLER_ZONE: {
                "battlefield",
                "graveyard",
                "hand",
            },
            CharacteristicQuantityScope.OPPONENT_ZONES: {
                "battlefield",
                "graveyard",
            },
            CharacteristicQuantityScope.ALL_ZONES: {
                "battlefield",
                "graveyard",
            },
            CharacteristicQuantityScope.ATTACHED_TO_SOURCE: {"battlefield"},
            CharacteristicQuantityScope.ATTACHED_TO_RECIPIENT: {"battlefield"},
            CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES: {"battlefield"},
        }
        if query.zones[0] not in allowed_zones[self.scope]:
            raise CharacteristicFragmentError(
                "Characteristic quantity scope does not support that zone"
            )
        if self.exclude_source and query.zones == ("hand",):
            raise CharacteristicFragmentError(
                "Source exclusion is unsupported for hidden hand quantities"
            )
        if self.exclude_attached_object and query.zones != ("battlefield",):
            raise CharacteristicFragmentError(
                "Attached-object exclusion requires a battlefield quantity"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scope": self.scope.value,
            "query": self.query.to_dict() if self.query is not None else None,
            "counter_name": self.counter_name,
            "exclude_source": self.exclude_source,
            "exclude_attached_object": self.exclude_attached_object,
            **({"reduction": self.reduction.value, "multiplier": self.multiplier, "offset": self.offset,
                "mana_colors": list(self.mana_colors)} if self.schema_version in {2, 3, 4, 5, 6, 7, 8, 9, 10} else {}),
            **({"terms": [term.to_dict() for term in self.terms]} if self.schema_version == 3 else {}),
            **({"literal_name": self.literal_name} if self.schema_version == 7 else {}),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "CharacteristicQuantitySpec":
        expected = {
            "schema_version",
            "scope",
            "query",
            "counter_name",
            "exclude_source",
        }
        extended = {*expected, "exclude_attached_object"}
        reduced = {*extended, "reduction", "multiplier", "offset", "mana_colors"}
        if not isinstance(value, Mapping) or frozenset(value) not in {
            frozenset(expected),
            frozenset(extended),
            frozenset(reduced),
            frozenset({*reduced, "terms"}),
            frozenset({*reduced, "literal_name"}),
        }:
            raise CharacteristicFragmentError(
                "Characteristic quantities have a closed schema"
            )
        version = value.get("schema_version")
        if type(version) is not int:
            raise CharacteristicFragmentError("Characteristic quantity schema version must be an integer")
        if version == 11 and set(value) != extended:
            raise CharacteristicFragmentError("Defining life totals have a closed version-eleven schema")
        if version == 12 and set(value) != extended:
            raise CharacteristicFragmentError("Linked-player graveyard definitions have a closed version-twelve schema")
        if version == SOURCE_LINKED_EXILE_QUANTITY_VERSION and set(value) != extended:
            raise CharacteristicFragmentError("Source-linked exile quantities have a closed version-thirteen schema")
        if version == CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION and set(value) != extended:
            raise CharacteristicFragmentError("Chosen-color definitions require their complete versioned quantity")
        if version == DEFINING_EXPERIENCE_COUNT_VERSION and set(value) != extended:
            raise CharacteristicFragmentError("Experience definitions require their exact versioned quantity")
        if version == LINKED_GRAVEYARD_CHARACTERISTIC_VERSION and set(value) != extended:
            raise CharacteristicFragmentError("Linked graveyard exile requires its exact versioned quantity")
        if ((version in {2, 3, 4, 5, 6, 7, 8, 9, 10}) != ("reduction" in value)
                or (version == 3) != ("terms" in value) or (version == 7) != ("literal_name" in value)):
            raise CharacteristicFragmentError("Characteristic reduction fields must match their version")
        try:
            scope = CharacteristicQuantityScope(value["scope"])
            reduction = CharacteristicQuantityReduction(value.get("reduction", "object_count"))
            raw_terms = value.get("terms", ())
            if not isinstance(raw_terms, (tuple, list)):
                raise TypeError("Quantity sum terms must be an array")
            if raw_terms and (len(raw_terms) != 2 or any(not isinstance(term, Mapping) or term.get("schema_version") not in {1, 2} for term in raw_terms)):
                raise ValueError("Quantity sums decode exactly two leaf terms")
            terms = tuple(cls.from_dict(term) for term in raw_terms)
            mana_colors = value.get("mana_colors", ())
            if not isinstance(mana_colors, (list, tuple)):
                raise TypeError("Quantity mana colors must be an array")
            query = (
                ObjectQuerySpec.from_dict(value["query"])
                if value["query"] is not None
                else None
            )
        except (TypeError, ValueError, ObjectQueryError) as exc:
            raise CharacteristicFragmentError(
                "Characteristic quantity vocabulary is unsupported"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            scope=scope,
            query=query,
            counter_name=value["counter_name"],
            exclude_source=value["exclude_source"],
            exclude_attached_object=value.get(
                "exclude_attached_object", False
            ),
            reduction=reduction,
            multiplier=value.get("multiplier", 1),
            offset=value.get("offset", 0),
            terms=terms,
            mana_colors=tuple(mana_colors),
            literal_name=value.get("literal_name"),
        )

__all__ = [CharacteristicQuantitySpec]
