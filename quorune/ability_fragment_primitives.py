from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping


from quorune.native_rules import translated_wire as _generated_wire
from quorune.native_rules import translated_wire as _generated_decode


PARTNER_WITH_FRAGMENT_HANDLER_ID = "ability.static.partner-with.v1"
TOXIC_ABILITY_FRAGMENT_KIND = "toxic"
CANT_CREW_VEHICLES_KIND = "cant_crew_vehicles"
CREW_POWER_BONUS_KIND = "crew_power_bonus"
CREW_POWER_BONUS_CAPABILITY = "activation.crew.fixed_power_bonus"
CREW_POWER_BONUS_HANDLER_ID = "ability.static.crew-power-bonus.v1"
CREW_SADDLE_POWER_BONUS_CAPABILITY = "activation.saddle.fixed_power_bonus"
CREW_SADDLE_POWER_BONUS_HANDLER_ID = "ability.static.crew-and-saddle-power-bonus.v1"
CREW_TOUGHNESS_KIND = "crew_toughness_contribution"
CREW_TOUGHNESS_CAPABILITY = "activation.crew.toughness_contribution"
CREW_SADDLE_TOUGHNESS_CAPABILITY = "activation.saddle.toughness_contribution"
CREW_TOUGHNESS_HANDLER = "ability.static.crew-toughness-contribution.v1"
CREW_SADDLE_TOUGHNESS_HANDLER = "ability.static.crew-and-saddle-toughness-contribution.v1"


INTRINSIC_ABILITIES_REMOVED = "intrinsic_abilities_removed"
SAGA_INTRINSIC_ABILITY_VERSION = 2


def saga_intrinsic_ability_version(value):
    if value is not None and (type(value) is not int or value not in {1, SAGA_INTRINSIC_ABILITY_VERSION}):
        raise ValueError("Unsupported Saga intrinsic ability version")
    return value


def current_saga_intrinsic_abilities(state):
    return saga_intrinsic_ability_version(getattr(state, "saga_intrinsic_ability_version", None)) is not None


def current_saga_read_ahead_grants(state):
    return getattr(state, "saga_intrinsic_ability_version", None) == 2

class AbilityFragmentError(ValueError):
    """A typed executable ability fragment is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class CrewProhibitionSpec:
    """An effective ability that prohibits this creature from crewing Vehicles."""

    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError("Unsupported Crew prohibition schema version")

    def to_dict(self) -> dict[str, int]:
        return {"schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> CrewProhibitionSpec:
        if not isinstance(value, Mapping) or set(value) != {"schema_version"}:
            raise AbilityFragmentError("Crew prohibition fragments have a closed schema")
        return cls(schema_version=value["schema_version"])


@dataclass(frozen=True, slots=True)
class CrewPowerBonusSpec:
    """One fixed contribution bonus for Vehicles, optionally also for Mounts."""

    amount: int
    schema_version: int = 1
    saddle_mounts: bool = False

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2):
            raise AbilityFragmentError("Unsupported Crew power bonus schema version")
        if type(self.amount) is not int or self.amount <= 0:
            raise AbilityFragmentError("Crew power bonuses require a positive integer")
        if self.saddle_mounts is not (self.schema_version == 2):
            raise AbilityFragmentError("Crew power bonus scope must match its version")

    @property
    def capability_id(self) -> str:
        return CREW_SADDLE_POWER_BONUS_CAPABILITY if self.saddle_mounts else CREW_POWER_BONUS_CAPABILITY

    def to_dict(self) -> dict[str, Any]:
        result = {"schema_version": self.schema_version, "amount": self.amount}
        if self.saddle_mounts:
            result["saddle_mounts"] = True
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "CrewPowerBonusSpec":
        if not isinstance(value, Mapping):
            raise AbilityFragmentError("Crew power bonus fragments have a closed schema")
        expected = {"schema_version", "amount"}
        if value.get("schema_version") == 2:
            expected.add("saddle_mounts")
        if set(value) != expected:
            raise AbilityFragmentError("Crew power bonus fragments have a closed schema")
        return cls(**dict(value))


@dataclass(frozen=True, slots=True)
class CrewToughnessSpec:
    """Use current toughness for the creature's contribution to the named costs."""

    saddle_mounts: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1 or type(self.saddle_mounts) is not bool:
            raise AbilityFragmentError("Unsupported toughness contribution fragment")

    @property
    def capability_id(self) -> str:
        return CREW_SADDLE_TOUGHNESS_CAPABILITY if self.saddle_mounts else CREW_TOUGHNESS_CAPABILITY

    def to_dict(self) -> dict[str, Any]:
        if type(self) is CrewToughnessSpec:
            native = _generated_wire("wire_crew_toughness_spec", self)
            if native is not None:
                return native
        return {"schema_version": self.schema_version, "saddle_mounts": self.saddle_mounts}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "CrewToughnessSpec":
        if cls is CrewToughnessSpec:
            native = _generated_decode("decode_crew_toughness_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "saddle_mounts"}:
            raise AbilityFragmentError("Toughness contribution fragments have a closed schema")
        return cls(**dict(value))


@dataclass(frozen=True, slots=True)
class ToxicSpec:
    """One executable instance of the printed CR 702.164 Toxic ability."""

    value: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError(
                "Unsupported Toxic fragment schema version"
            )
        if type(self.value) is not int or self.value <= 0:
            raise AbilityFragmentError(
                "Toxic values must be positive integers"
            )

    def to_dict(self) -> dict[str, Any]:
        if type(self) is ToxicSpec:
            native = _generated_wire("wire_toxic_spec", self)
            if native is not None:
                return native
        return {
            "schema_version": self.schema_version,
            "value": self.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ToxicSpec":
        if cls is ToxicSpec:
            native = _generated_decode("decode_toxic_spec", value)
            if native is not None:
                return cls(**native)
        expected = {"schema_version", "value"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise AbilityFragmentError(
                "Toxic fragments have a closed schema"
            )
        return cls(**dict(value))


@dataclass(frozen=True, slots=True)
class PartnerWithSpec:
    """One compiler-certified named Partner with relationship."""

    partner_name: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError(
                "Unsupported Partner with fragment schema version"
            )
        if (
            type(self.partner_name) is not str
            or not self.partner_name.strip()
            or self.partner_name != self.partner_name.strip()
            or "\n" in self.partner_name
            or '"' in self.partner_name
        ):
            raise AbilityFragmentError(
                "Partner with fragments require one exact card name"
            )

    def to_dict(self) -> dict[str, Any]:
        if type(self) is PartnerWithSpec:
            native = _generated_wire("wire_partner_with_spec", self)
            if native is not None:
                return native
        return {
            "schema_version": self.schema_version,
            "partner_name": self.partner_name,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PartnerWithSpec":
        if cls is PartnerWithSpec:
            native = _generated_decode("decode_partner_with_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {
            "schema_version",
            "partner_name",
        }:
            raise AbilityFragmentError(
                "Partner with fragments have a closed schema"
            )
        return cls(**dict(value))


__all__ = [
    "AbilityFragmentError",
    "CANT_CREW_VEHICLES_KIND",
    "CrewProhibitionSpec",
    "CREW_POWER_BONUS_CAPABILITY",
    "CREW_POWER_BONUS_HANDLER_ID",
    "CREW_POWER_BONUS_KIND",
    "CREW_SADDLE_POWER_BONUS_CAPABILITY",
    "CREW_SADDLE_POWER_BONUS_HANDLER_ID",
    "CrewPowerBonusSpec",
    "PARTNER_WITH_FRAGMENT_HANDLER_ID",
    "PartnerWithSpec",
    "TOXIC_ABILITY_FRAGMENT_KIND",
    "ToxicSpec",
]


def normalized_protection_terms(
    values: Iterable[str],
    *,
    field_name: str,
    allowed: frozenset[str],
) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise AbilityFragmentError(
            f"Protection source predicate {field_name} must be an array"
        )
    normalized = tuple(sorted(str(value).casefold() for value in values))
    if (
        any(type(value) is not str or not value for value in values)
        or len(set(normalized)) != len(normalized)
        or any(value not in allowed for value in normalized)
    ):
        raise AbilityFragmentError(
            f"Protection source predicate {field_name} is unsupported"
        )
    return normalized
