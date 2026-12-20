from __future__ import annotations

from dataclasses import dataclass, field

from .creature_subtypes import canonical_creature_subtype
from .native_rules import native


AMASS_MECHANIC_ID = "keyword_action.amass.fixed"
AMASS_COUNTER_NAME = "+1/+1"



class AmassError(ValueError):
    """Raised when a typed Amass descriptor is outside the closed family."""


def canonical_amass_subtype(value: str) -> str | None:
    """Resolve a pinned subtype from its singular or closed plural surface."""

    if type(value) is not str:
        return None
    normalized = " ".join(value.casefold().split())
    candidates = native.amass_subtype_surfaces(normalized)
    matches = {
        subtype
        for candidate in candidates
        if (subtype := canonical_creature_subtype(candidate)) is not None
    }
    if len(matches) != 1:
        return None
    return next(iter(matches))


def plural_amass_subtype(value: str) -> str:
    """Return the ordinary plural label used by Amass rules text."""

    subtype = canonical_amass_subtype(value)
    if subtype is None:
        raise AmassError("Amass requires one pinned creature subtype")
    stem, suffix = native.plural_amass_surface(subtype)
    return stem.title() + suffix


@dataclass(frozen=True, slots=True)
class FixedAmassSpec:
    """One fixed positive CR 701.47 Amass instruction."""

    subtype: str
    amount: int
    allow_zero: bool = field(default=False, kw_only=True, compare=False)

    def __post_init__(self) -> None:
        subtype = canonical_amass_subtype(self.subtype)
        if subtype is None:
            raise AmassError("Amass requires one pinned creature subtype")
        if not native.amass_amount_is_closed(self.amount, self.allow_zero):
            raise AmassError(
                "Amass amount must be an exact positive integer"
            )
        object.__setattr__(self, "subtype", subtype.title())


def amassed_army_result_binding(
    *,
    object_id: str,
    object_ref: str,
    logical_object_id: str,
    subtype: str,
):
    """Construct the CR 701.47c typed binding for the Army amassed."""
    from .compiler.amass_templates import AmassedArmyResultBinding

    return AmassedArmyResultBinding(
        object_id=object_id,
        object_ref=object_ref,
        logical_object_id=logical_object_id,
        subtype=subtype,
    )


def bind_amassed_army_follow_up(binding, effect):
    """Substitute '$amassed_army' placeholders in a follow-up effect mapping."""
    from .compiler.amass_templates import bind_amassed_army_reference

    return bind_amassed_army_reference(binding, effect)


__all__ = [
    "AMASS_COUNTER_NAME",
    "AMASS_MECHANIC_ID",
    "AmassError",
    "FixedAmassSpec",
    "amassed_army_result_binding",
    "bind_amassed_army_follow_up",
    "canonical_amass_subtype",
    "plural_amass_subtype",
]
