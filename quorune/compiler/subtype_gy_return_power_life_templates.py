"""Neutral compiler template for returning a target <subtype> graveyard card and gaining its power as life."""

from __future__ import annotations

from ..creature_subtypes import canonical_creature_subtype
from ..rules.subtype_gy_return_power_life import (
    MECHANIC,
    TEMPLATE,
    subtype_gy_return_power_life_effect,
    subtype_gy_return_power_life_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PATTERN = re.compile(
    r"return target (?P<subtype>[A-Za-z][A-Za-z'-]*) card from your graveyard to your hand\. "
    r"You gain life equal to that card['\u2019]s power\.",
    re.IGNORECASE,
)

_SUPPORTED_TRIGGER_BINDINGS = frozenset({
    ("permanent.enter", "source_enters_or_attacks"),
    ("permanent.enter", "source_enters"),
    ("creature.attacks", "source_attacks"),
})


def subtype_gy_return_power_life_template(text: str) -> CompiledEffectTemplate | None:
    """Compile 'Return target <Subtype> card from your graveyard to your hand.
    You gain life equal to that card's power.'

    Strictly fails closed on malformed clauses, non-canonical subtypes, altered zones,
    multi-target/optional/conditional phrasing, toughness/mana-value stats, or extra clauses.
    """
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().split())
    if not normalized:
        return None
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    canonical = canonical_creature_subtype(match.group("subtype"))
    if canonical is None:
        return None
    return (
        TEMPLATE,
        (subtype_gy_return_power_life_effect(canonical),),
        subtype_gy_return_power_life_target_schema(canonical),
        (MECHANIC, "cr-115-targets", "cr-119-life"),
    )


def subtype_gy_return_power_life_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield source entry/attack trigger whose body matches this closed template."""
    if (
        getattr(binding, "active_zone", None) != "battlefield"
        or getattr(binding, "body", None) != body
        or (binding.event.value, getattr(binding, "variant", None)) not in _SUPPORTED_TRIGGER_BINDINGS
    ):
        return None
    return subtype_gy_return_power_life_template(body)


__all__ = [
    "subtype_gy_return_power_life_template",
    "subtype_gy_return_power_life_trigger_template",
]
