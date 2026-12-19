from __future__ import annotations

"""Typed Offering declarations and reductions under CR 118.7 and 702.48."""

from collections.abc import Mapping
from dataclasses import dataclass

from .creature_subtypes import canonical_creature_subtype
from .power_up_model import MANA_KEYS, reduce_ordinary_requirements, reduction_vectors
from .replacement.immutable import FrozenMap


OFFERING_CAPABILITY = "casting.additional_cost.offering"
OFFERING_HANDLER = "casting.cost.offering.v1"
OFFERING_FIELD = "offering"


@dataclass(frozen=True, slots=True)
class OfferingSpec:
    subtype: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if (type(self.schema_version) is not int or self.schema_version != 1
                or type(self.subtype) is not str
                or canonical_creature_subtype(self.subtype) != self.subtype):
            raise ValueError("Offering requires one canonical creature subtype")

    def to_dict(self) -> dict:
        return {"schema_version": self.schema_version, "subtype": self.subtype}

    @classmethod
    def from_dict(cls, value: Mapping) -> OfferingSpec:
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "subtype"}:
            raise ValueError("Offering declaration requires exactly a version and a subtype")
        return cls(**dict(value))


def offering_reduction_vectors(mana_cost: str | None) -> tuple[FrozenMap, ...]:
    if mana_cost is None:
        mana_cost = ""
    if type(mana_cost) is not str:
        raise ValueError("Offering requires the current mana cost of the sacrificed permanent")
    return reduction_vectors(mana_cost.strip().upper())


def reduce_offering_total(requirements: Mapping, credit: Mapping) -> dict[str, int]:
    for value in (requirements, credit):
        if (not isinstance(value, Mapping) or set(value) != set(MANA_KEYS)
                or any(type(amount) is not int or amount < 0 for amount in value.values())):
            raise ValueError("Offering requires exact cost and reduction vectors")
    return dict(reduce_ordinary_requirements(requirements, credit))
