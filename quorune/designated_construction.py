"""Closed construction permissions of the designated commander, never its identity."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Mapping, Protocol


CAPABILITY = "format.commander.designated_construction"
HANDLER = "deck.construction.designated.v1"
TEMPLATE = "designated-construction-v1"


class ConstructionGrant(str, Enum):
    UNBOUNDED_MAXIMUM = "unbounded_maximum"
    LAND = "land"
    ANGEL = "angel"
    PHYREXIAN = "phyrexian"
    AURA = "aura"
    ARTIFACT_CREATURE_OR_EQUIPMENT = "artifact_creature_or_equipment"
    LARGE_CREATURE = "large_creature"
    SHARED_SPELL_COLOR = "shared_spell_color"


@dataclass(frozen=True, slots=True)
class DesignatedConstructionSpec:
    grant: ConstructionGrant

    def __post_init__(self) -> None:
        if type(self.grant) is not ConstructionGrant:
            raise ValueError("Unknown construction permission")

    def to_dict(self) -> dict[str, str]:
        return {"grant": self.grant.value}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> DesignatedConstructionSpec:
        if not isinstance(value, Mapping) or set(value) != {"grant"} or type(value["grant"]) is not str:
            raise ValueError("Malformed construction permission")
        return cls(ConstructionGrant(value["grant"]))

    def permits_off_color(self, types: set[str], subtypes: set[str], supertypes: set[str],
                          mana_value: float) -> bool:
        grant = self.grant
        if grant == ConstructionGrant.UNBOUNDED_MAXIMUM:
            return False
        if grant == ConstructionGrant.LAND:
            return "land" in types
        if "basic" in supertypes and "land" in types:
            return True
        if grant == ConstructionGrant.LARGE_CREATURE:
            return "creature" in types and mana_value >= 7
        if grant == ConstructionGrant.ARTIFACT_CREATURE_OR_EQUIPMENT:
            return {"artifact", "creature"} <= types or "equipment" in subtypes
        if grant in (ConstructionGrant.ANGEL, ConstructionGrant.PHYREXIAN, ConstructionGrant.AURA):
            return grant.value in subtypes
        return False


class CommanderColors(Protocol):
    @property
    def color_identity(self) -> tuple[str, ...]: ...


def commander_identity(records: Iterable[CommanderColors]) -> frozenset[str]:
    """Combine commander identities without importing any deck-only permissions."""
    return frozenset(color for record in records for color in record.color_identity)
