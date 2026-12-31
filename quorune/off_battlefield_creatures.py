"""Intrinsic type and base stats for a source outside the battlefield."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .creature_subtypes import canonical_creature_subtype


OFF_BATTLEFIELD_SELF_CREATURE_CAPABILITY = "continuous.characteristics.off_battlefield_self_creature"
OFF_BATTLEFIELD_SELF_CREATURE_HANDLER = "continuous.characteristics.off-battlefield-self-creature.v1"


@dataclass(frozen=True, slots=True)
class OffBattlefieldSelfCreatureSpec:
    power: int
    toughness: int
    subtype: str

    def __post_init__(self) -> None:
        if any(type(value) is not int or not 0 <= value <= 99
               for value in (self.power, self.toughness)):
            raise ValueError("Off-battlefield base stats require nonnegative two-digit integers")
        if not self.subtype or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ValueError("Off-battlefield creature types require a canonical creature subtype")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> OffBattlefieldSelfCreatureSpec:
        if not isinstance(value, Mapping) or set(value) != {"power", "toughness", "subtype"}:
            raise ValueError("Off-battlefield characteristics require exact base stats and one subtype")
        return cls(value["power"], value["toughness"], value["subtype"])

    def to_dict(self) -> dict[str, int | str]:
        return {"power": self.power, "toughness": self.toughness, "subtype": self.subtype}
