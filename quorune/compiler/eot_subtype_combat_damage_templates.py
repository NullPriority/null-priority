"""Neutral compiler template for EOT subtype combat-damage delayed triggers."""

from __future__ import annotations

from ..creature_subtypes import canonical_creature_subtype
from ..rules.eot_subtype_combat_damage import (
    MECHANIC,
    TEMPLATE,
    eot_subtype_combat_damage_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PATTERN = re.compile(
    r"Until end of turn, whenever an? (?P<subtype>[A-Za-z][A-Za-z'\- ]*?) "
    r"deals combat damage to a player, "
    r"it deals that much damage to target creature that player controls\.?",
    re.IGNORECASE,
)


def eot_subtype_combat_damage_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Until end of turn, whenever a/an <Subtype> deals combat damage to a player,
    it deals that much damage to target creature that player controls.'

    Strictly validates the subtype against the pinned CR 205.3m creature subtype
    vocabulary and fails closed on non-canonical types, plurals, or extra clauses.
    """
    del source_is_permanent
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("’", "'").split())
    if not normalized:
        return None
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    subtype = canonical_creature_subtype(match["subtype"])
    if subtype is None:
        return None
    return (
        TEMPLATE,
        (eot_subtype_combat_damage_effect(subtype),),
        None,
        ("cr-120-damage", "cr-603-handling-triggered-abilities", MECHANIC),
    )


__all__ = ["eot_subtype_combat_damage_template"]
