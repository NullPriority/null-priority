from __future__ import annotations

"""Typed public fixed-generic spell-cost modifiers."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from quorune.native_rules import translated_wire as _generated_wire

from .object_predicate import ObjectQueryError, ObjectQuerySpec
from quorune.native_rules import translated_wire as _generated_decode



CHOSEN_TYPE_CAST_COST_HANDLER_ID = "modification.cast-cost.chosen-creature-type.v1"
CHOSEN_TYPE_CAST_COST_CAPABILITY = "casting.cost.modifier.chosen_creature_type"
SPELL_MANA_FLOOR_HANDLER_ID = "modification.cast-cost.untapped-mana-floor.v1"
SPELL_MANA_FLOOR_CAPABILITY = "casting.cost.minimum_mana.untapped_source"
SPELL_MANA_FLOOR_TEMPLATE = "untapped-spell-mana-floor-v1"


class CastCostModifierError(ValueError):
    """A public spell-cost modifier descriptor is malformed."""


EXPERIENCE_COST_METRIC_KIND = "controller_experience_count"


def validate_experience_cost_metric(value: Mapping[str, Any]) -> None:
    expected = {
        "schema_version": 7, "kind": EXPERIENCE_COST_METRIC_KIND, "queries": [],
        "minimum": None, "maximum": None, "require_all": False, "color": None,
        "turn_fact": None, "counter_name": None,
    }
    if (type(value.get("schema_version")) is not int or not isinstance(value.get("queries"), list)
            or value.get("require_all") is not False or value != expected):
        raise CastCostModifierError("Experience pricing requires its exact unscaled controller value")


@dataclass(frozen=True, slots=True)
class FixedSpellManaFloorSpec:
    """One exact minimum applied to the final mana component before payment."""

    minimum_mana: int = 3
    schema_version: int = 1

    def __post_init__(self) -> None:
        if (type(self.schema_version) is not int or self.schema_version != 1
                or type(self.minimum_mana) is not int or self.minimum_mana != 3):
            raise CastCostModifierError("The untapped spell minimum requires its versioned three-mana floor")

    def to_dict(self) -> dict[str, int]:
        if type(self) is FixedSpellManaFloorSpec:
            native = _generated_wire("wire_fixed_spell_mana_floor_spec", self)
            if native is not None:
                return native
        return {"minimum_mana": self.minimum_mana, "schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> FixedSpellManaFloorSpec:
        if cls is FixedSpellManaFloorSpec:
            native = _generated_decode("decode_fixed_spell_mana_floor_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"minimum_mana", "schema_version"}:
            raise CastCostModifierError("The untapped spell minimum has a closed cost descriptor")
        return cls(value["minimum_mana"], value["schema_version"])


class CastCostAffectedController(str, Enum):
    SOURCE_CONTROLLER = "source_controller"
    SOURCE_OPPONENTS = "source_opponents"
    ALL_PLAYERS = "all_players"


class CastCostTurnRelation(str, Enum):
    ANY = "any"
    SOURCE_CONTROLLER_TURN = "source_controller_turn"
    NOT_SOURCE_CONTROLLER_TURN = "not_source_controller_turn"
    NOT_CASTER_TURN = "not_caster_turn"


class CastCostOrdinal(str, Enum):
    ANY = "any"
    FIRST = "first"
    SECOND = "second"


_PUBLIC_ORIGIN_ZONES = frozenset({"graveyard", "exile"})


@dataclass(frozen=True, slots=True)
class PublicCastCostModifierSpec:
    affected_controller: CastCostAffectedController
    predicates_any: tuple[ObjectQuerySpec, ...]
    generic_adjustment: int
    cast_origin_zones: tuple[str, ...] = ()
    excluded_cast_origin_zones: tuple[str, ...] = ()
    turn_relation: CastCostTurnRelation = CastCostTurnRelation.ANY
    ordinal: CastCostOrdinal = CastCostOrdinal.ANY
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CastCostModifierError(
                "Unsupported public cast-cost modifier schema version"
            )
        if not isinstance(self.affected_controller, CastCostAffectedController):
            raise CastCostModifierError(
                "Public cast-cost modifier controller relation is unsupported"
            )
        predicates = tuple(self.predicates_any)
        if not predicates or any(
            not isinstance(value, ObjectQuerySpec) for value in predicates
        ):
            raise CastCostModifierError(
                "Public cast-cost modifiers require typed spell predicates"
            )
        for predicate in predicates:
            if (
                predicate.zones
                or predicate.owner is not None
                or predicate.controller is not None
                or predicate.token is not None
                or predicate.tapped is not None
                or predicate.include_phased_out
                or predicate.known_to_actor is not None
                or predicate.exclude_ref is not None
                or predicate.state_predicate is not None
            ):
                raise CastCostModifierError(
                    "Public cast-cost modifiers require public spell characteristics"
                )
        object.__setattr__(self, "predicates_any", predicates)
        if type(self.generic_adjustment) is not int or not self.generic_adjustment:
            raise CastCostModifierError(
                "Public cast-cost modifiers require a nonzero generic adjustment"
            )
        origins = tuple(str(value) for value in self.cast_origin_zones)
        excluded = tuple(str(value) for value in self.excluded_cast_origin_zones)
        if (
            not set(origins) <= _PUBLIC_ORIGIN_ZONES
            or not set(excluded) <= _PUBLIC_ORIGIN_ZONES
            or len(origins) != len(set(origins))
            or len(excluded) != len(set(excluded))
            or (origins and excluded)
        ):
            raise CastCostModifierError(
                "Public cast-cost modifier origin zones are unsupported"
            )
        object.__setattr__(self, "cast_origin_zones", origins)
        object.__setattr__(self, "excluded_cast_origin_zones", excluded)
        if not isinstance(self.turn_relation, CastCostTurnRelation):
            raise CastCostModifierError(
                "Public cast-cost modifier turn relation is unsupported"
            )
        if not isinstance(self.ordinal, CastCostOrdinal):
            raise CastCostModifierError(
                "Public cast-cost modifier ordinal is unsupported"
            )
        if self.ordinal is not CastCostOrdinal.ANY and any(
            predicate
            != ObjectQuerySpec(
                types_all=predicate.types_all,
                types_any=predicate.types_any,
                excluded_types=predicate.excluded_types,
            )
            for predicate in predicates
        ):
            raise CastCostModifierError(
                "Ordinal cast modifiers require turn-journaled spell types"
            )


    @property
    def predicate(self) -> ObjectQuerySpec:
        """Compatibility view for the original single-predicate shape."""

        return self.predicates_any[0]

    @property
    def generic_reduction(self) -> int:
        """Compatibility view for the original reduction-only shape."""

        return max(0, -self.generic_adjustment)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "affected_controller": self.affected_controller.value,
            "predicates_any": [value.to_dict() for value in self.predicates_any],
            "generic_adjustment": self.generic_adjustment,
            "cast_origin_zones": list(self.cast_origin_zones),
            "excluded_cast_origin_zones": list(self.excluded_cast_origin_zones),
            "turn_relation": self.turn_relation.value,
            "ordinal": self.ordinal.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PublicCastCostModifierSpec":
        expected = {
            "schema_version",
            "affected_controller",
            "predicates_any",
            "generic_adjustment",
            "cast_origin_zones",
            "excluded_cast_origin_zones",
            "turn_relation",
            "ordinal",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise CastCostModifierError(
                "Public cast-cost modifier descriptors have a closed schema"
            )
        raw_predicates = value["predicates_any"]
        if not isinstance(raw_predicates, list):
            raise CastCostModifierError(
                "Public cast-cost modifier predicates must be an array"
            )
        try:
            return cls(
                affected_controller=CastCostAffectedController(
                    value["affected_controller"]
                ),
                predicates_any=tuple(
                    ObjectQuerySpec.from_dict(predicate)
                    for predicate in raw_predicates
                ),
                generic_adjustment=value["generic_adjustment"],
                cast_origin_zones=tuple(value["cast_origin_zones"]),
                excluded_cast_origin_zones=tuple(
                    value["excluded_cast_origin_zones"]
                ),
                turn_relation=CastCostTurnRelation(value["turn_relation"]),
                ordinal=CastCostOrdinal(value["ordinal"]),
                schema_version=value["schema_version"],
            )
        except (ObjectQueryError, TypeError, ValueError) as exc:
            raise CastCostModifierError(str(exc)) from exc


ADVENTURE_PERMANENT_COST_CAPABILITY = "casting.cost.modifier.adventure_permanent"
OMEN_PERMANENT_COST_CAPABILITY = "casting.cost.modifier.omen_permanent"
MINIMUM_SPELL_POWER_COST_CAPABILITY = "casting.cost.modifier.minimum_spell_power"
FIRST_X_SPELL_COST_CAPABILITY = "casting.cost.modifier.first_x_spell"
ADVENTURE_PERMANENT_SPELL = "adventure_permanent"
QUALIFIED_PERMANENT_TYPES = ("artifact", "battle", "creature", "enchantment", "planeswalker")
ADVENTURE_PERMANENT_TYPES = QUALIFIED_PERMANENT_TYPES


class PermanentSpellQualification(Enum):
    """A closed link between the printed clause, version, authority and predicate."""

    ADVENTURE = ("adventure", 3, ADVENTURE_PERMANENT_SPELL, ADVENTURE_PERMANENT_COST_CAPABILITY)
    OMEN = ("omen", 5, "omen_permanent", OMEN_PERMANENT_COST_CAPABILITY)

    def __init__(self, noun: str, version: int, wire: str, capability: str):
        self.noun = noun
        self.version = version
        self.wire = wire
        self.capability = capability

    @classmethod
    def for_version(cls, version: int) -> PermanentSpellQualification | None:
        return next((kind for kind in cls if kind.version == version), None)

    def matches(self, host: Any, card: Any) -> bool:
        from .adventure import has_adventure_card_face
        from .omen import has_omen

        if self is PermanentSpellQualification.OMEN:
            return has_omen(card, host.card_db.by_oracle_id)
        if self is PermanentSpellQualification.ADVENTURE:
            return has_adventure_card_face(host.card_record(card))
        raise CastCostModifierError("Unsupported permanent spell qualification")


@dataclass(frozen=True, slots=True)
class PublicCastCostModifierV2Spec:
    """One fixed or public-value modifier in the existing total-cost owner."""

    affected_controller: CastCostAffectedController
    predicates_any: tuple[ObjectQuerySpec, ...]
    mana_adjustment: tuple[tuple[str, int], ...]
    multiplier: Mapping[str, Any] | None = None
    minimum_mana_value: int | None = None
    maximum_mana_value: int | None = None
    cast_origin_zones: tuple[str, ...] = ()
    excluded_cast_origin_zones: tuple[str, ...] = ()
    turn_relation: CastCostTurnRelation = CastCostTurnRelation.ANY
    ordinal: CastCostOrdinal = CastCostOrdinal.ANY
    schema_version: int = 2
    spell_qualification: str | None = None
    minimum_spell_power: int | None = None
    requires_x_cost: bool = False

    @classmethod
    def from_fixed_modifier(cls, value: PublicCastCostModifierSpec) -> "PublicCastCostModifierV2Spec":
        """Lift an already closed fixed v1 value into the current typed schema."""
        if not isinstance(value, PublicCastCostModifierSpec):
            raise CastCostModifierError('Current fixed modifier conversion requires a typed legacy value')
        return cls(affected_controller=value.affected_controller,predicates_any=value.predicates_any,
            mana_adjustment=(("GENERIC",value.generic_adjustment),),
            cast_origin_zones=value.cast_origin_zones,excluded_cast_origin_zones=value.excluded_cast_origin_zones,
            turn_relation=value.turn_relation,ordinal=value.ordinal)

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or (
            self.schema_version not in {2, 4, 6} and self.qualification is None
        ):
            raise CastCostModifierError(
                "Unsupported public cast-cost modifier version"
            )
        self._validate_spell_qualification()
        if not isinstance(self.affected_controller, CastCostAffectedController):
            raise CastCostModifierError(
                "Public cast-cost modifier controller relation is unsupported"
            )
        predicates = tuple(self.predicates_any)
        if not predicates or any(
            not isinstance(value, ObjectQuerySpec) for value in predicates
        ):
            raise CastCostModifierError(
                "Public cast-cost modifiers require typed spell predicates"
            )
        for predicate in predicates:
            if (
                predicate.zones
                or predicate.owner is not None
                or predicate.controller is not None
                or predicate.token is not None
                or predicate.tapped is not None
                or predicate.include_phased_out
                or predicate.known_to_actor is not None
                or predicate.exclude_ref is not None
                or predicate.state_predicate is not None
            ):
                raise CastCostModifierError(
                    "Public cast-cost modifiers require public spell characteristics"
                )
        object.__setattr__(self, "predicates_any", predicates)
        pairs = tuple((str(key).upper(), value) for key, value in self.mana_adjustment)
        if (
            not pairs
            or len({key for key, _value in pairs}) != len(pairs)
            or any(
                key not in {"W", "U", "B", "R", "G", "C", "GENERIC"}
                or type(value) is not int
                or value == 0
                for key, value in pairs
            )
            or len({value > 0 for _key, value in pairs}) != 1
        ):
            raise CastCostModifierError(
                "Public cast-cost modifiers require one signed canonical mana vector"
            )
        object.__setattr__(self, "mana_adjustment", tuple(sorted(pairs)))
        if self.multiplier is not None and not isinstance(self.multiplier, Mapping):
            raise CastCostModifierError(
                "Public cast-cost modifier multiplier is unsupported"
            )
        if self.multiplier is not None:
            object.__setattr__(self, "multiplier", dict(self.multiplier))
        for field_name in ("minimum_mana_value", "maximum_mana_value"):
            value = getattr(self, field_name)
            if value is not None and (type(value) is not int or value < 0):
                raise CastCostModifierError(
                    f"Public cast-cost modifier {field_name} is unsupported"
                )
        if (
            self.minimum_mana_value is not None
            and self.maximum_mana_value is not None
            and self.minimum_mana_value > self.maximum_mana_value
        ):
            raise CastCostModifierError(
                "Public cast-cost modifier mana-value bounds conflict"
            )
        origins = tuple(str(value) for value in self.cast_origin_zones)
        excluded = tuple(str(value) for value in self.excluded_cast_origin_zones)
        if (
            not set(origins) <= _PUBLIC_ORIGIN_ZONES
            or not set(excluded) <= {"hand", *_PUBLIC_ORIGIN_ZONES}
            or len(origins) != len(set(origins))
            or len(excluded) != len(set(excluded))
            or (origins and excluded)
        ):
            raise CastCostModifierError(
                "Public cast-cost modifier origin zones are unsupported"
            )
        object.__setattr__(self, "cast_origin_zones", origins)
        object.__setattr__(self, "excluded_cast_origin_zones", excluded)
        if not isinstance(self.turn_relation, CastCostTurnRelation) or not isinstance(
            self.ordinal, CastCostOrdinal
        ):
            raise CastCostModifierError(
                "Public cast-cost modifier context is unsupported"
            )
        if self.ordinal is not CastCostOrdinal.ANY and any(
            predicate
            != ObjectQuerySpec(
                types_all=predicate.types_all,
                types_any=predicate.types_any,
                excluded_types=predicate.excluded_types,
            )
            for predicate in predicates
        ):
            raise CastCostModifierError(
                "Ordinal cast modifiers require turn-journaled spell types"
            )
        if self.multiplier is not None and self.multiplier.get("kind") == EXPERIENCE_COST_METRIC_KIND:
            validate_experience_cost_metric(self.multiplier)
            if (self.schema_version != 2 or self.affected_controller is not CastCostAffectedController.SOURCE_CONTROLLER
                    or self.predicates_any != (ObjectQuerySpec(types_any=("instant", "sorcery")),)
                    or self.mana_adjustment != (("GENERIC", -1),)
                    or self.minimum_mana_value is not None or self.maximum_mana_value is not None
                    or self.cast_origin_zones or self.excluded_cast_origin_zones or self.spell_qualification is not None
                    or self.turn_relation is not CastCostTurnRelation.ANY or self.ordinal is not CastCostOrdinal.ANY):
                raise CastCostModifierError("Experience pricing reduces only the controller's instant or sorcery spells")

    @property
    def generic_adjustment(self) -> int:
        return dict(self.mana_adjustment).get("GENERIC", 0)

    @property
    def generic_reduction(self) -> int:
        return max(0, -self.generic_adjustment)

    @property
    def qualification(self) -> PermanentSpellQualification | None:
        return PermanentSpellQualification.for_version(self.schema_version)

    def _validate_spell_qualification(self) -> None:
        if self.schema_version == 6:
            self._validate_first_x_cost()
            return
        if self.requires_x_cost:
            raise CastCostModifierError("An {X}-cost spell modifier requires schema version 6")
        if self.schema_version == 4:
            self._validate_minimum_spell_power()
            return
        if self.minimum_spell_power is not None:
            raise CastCostModifierError("A spell-power modifier requires the exact numeric descriptor")
        if self.schema_version == 2 and self.spell_qualification is None:
            return
        qualification = self.qualification
        if (
            qualification is None or type(self.spell_qualification) is not str
            or self.spell_qualification != qualification.wire
            or self.affected_controller is not CastCostAffectedController.SOURCE_CONTROLLER
            or self.predicates_any != (ObjectQuerySpec(types_any=QUALIFIED_PERMANENT_TYPES),)
            or self.mana_adjustment != (("GENERIC", -1),) or self.multiplier is not None
            or self.minimum_mana_value is not None or self.maximum_mana_value is not None
            or self.cast_origin_zones or self.excluded_cast_origin_zones
            or self.turn_relation is not CastCostTurnRelation.ANY or self.ordinal is not CastCostOrdinal.ANY
        ):
            raise CastCostModifierError("Unsupported prospective permanent spell modifier")

    def _validate_minimum_spell_power(self) -> None:
        if (
            type(self.minimum_spell_power) is not int or self.minimum_spell_power < 0
            or self.spell_qualification is not None
            or self.affected_controller is not CastCostAffectedController.SOURCE_CONTROLLER
            or self.predicates_any != (ObjectQuerySpec(types_all=("creature",)),)
            or len(self.mana_adjustment) != 1 or self.mana_adjustment[0][0] != "GENERIC"
            or type(self.mana_adjustment[0][1]) is not int or self.mana_adjustment[0][1] >= 0
            or self.multiplier is not None or self.minimum_mana_value is not None or self.maximum_mana_value is not None
            or self.cast_origin_zones or self.excluded_cast_origin_zones
            or self.turn_relation is not CastCostTurnRelation.ANY or self.ordinal is not CastCostOrdinal.ANY
        ):
            raise CastCostModifierError("Spell-power pricing requires a fixed generic reduction for the controller's creature spells")

    def _validate_first_x_cost(self) -> None:
        if (
            self.requires_x_cost is not True
            or self.spell_qualification is not None
            or self.minimum_spell_power is not None
            or self.affected_controller is not CastCostAffectedController.SOURCE_CONTROLLER
            or self.predicates_any != (ObjectQuerySpec(),)
            or self.mana_adjustment != (("GENERIC", -1),)
            or self.ordinal is not CastCostOrdinal.FIRST
            or self.turn_relation is not CastCostTurnRelation.ANY
            or self.cast_origin_zones
            or self.excluded_cast_origin_zones
            or self.minimum_mana_value is not None
            or self.maximum_mana_value is not None
            or not isinstance(self.multiplier, Mapping)
            or self.multiplier.get("kind") != "source_counter_count"
            or self.multiplier.get("counter_name") != "+1/+1"
        ):
            raise CastCostModifierError(
                "First {X}-spell cost reduction requires the exact controller first-{X} source-counter vector"
            )

    def to_dict(self) -> dict[str, Any]:
        data = {
            "schema_version": self.schema_version,
            "affected_controller": self.affected_controller.value,
            "predicates_any": [value.to_dict() for value in self.predicates_any],
            "mana_adjustment": dict(self.mana_adjustment),
            "multiplier": (
                dict(self.multiplier) if self.multiplier is not None else None
            ),
            "minimum_mana_value": self.minimum_mana_value,
            "maximum_mana_value": self.maximum_mana_value,
            "cast_origin_zones": list(self.cast_origin_zones),
            "excluded_cast_origin_zones": list(self.excluded_cast_origin_zones),
            "turn_relation": self.turn_relation.value,
            "ordinal": self.ordinal.value,
        }
        if self.qualification is not None:
            data["spell_qualification"] = self.spell_qualification
        if self.schema_version == 4:
            data["minimum_spell_power"] = self.minimum_spell_power
        if self.schema_version == 6:
            data["requires_x_cost"] = self.requires_x_cost
        return data

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PublicCastCostModifierV2Spec":
        expected = {
            "schema_version",
            "affected_controller",
            "predicates_any",
            "mana_adjustment",
            "multiplier",
            "minimum_mana_value",
            "maximum_mana_value",
            "cast_origin_zones",
            "excluded_cast_origin_zones",
            "turn_relation",
            "ordinal",
        }
        if isinstance(value, Mapping) and PermanentSpellQualification.for_version(value.get("schema_version")) is not None:
            expected.add("spell_qualification")
        if isinstance(value, Mapping) and value.get("schema_version") == 4:
            expected.add("minimum_spell_power")
        if isinstance(value, Mapping) and value.get("schema_version") == 6:
            expected.add("requires_x_cost")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise CastCostModifierError(
                "Public cast-cost modifier v2 descriptors have a closed schema"
            )
        raw_predicates = value["predicates_any"]
        raw_adjustment = value["mana_adjustment"]
        if not isinstance(raw_predicates, list) or not isinstance(
            raw_adjustment, Mapping
        ):
            raise CastCostModifierError(
                "Public cast-cost modifier v2 collections are malformed"
            )
        try:
            return cls(
                schema_version=value["schema_version"],
                affected_controller=CastCostAffectedController(
                    value["affected_controller"]
                ),
                predicates_any=tuple(
                    ObjectQuerySpec.from_dict(predicate)
                    for predicate in raw_predicates
                ),
                mana_adjustment=tuple(raw_adjustment.items()),
                multiplier=(
                    dict(value["multiplier"])
                    if value["multiplier"] is not None
                    else None
                ),
                minimum_mana_value=value["minimum_mana_value"],
                maximum_mana_value=value["maximum_mana_value"],
                cast_origin_zones=tuple(value["cast_origin_zones"]),
                excluded_cast_origin_zones=tuple(
                    value["excluded_cast_origin_zones"]
                ),
                turn_relation=CastCostTurnRelation(value["turn_relation"]),
                ordinal=CastCostOrdinal(value["ordinal"]),
                spell_qualification=value.get("spell_qualification"),
                minimum_spell_power=value.get("minimum_spell_power"),
                requires_x_cost=value.get("requires_x_cost", False),
            )
        except (
            TypeError,
            ValueError,
            ObjectQueryError,
        ) as exc:
            raise CastCostModifierError(str(exc)) from exc


__all__ = [
    "CastCostAffectedController",
    "CastCostModifierError",
    "CastCostOrdinal",
    "CastCostTurnRelation",
    "PublicCastCostModifierSpec",
    "PublicCastCostModifierV2Spec",
]
