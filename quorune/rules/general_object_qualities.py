"""CR 700 object qualities expressed in the existing effective-query vocabulary."""

from __future__ import annotations

from dataclasses import replace
from enum import Enum
from typing import TYPE_CHECKING

from ..object_predicate import ObjectQuerySpec

if TYPE_CHECKING:
    from ..object_query import ObjectQueryResult


class CurrentQuality(Enum):
    """Ordered alternatives, preserving the serialized affinity descriptors."""

    HISTORIC = (
        ObjectQuerySpec(types_all=("artifact",)),
        ObjectQuerySpec(supertypes_all=("legendary",)),
        ObjectQuerySpec(subtypes_all=("saga",)),
    )
    OUTLAW = (
        ObjectQuerySpec(subtypes_any=("assassin", "mercenary", "pirate", "rogue", "warlock")),
    )
    WORTHY = (
        ObjectQuerySpec(
            types_all=("creature",),
            supertypes_all=("legendary",),
            excluded_subtypes=("villain",),
            colors_any=("R", "W"),
        ),
    )

    @property
    def queries(self) -> tuple[ObjectQuerySpec, ...]:
        return self.value

    def matches(self, current: ObjectQueryResult) -> bool:
        """Evaluate one fresh effective row. The caller selects the zone and controller."""
        from ..object_query import object_matches_query

        return any(object_matches_query(current, query) for query in self.queries)


def outlaw_permanent_query(*, creature_only: bool) -> ObjectQuerySpec:
    """CR 700.12a. The bare quality also covers Kindred noncreatures."""
    (outlaw,) = CurrentQuality.OUTLAW.queries
    return replace(
        outlaw,
        zones=("battlefield",),
        types_all=("creature",) if creature_only else (),
    )
