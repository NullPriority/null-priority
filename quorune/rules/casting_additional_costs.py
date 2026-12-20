from __future__ import annotations

"""Typed nonmana casting-cost descriptors and candidate queries."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, Protocol

from ..characteristic_read_frames import characteristic_read_frame
from ..continuous_effect_model import Layer
from ..additional_cost_vocabulary import (
    DISCARD_ONE_COST,
    EXILE_ONE_FROM_BATTLEFIELD_COST,
    EXILE_ONE_FROM_GRAVEYARD_COST,
    EXILE_ONE_FROM_HAND_COST,
    FIXED_ZONE_CHANGE_COST_CONTRACTS,
    FIXED_ZONE_CHANGE_COST_OPERATIONS,
    RETURN_ONE_TO_OWNER_HAND_COST,
    SACRIFICE_COST_KIND,
    SACRIFICE_ONE_COST,
    ZONE_CHANGE_COST_KIND,
)
from .game_numbers import nonnegative_integer
from .named_sacrifice_cost_model import (
    NAMED_SACRIFICE_COST_VERSION, NAMED_SACRIFICE_NAME_FIELD, validate_named_sacrifice_cost,
)
from ..object_predicate import ObjectQuerySpec
from ..qualified_return_cost_model import QUALIFIED_RETURN_COST_VERSION, validate_qualified_return_cost
from ..keyword_sacrifice_cost_model import KEYWORD_SACRIFICE_COST_VERSION, validate_keyword_sacrifice_cost
from ..sacrifice_union_model import SacrificePredicateUnion, validate_sacrifice_union_variant
from ..object_query import object_query_result, query_objects
from .island_pair_discard_cost import (
    ISLAND_PAIR_DISCARD_FIELD, ISLAND_PAIR_DISCARD_VERSION, validate_island_pair_discard_cost,
)


class AdditionalCostError(ValueError):
    """A casting additional-cost descriptor or selection is malformed."""


class AdditionalCostQueryHost(Protocol):
    state: Any

    def _effective_card_data(
        self, card: Any, *, maximum_layer: Layer | None = None,
    ) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


_FIXED_COUNTER_FIELDS = frozenset(
    {
        "schema_version",
        "kind",
        "counter",
        "amount",
        "choice_field",
        "predicate",
    }
)
_FIXED_SACRIFICE_FIELDS = frozenset(
    {
        "schema_version",
        "kind",
        "count",
        "choice_field",
        "predicate",
    }
)
_FIXED_ZONE_CHANGE_FIELDS = frozenset(
    {
        "schema_version",
        "kind",
        "operation",
        "count",
        "choice_field",
        "predicate",
    }
)
_FIXED_COMBAT_RETURN_FIELDS = _FIXED_ZONE_CHANGE_FIELDS | {
    "unblocked_attacker"
}
_ANNOUNCED_ZONE_CHANGE_FIELDS = (_FIXED_ZONE_CHANGE_FIELDS - {'count'}) | {'count_parameter'}
_FIXED_UNION_ZONE_CHANGE_FIELDS = _FIXED_ZONE_CHANGE_FIELDS | {'predicate_union'}
_FIXED_ISLAND_PAIR_FIELDS = _FIXED_ZONE_CHANGE_FIELDS | {ISLAND_PAIR_DISCARD_FIELD}
_FIXED_NAMED_ZONE_CHANGE_FIELDS = _FIXED_ZONE_CHANGE_FIELDS | {NAMED_SACRIFICE_NAME_FIELD}
ANNOUNCED_X_EXILE_CAPABILITY = 'casting.additional_cost.announced_x_graveyard_exile'
ANNOUNCED_X_DISCARD_CAPABILITY = 'casting.additional_cost.announced_x_hand_discard'
ANNOUNCED_X_LIFE_CAPABILITY = 'casting.additional_cost.announced_x_life'
ANNOUNCED_X_SACRIFICE_CAPABILITY = "casting.additional_cost.announced_creature_sacrifice"


def valid_announced_x(value: Any, minimum: int = 0) -> bool:
    """Shared scalar domain. Only the caller knows whether omission is legal."""
    return nonnegative_integer(minimum) and nonnegative_integer(value) and value >= minimum


@dataclass(frozen=True, slots=True)
class CostXBinding:
    """One cost declaration. Keep omission distinct from a choice of zero."""

    value: int | None

    def __post_init__(self):
        if self.value is not None and not valid_announced_x(self.value):
            raise AdditionalCostError("Additional-cost X must be a nonnegative integer")

    @classmethod
    def controller_choice(cls, value: Any, *, required: bool, minimum: int = 0):
        """Only a compiled controller-chosen price authorizes a declaration."""
        if type(required) is not bool:
            raise AdditionalCostError("Unknown X choice policy")
        if not required:
            return None
        if not valid_announced_x(value, minimum):
            raise AdditionalCostError("Missing or out-of-range X")
        return cls(value)

    @property
    def declared(self) -> int:
        return 0 if self.value is None else self.value

    def matches(self, candidate: Any) -> bool:
        # Equality alone would accept True and 1.0 for an announcement of 1.
        return type(candidate) is type(self.value) and candidate == self.value


def announced_cost_x(value: Any) -> int:
    """Resolve the one declared integer parameter; absent means zero."""
    return CostXBinding(value).declared


_PERMANENT_CARD_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)
_CARD_TYPES = _PERMANENT_CARD_TYPES | frozenset(
    {"instant", "kindred", "sorcery"}
)


def _unbound_creature_you_control_query() -> ObjectQuerySpec:
    return ObjectQuerySpec(
        zones=("battlefield",),
        controller="$actor",
        types_all=("creature",),
        known_to_actor=True,
    )


def _unbound_permanent_you_control_query(
    types_any: tuple[str, ...] = (),
) -> ObjectQuerySpec:
    return ObjectQuerySpec(
        zones=("battlefield",),
        controller="$actor",
        types_any=types_any,
        known_to_actor=True,
    )


@dataclass(frozen=True, slots=True)
class FixedCounterPlacementAdditionalCost:
    """Place fixed counters on one chosen controlled creature as a cost."""

    counter_name: str
    amount: int
    choice_field: str
    predicate: ObjectQuerySpec
    schema_version: int = 1
    kind: str = "counter_placement"

    def __post_init__(self) -> None:
        if type(self.counter_name) is not str:
            raise AdditionalCostError(
                "Counter additional costs require a counter name"
            )
        normalized = " ".join(self.counter_name.casefold().split())
        if type(self.schema_version) is not int or self.schema_version not in {1, 2}:
            raise AdditionalCostError(
                "Counter additional-cost schema version is unsupported"
            )
        if self.schema_version == 2:
            from .blight_model import BLIGHT_COUNTER

            if normalized != BLIGHT_COUNTER or self.choice_field != "counter_cost_card":
                raise AdditionalCostError("A Blight casting cost requires its exact counter and choice field")
        if self.kind != "counter_placement":
            raise AdditionalCostError(
                "Counter additional-cost kind is unsupported"
            )
        if not normalized:
            raise AdditionalCostError(
                "Counter additional costs require a counter name"
            )
        if type(self.amount) is not int or self.amount <= 0:
            raise AdditionalCostError(
                "Counter additional-cost amount must be a positive integer"
            )
        if type(self.choice_field) is not str or (
            not self.choice_field
            or self.choice_field != self.choice_field.strip()
        ):
            raise AdditionalCostError(
                "Counter additional costs require a canonical choice field"
            )
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise AdditionalCostError(
                "Counter additional costs require a typed object predicate"
            )
        if self.predicate != _unbound_creature_you_control_query():
            raise AdditionalCostError(
                "Counter additional-cost predicate is outside the closed family"
            )
        object.__setattr__(self, "counter_name", normalized)

    @classmethod
    def from_descriptor(
        cls, value: Mapping[str, Any]
    ) -> "FixedCounterPlacementAdditionalCost":
        if not isinstance(value, Mapping) or set(value) != _FIXED_COUNTER_FIELDS:
            raise AdditionalCostError(
                "Counter additional-cost descriptor fields are closed"
            )
        try:
            predicate = ObjectQuerySpec.from_dict(value["predicate"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AdditionalCostError(
                "Counter additional-cost predicate is malformed"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=value["kind"],
            counter_name=value["counter"],
            amount=value["amount"],
            choice_field=value["choice_field"],
            predicate=predicate,
        )

    def to_descriptor(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind,
            "counter": self.counter_name,
            "amount": self.amount,
            "choice_field": self.choice_field,
            "predicate": self.predicate.to_dict(),
        }

    def bound_predicate(self, actor: str) -> ObjectQuerySpec:
        if type(actor) is not str or not actor:
            raise AdditionalCostError(
                "Counter additional-cost actor must be nonempty"
            )
        return replace(self.predicate, controller=actor)


@dataclass(frozen=True, slots=True)
class FixedSacrificeAdditionalCost:
    """Sacrifice exactly one controlled permanent matching a closed query."""

    choice_field: str
    predicate: ObjectQuerySpec
    schema_version: int = 1
    kind: str = SACRIFICE_COST_KIND
    count: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AdditionalCostError(
                "Sacrifice additional-cost schema version is unsupported"
            )
        if self.kind != SACRIFICE_COST_KIND:
            raise AdditionalCostError(
                "Sacrifice additional-cost kind is unsupported"
            )
        if type(self.count) is not int or self.count != 1:
            raise AdditionalCostError(
                "Fixed sacrifice additional costs require exactly one object"
            )
        if self.choice_field != "sacrifice_cards":
            raise AdditionalCostError(
                "Sacrifice additional costs require the canonical choice field"
            )
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise AdditionalCostError(
                "Sacrifice additional costs require a typed object predicate"
            )
        expected = _unbound_permanent_you_control_query(
            self.predicate.types_any
        )
        if self.predicate != expected:
            raise AdditionalCostError(
                "Sacrifice additional-cost predicate is outside the closed family"
            )
        if not set(self.predicate.types_any).issubset(_PERMANENT_CARD_TYPES):
            raise AdditionalCostError(
                "Sacrifice additional-cost types must be permanent card types"
            )
        if len(self.predicate.types_any) > 2:
            raise AdditionalCostError(
                "Sacrifice additional costs support at most two permanent types"
            )

    @classmethod
    def from_descriptor(
        cls, value: Mapping[str, Any]
    ) -> "FixedSacrificeAdditionalCost":
        if not isinstance(value, Mapping) or set(value) != _FIXED_SACRIFICE_FIELDS:
            raise AdditionalCostError(
                "Sacrifice additional-cost descriptor fields are closed"
            )
        try:
            predicate = ObjectQuerySpec.from_dict(value["predicate"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AdditionalCostError(
                "Sacrifice additional-cost predicate is malformed"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=value["kind"],
            count=value["count"],
            choice_field=value["choice_field"],
            predicate=predicate,
        )

    def to_descriptor(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind,
            "count": self.count,
            "choice_field": self.choice_field,
            "predicate": self.predicate.to_dict(),
        }

    def bound_predicate(self, actor: str) -> ObjectQuerySpec:
        if type(actor) is not str or not actor:
            raise AdditionalCostError(
                "Sacrifice additional-cost actor must be nonempty"
            )
        return replace(self.predicate, controller=actor)


def _validate_announced_zone_cost(cost):
    if cost.operation == SACRIFICE_ONE_COST:
        if (cost.count is not None or cost.count_parameter != "x" or cost.unblocked_attacker
                or cost.predicate != controlled_creature_sacrifice_predicate()):
            raise AdditionalCostError("Declared-X sacrifice requires controlled creatures")
        return
    if (cost.count is not None or cost.count_parameter!='x' or cost.unblocked_attacker
            or cost.operation not in {EXILE_ONE_FROM_GRAVEYARD_COST,DISCARD_ONE_COST}):
        raise AdditionalCostError('Declared-X zone costs require one owned graveyard exile or hand discard parameter')
    if cost.operation==DISCARD_ONE_COST and cost.predicate not in tuple(
            ObjectQuerySpec(zones=('hand',),owner='$actor',known_to_actor=True,types_all=types)
            for types in ((),('creature',),('land',))):
        raise AdditionalCostError('Declared-X hand discard requires unrestricted, creature or land cards')


COLOR_RETURN_ADDITIONAL_COST_CAPABILITY = "casting.additional_cost.zone_change.fixed_color_return"
COLOR_RETURN_SCHEMA_VERSION = 6


def _validate_color_return_cost(cost) -> None:
    colors = cost.predicate.colors_all
    if (cost.operation != RETURN_ONE_TO_OWNER_HAND_COST or cost.unblocked_attacker
        or len(colors) != 1 or colors[0] not in frozenset("WUBRG")
        or cost.predicate != ObjectQuerySpec(zones=("battlefield",), controller="$actor",
            known_to_actor=True, types_all=("creature",), colors_all=colors)):
        raise AdditionalCostError("Color return requires one current color of controlled creature")


DAMAGE_QUALIFIED_SACRIFICE_VERSION = 9
DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY = "casting.additional_cost.zone_change.damage_dealt_sacrifice"
CAST_COPY_SACRIFICE_PRICE_VERSION = 10
NONLAND_SACRIFICE_PRICE_VERSION = 12


def damage_qualified_sacrifice_predicate() -> ObjectQuerySpec:
    return controlled_creature_sacrifice_predicate()


def controlled_creature_sacrifice_predicate() -> ObjectQuerySpec:
    return ObjectQuerySpec(zones=("battlefield",), controller="$actor", known_to_actor=True,
                           types_all=("creature",))


def _validate_zone_change_cardinality(cost) -> None:
    if cost.schema_version == 3:
        _validate_announced_zone_cost(cost)
        return
    if cost.schema_version == CAST_COPY_SACRIFICE_PRICE_VERSION:
        if (cost.operation != SACRIFICE_ONE_COST or cost.count_parameter is not None
                or type(cost.count) is not int or cost.count < 1 or cost.unblocked_attacker is not False
                or cost.predicate != damage_qualified_sacrifice_predicate()):
            raise AdditionalCostError("Cast-linked copy prices need a positive number of controlled creatures")
        return
    if cost.schema_version == NONLAND_SACRIFICE_PRICE_VERSION:
        expected_nonland = ObjectQuerySpec(
            zones=("battlefield",), controller="$actor", excluded_types=("land",), known_to_actor=True,
        )
        if (cost.operation != SACRIFICE_ONE_COST or cost.count_parameter is not None
                or type(cost.count) is not int or cost.count < 1 or cost.unblocked_attacker is not False
                or cost.predicate != expected_nonland):
            raise AdditionalCostError("Nonland sacrifice credit prices need a positive number of nonland permanents")
        return
    if cost.count_parameter is not None or type(cost.count) is not int or not 1 <= cost.count <= 99:
        raise AdditionalCostError("Fixed zone-change additional costs require 1-99 objects")


def _validate_damage_qualified_sacrifice(cost) -> None:
    if (cost.operation != SACRIFICE_ONE_COST or cost.count != 1 or cost.unblocked_attacker is not False
            or cost.predicate != damage_qualified_sacrifice_predicate()):
        raise AdditionalCostError("Damage-qualified sacrifice requires one controlled creature")


def _damage_qualified_sacrifice_candidates(host, actor, rows):
    from ..target_history import TargetDamageHistoryKind, TargetDamageHistorySpec, target_damage_history_matches

    history = TargetDamageHistorySpec(TargetDamageHistoryKind.DEALT_DAMAGE)
    return tuple(row for row in rows if target_damage_history_matches(
        history, history=host.state.turn_history, turn_sequence=host.state.turn_sequence,
        actor=actor, object_incarnation=host.state.cards[row.object_id].logical_object_id,
    ))


def _validate_optional_zone_change_variants(cost) -> None:
    from ..power_sacrifice_model import validate_power_sacrifice_variant

    common = (cost.schema_version, cost.operation, cost.count, cost.predicate,
              cost.unblocked_attacker, cost.count_parameter)
    try:
        validate_power_sacrifice_variant(*common)
        validate_sacrifice_union_variant(*common, cost.predicate_union)
        validate_island_pair_discard_cost(cost)
    except ValueError as exc:
        raise AdditionalCostError(str(exc)) from exc


def _validate_name_or_damage_cost(cost) -> None:
    if cost.schema_version == NAMED_SACRIFICE_COST_VERSION:
        try:
            validate_named_sacrifice_cost(cost)
        except ValueError as exc:
            raise AdditionalCostError(str(exc)) from exc
    elif cost.sacrifice_name is not None:
        raise AdditionalCostError("A sacrifice name requires the explicit named cost version")
    if cost.schema_version == DAMAGE_QUALIFIED_SACRIFICE_VERSION:
        _validate_damage_qualified_sacrifice(cost)


@dataclass(frozen=True, slots=True)
class FixedZoneChangeAdditionalCost:
    """Move one fixed-size selected set between operation-owned zones."""

    operation: str
    choice_field: str
    predicate: ObjectQuerySpec
    schema_version: int = 1
    kind: str = ZONE_CHANGE_COST_KIND
    count: int | None = 1
    count_parameter: str | None = None
    unblocked_attacker: bool = False
    predicate_union: SacrificePredicateUnion | None = None
    island_pair: bool = False
    sacrifice_name: str | None = None

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not int
            or self.schema_version not in {1, 2, 3, 4, 5, COLOR_RETURN_SCHEMA_VERSION,
                QUALIFIED_RETURN_COST_VERSION, KEYWORD_SACRIFICE_COST_VERSION, DAMAGE_QUALIFIED_SACRIFICE_VERSION,
                CAST_COPY_SACRIFICE_PRICE_VERSION, NONLAND_SACRIFICE_PRICE_VERSION, ISLAND_PAIR_DISCARD_VERSION, NAMED_SACRIFICE_COST_VERSION}
        ):
            raise AdditionalCostError(
                "Zone-change additional-cost schema version is unsupported"
            )
        if self.kind != ZONE_CHANGE_COST_KIND:
            raise AdditionalCostError(
                "Zone-change additional-cost kind is unsupported"
            )
        if self.operation not in FIXED_ZONE_CHANGE_COST_OPERATIONS:
            raise AdditionalCostError(
                "Zone-change additional-cost operation is unsupported"
            )
        _validate_zone_change_cardinality(self)
        origin, _, expected_field = FIXED_ZONE_CHANGE_COST_CONTRACTS[
            self.operation
        ]
        if self.choice_field != expected_field:
            raise AdditionalCostError(
                "Zone-change additional cost has a noncanonical choice field"
            )
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise AdditionalCostError(
                "Zone-change additional costs require a typed object predicate"
            )
        _validate_name_or_damage_cost(self)
        if self.schema_version == COLOR_RETURN_SCHEMA_VERSION:
            _validate_color_return_cost(self)
        if self.schema_version == QUALIFIED_RETURN_COST_VERSION:
            validate_qualified_return_cost(self)
        if self.schema_version == KEYWORD_SACRIFICE_COST_VERSION:
            try:validate_keyword_sacrifice_cost(self)
            except ValueError as exc:raise AdditionalCostError(str(exc)) from exc
        _validate_optional_zone_change_variants(self)
        expected_owner = "$actor" if origin != "battlefield" else None
        expected_controller = "$actor" if origin == "battlefield" else None
        state_predicate = self.predicate.state_predicate
        typed_return_state = bool(
            self.operation == RETURN_ONE_TO_OWNER_HAND_COST
            and origin == "battlefield"
            and self.predicate.types_all == ("creature",)
            and (
                self.predicate.tapped is True
                or (
                    self.unblocked_attacker
                    and state_predicate is not None
                    and state_predicate.attacking is True
                    and all(
                        value is None or value is False
                        for value in (
                            state_predicate.tapped,
                            state_predicate.blocking,
                            state_predicate.enchanted,
                            state_predicate.equipped,
                            state_predicate.modified,
                            state_predicate.monstrous,
                        )
                    )
                    and not state_predicate.entered_this_turn
                    and state_predicate.counter_name is None
                )
            )
        )
        if type(self.unblocked_attacker) is not bool:
            raise AdditionalCostError(
                "Zone-change unblocked-attacker state must be boolean"
            )
        if self.schema_version == 1 and self.unblocked_attacker:
            raise AdditionalCostError(
                "Combat return costs require schema version 2"
            )
        if (
            self.predicate.zones != (origin,)
            or self.predicate.commander is not None
            or self.predicate.owner != expected_owner
            or self.predicate.controller != expected_controller
            or self.predicate.known_to_actor is not True
            or self.predicate.include_phased_out
            or (self.predicate.keywords_all and self.schema_version != KEYWORD_SACRIFICE_COST_VERSION)
            or self.predicate.colors_none
            or self.predicate.excluded_controllers
            or self.predicate.excluded_subtypes
            or self.predicate.colorless is not None
            or self.predicate.minimum_color_count is not None
            or (
                self.predicate.state_predicate is not None
                and not typed_return_state
            )
            or (
                self.predicate.token is not None
                and origin != "battlefield"
            )
            or (
                self.predicate.tapped is not None
                and not typed_return_state
            )
            or self.predicate.exclude_ref is not None
        ):
            raise AdditionalCostError(
                "Zone-change additional-cost predicate is outside the closed family"
            )
        represented_types = (
            set(self.predicate.types_all)
            | set(self.predicate.types_any)
            | set(self.predicate.excluded_types)
        )
        allowed_types = (
            _PERMANENT_CARD_TYPES if origin == "battlefield" else _CARD_TYPES
        )
        if not represented_types.issubset(allowed_types):
            raise AdditionalCostError(
                "Zone-change additional-cost card types are unsupported"
            )
        if self.predicate.types_all and self.predicate.types_any:
            raise AdditionalCostError(
                "Zone-change costs cannot combine type conjunction and union"
            )
        if self.predicate.subtypes_all and self.predicate.subtypes_any:
            raise AdditionalCostError(
                "Zone-change costs cannot combine subtype conjunction and union"
            )
        if self.predicate.colors_all and self.predicate.colors_any:
            raise AdditionalCostError(
                "Zone-change costs cannot combine color conjunction and union"
            )
        if not set(self.predicate.supertypes_all).issubset(
            {"basic", "legendary", "snow"}
        ):
            raise AdditionalCostError(
                "Zone-change additional-cost supertypes are unsupported"
            )
        if not set(
            self.predicate.colors_all + self.predicate.colors_any
        ).issubset({"W", "U", "B", "R", "G", "C"}):
            raise AdditionalCostError(
                "Zone-change additional-cost colors are unsupported"
            )

    @classmethod
    def from_descriptor(
        cls, value: Mapping[str, Any]
    ) -> "FixedZoneChangeAdditionalCost":
        if (
            not isinstance(value, Mapping)
            or frozenset(value)
            not in {
                _FIXED_ZONE_CHANGE_FIELDS,
                _FIXED_COMBAT_RETURN_FIELDS,
                _ANNOUNCED_ZONE_CHANGE_FIELDS,
                _FIXED_UNION_ZONE_CHANGE_FIELDS,
                _FIXED_ISLAND_PAIR_FIELDS,
                _FIXED_NAMED_ZONE_CHANGE_FIELDS,
            }
        ):
            raise AdditionalCostError(
                "Zone-change additional-cost descriptor fields are closed"
            )
        try:
            if (value["schema_version"] in {COLOR_RETURN_SCHEMA_VERSION, QUALIFIED_RETURN_COST_VERSION,
                    KEYWORD_SACRIFICE_COST_VERSION, DAMAGE_QUALIFIED_SACRIFICE_VERSION,
                    CAST_COPY_SACRIFICE_PRICE_VERSION, NONLAND_SACRIFICE_PRICE_VERSION}
                    and set(value) != _FIXED_ZONE_CHANGE_FIELDS):
                raise ValueError("Versioned fixed zone-change cost fields are closed")
            predicate = ObjectQuerySpec.from_dict(value["predicate"])
            if (ISLAND_PAIR_DISCARD_FIELD in value) != (value["schema_version"] == ISLAND_PAIR_DISCARD_VERSION):
                raise ValueError("Island pair fields require exactly the paired discard version")
            if (NAMED_SACRIFICE_NAME_FIELD in value) != (value["schema_version"] == NAMED_SACRIFICE_COST_VERSION):
                raise ValueError("A sacrifice name requires exactly the named cost version")
            if ('predicate_union' in value) != (value['schema_version'] == 5):
                raise ValueError('Sacrifice union fields require exactly schema five')
            predicate_union = SacrificePredicateUnion.from_dict(value['predicate_union']) if 'predicate_union' in value else None
        except (KeyError, TypeError, ValueError) as exc:
            raise AdditionalCostError(
                "Zone-change additional-cost predicate is malformed"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=value["kind"],
            operation=value["operation"],
            count=value.get("count"),
            count_parameter=value.get("count_parameter"),
            predicate_union=predicate_union,
            island_pair=value.get(ISLAND_PAIR_DISCARD_FIELD, False),
            sacrifice_name=value.get(NAMED_SACRIFICE_NAME_FIELD),
            choice_field=value["choice_field"],
            predicate=predicate,
            unblocked_attacker=value.get("unblocked_attacker", False),
        )

    @classmethod
    def from_legacy_sacrifice(
        cls, cost: FixedSacrificeAdditionalCost
    ) -> "FixedZoneChangeAdditionalCost":
        return cls(
            operation=SACRIFICE_ONE_COST,
            choice_field=cost.choice_field,
            predicate=cost.predicate,
        )

    @property
    def origin_zone(self) -> str:
        return FIXED_ZONE_CHANGE_COST_CONTRACTS[self.operation][0]

    @property
    def destination_zone(self) -> str:
        return FIXED_ZONE_CHANGE_COST_CONTRACTS[self.operation][1]

    @property
    def log_kind(self) -> str:
        return {
            DISCARD_ONE_COST: "discard",
            SACRIFICE_ONE_COST: "sacrifice",
            EXILE_ONE_FROM_GRAVEYARD_COST: "exile",
            EXILE_ONE_FROM_BATTLEFIELD_COST: "exile",
            EXILE_ONE_FROM_HAND_COST: "exile",
            RETURN_ONE_TO_OWNER_HAND_COST: "return",
        }[self.operation]

    def to_descriptor(self) -> dict[str, Any]:
        value = {
            "schema_version": self.schema_version,
            "kind": self.kind,
            "operation": self.operation,
            "count": self.count,
            "choice_field": self.choice_field,
            "predicate": self.predicate.to_dict(),
        }
        if self.schema_version == 2:
            value["unblocked_attacker"] = self.unblocked_attacker
        if self.schema_version == 3:
            value.pop('count')
            value['count_parameter'] = self.count_parameter
        if self.schema_version == 5:
            value['predicate_union'] = self.predicate_union.to_dict()
        if self.island_pair:
            value[ISLAND_PAIR_DISCARD_FIELD] = self.island_pair
        if self.schema_version == NAMED_SACRIFICE_COST_VERSION:
            value[NAMED_SACRIFICE_NAME_FIELD] = self.sacrifice_name
        return value

    def required_count(self, declared_x: Any = None) -> int:
        if self.count_parameter == 'x':
            return announced_cost_x(declared_x)
        assert type(self.count) is int
        return self.count

    def bound_predicate(self, actor: str) -> ObjectQuerySpec:
        if type(actor) is not str or not actor:
            raise AdditionalCostError(
                "Zone-change additional-cost actor must be nonempty"
            )
        if self.origin_zone == "battlefield":
            return replace(self.predicate, controller=actor)
        return replace(self.predicate, owner=actor)


def announced_zone_cost_capabilities(cost):
    if not isinstance(cost,FixedZoneChangeAdditionalCost):
        raise AdditionalCostError('Declared zone resource authority requires a typed cost')
    if cost.count_parameter is None:return ()
    return ({EXILE_ONE_FROM_GRAVEYARD_COST:ANNOUNCED_X_EXILE_CAPABILITY,
             SACRIFICE_ONE_COST:ANNOUNCED_X_SACRIFICE_CAPABILITY,
             DISCARD_ONE_COST:ANNOUNCED_X_DISCARD_CAPABILITY}[cost.operation],)


def fixed_counter_additional_cost(
    value: Mapping[str, Any],
) -> FixedCounterPlacementAdditionalCost | None:
    if not isinstance(value, Mapping):
        raise AdditionalCostError("Additional costs must be objects")
    if value.get("kind") != "counter_placement":
        return None
    return FixedCounterPlacementAdditionalCost.from_descriptor(value)


def fixed_sacrifice_additional_cost(
    value: Mapping[str, Any],
) -> FixedSacrificeAdditionalCost | None:
    if not isinstance(value, Mapping):
        raise AdditionalCostError("Additional costs must be objects")
    if (
        value.get("kind") != SACRIFICE_COST_KIND
        or "schema_version" not in value
    ):
        return None
    return FixedSacrificeAdditionalCost.from_descriptor(value)


def fixed_zone_change_additional_cost(
    value: Mapping[str, Any],
) -> FixedZoneChangeAdditionalCost | None:
    if not isinstance(value, Mapping):
        raise AdditionalCostError("Additional costs must be objects")
    if value.get("kind") == ZONE_CHANGE_COST_KIND:
        return FixedZoneChangeAdditionalCost.from_descriptor(value)
    legacy = fixed_sacrifice_additional_cost(value)
    if legacy is None:
        return None
    return FixedZoneChangeAdditionalCost.from_legacy_sacrifice(legacy)


def fixed_single_sacrifice_price(
    cost_schema: Mapping[str, Any] | None,
) -> FixedSacrificeAdditionalCost | None:
    if not isinstance(cost_schema, Mapping) or set(cost_schema) != {'additional_costs'}:
        return None
    costs = cost_schema['additional_costs']
    if not isinstance(costs, (list, tuple)) or len(costs) != 1:
        return None
    return fixed_sacrifice_additional_cost(costs[0])


def fixed_creature_sacrifice_price(cost_schema: Mapping[str, Any] | None) -> bool:
    return fixed_sacrifice_price_matches_subject(cost_schema, "creature")


def fixed_sacrifice_price_matches_subject(cost_schema: Mapping[str, Any] | None, subject: str) -> bool:
    cost = fixed_single_sacrifice_price(cost_schema)
    return cost is not None and (subject == "permanent" or cost.predicate.types_any == (subject,))


def fixed_counter_cost_candidates(
    host: AdditionalCostQueryHost,
    *,
    actor: str,
    cost: FixedCounterPlacementAdditionalCost,
) -> tuple[str, ...]:
    """Return public candidate refs using effective characteristics."""

    from ..semantic_runtime.counter_permissions import collect_counter_permissions, allows_counter_placement_on_card
    permissions = collect_counter_permissions(host)
    rows = []
    for object_id in host.state.players[actor].zones["battlefield"]:
        card = host.state.cards[object_id]
        effective = host._effective_card_data(card)
        if not allows_counter_placement_on_card(host, card, cost.counter_name, cost.amount,
                permissions=permissions, effective=effective):
            continue
        rows.append(
            object_query_result(
                card,
                effective,
                type_parts=host._type_parts(
                    str(effective.get("type_line") or "")
                ),
                known_to_actor=True,
                attached_to_ref=None,
            )
        )
    return tuple(
        row.ref
        for row in query_objects(rows, cost.bound_predicate(actor))
    )


def fixed_sacrifice_cost_candidates(
    host: AdditionalCostQueryHost,
    *,
    actor: str,
    cost: FixedSacrificeAdditionalCost,
    exclude_object_id: str | None = None,
) -> tuple[str, ...]:
    """Return controlled sacrifice candidates using effective characteristics."""

    return fixed_zone_change_cost_candidates(
        host,
        actor=actor,
        cost=FixedZoneChangeAdditionalCost.from_legacy_sacrifice(cost),
        exclude_object_id=exclude_object_id,
    )


def fixed_zone_change_cost_candidates(
    host: AdditionalCostQueryHost,
    *,
    actor: str,
    cost: FixedZoneChangeAdditionalCost,
    exclude_object_id: str | None = None,
    maximum_layer: Layer | None = None,
    activation_source_ref: str | None = None,
) -> tuple[str, ...]:
    """Read operation-owned candidates through the layer required by the price."""

    if cost.schema_version in {4, 5, COLOR_RETURN_SCHEMA_VERSION, DAMAGE_QUALIFIED_SACRIFICE_VERSION,
                               CAST_COPY_SACRIFICE_PRICE_VERSION, NONLAND_SACRIFICE_PRICE_VERSION}:
        from .casting.source_placement import prospective_sacrifice_read_host
        host = prospective_sacrifice_read_host(host, actor, exclude_object_id)

    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    read_characteristics = host._effective_card_data
    if maximum_layer is not None:
        read_characteristics = partial(read_characteristics, maximum_layer=maximum_layer)
    from ..carddb_characteristics import public_object_rules_names

    required_name = cost.sacrifice_name.casefold() if cost.sacrifice_name is not None else None
    from .casting.commit import (
        PROCESS_DRAW_HOLD_ANNOTATION,
        can_pay_cost_with_process_draw,
        held_draw_characteristics,
    )

    requires_characteristics: bool | None = None
    rows = []
    with characteristic_read_frame(host):
        for object_id in host.state.players[actor].zones[cost.origin_zone]:
            if object_id == exclude_object_id:
                continue
            card = host.state.cards[object_id]
            annotations = getattr(card, "annotations", None)
            held = isinstance(annotations, Mapping) and PROCESS_DRAW_HOLD_ANNOTATION in annotations
            if held:
                if requires_characteristics is None:
                    from .casting.zone_cost_commit import _cost_requires_characteristics

                    requires_characteristics = _cost_requires_characteristics(cost)
                if not can_pay_cost_with_process_draw(
                    card,
                    requires_characteristics=requires_characteristics,
                ):
                    continue
            if cost.operation == SACRIFICE_ONE_COST and sacrifice_is_prohibited(host.state, card):
                continue
            effective = read_characteristics(card)
            if held:
                effective = held_draw_characteristics(card, effective)
            if required_name is not None and required_name not in {
                name.casefold() for name in public_object_rules_names(card, effective)
            }:
                continue
            rows.append(
                object_query_result(
                    card,
                    effective,
                    type_parts=host._type_parts(
                        str(effective.get("type_line") or "")
                    ),
                    known_to_actor=True,
                    attached_to_ref=None,
                )
            )
    matched = tuple(query_objects(rows, cost.bound_predicate(actor)))
    if cost.predicate_union is not None:
        predicates = cost.predicate_union.bound_predicates(actor, activation_source_ref=activation_source_ref)
        admitted = {row.ref for query in predicates for row in query_objects(rows, query)}
        matched = tuple(row for row in matched if row.ref in admitted)
    if cost.schema_version == DAMAGE_QUALIFIED_SACRIFICE_VERSION:
        matched = _damage_qualified_sacrifice_candidates(host, actor, matched)
    if cost.unblocked_attacker:
        from ..combat_relationship_state import is_unblocked_attacker_after_declaration
        from ..unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION

        combat = host.state.combat
        if combat is None:
            matched = ()
        elif getattr(host.state, "unblocked_attacker_event_version", None) == CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION:
            matched = tuple(row for row in matched if is_unblocked_attacker_after_declaration(
                combat, host.state.cards.get(row.object_id), step=host.state.step))
        elif not combat.blockers_declared:
            matched = ()
        else:
            matched = tuple(row for row in matched if not combat.blockers.get(row.object_id))
    if cost.island_pair and not any("island" in row.subtypes for row in matched):
        return ()
    return tuple(row.ref for row in matched)


def legacy_additional_cost_candidates(
    host: AdditionalCostQueryHost,
    *,
    actor: str,
    source: Any,
    specification: Mapping[str, Any],
) -> tuple[str, ...]:
    """Isolate the remaining pre-typed discard/sacrifice compatibility path."""

    kind = str(specification.get("kind") or "")
    zone = str(
        specification.get("zone")
        or ("hand" if kind == "discard" else "battlefield")
    )
    types = {
        str(value).casefold()
        for value in (
            specification.get("types_any")
            or (
                [specification["card_type"]]
                if specification.get("card_type")
                else []
            )
        )
    }
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    candidates: list[str] = []
    for object_id in host.state.players[actor].zones.get(zone, []):
        card = host.state.cards[object_id]
        if kind == "sacrifice" and sacrifice_is_prohibited(host.state, card):
            continue
        if zone == "battlefield":
            if card.controller != actor or card.phased_out:
                continue
        elif card.owner != actor:
            continue
        if (
            specification.get("exclude_source")
            or specification.get("another")
        ) and card.object_id == source.object_id:
            continue
        if types:
            effective = host._effective_card_data(card)
            card_types, _, _ = host._type_parts(
                str(effective.get("type_line") or "")
            )
            if types.isdisjoint(card_types):
                continue
        candidates.append(card.ref)
    return tuple(candidates)


__all__ = [
    "AdditionalCostError",
    "AdditionalCostQueryHost",
    "FixedCounterPlacementAdditionalCost",
    "FixedSacrificeAdditionalCost",
    "FixedZoneChangeAdditionalCost",
    "fixed_counter_additional_cost",
    "fixed_counter_cost_candidates",
    "fixed_sacrifice_additional_cost",
    "fixed_sacrifice_cost_candidates",
    "fixed_zone_change_additional_cost",
    "fixed_zone_change_cost_candidates",
    "legacy_additional_cost_candidates",
]
