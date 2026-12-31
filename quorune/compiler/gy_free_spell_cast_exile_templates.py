"""Neutral compiler templates for free graveyard spell cast with exile replacement.

Supports two closed ETB variants sharing the same neutral runtime owner:
1. Untargeted controlled-subtype-count bound:
   "You may cast an instant or sorcery spell with mana value less than or equal to
   the number of <Subtypes> you control from a graveyard without paying its mana cost.
   If that spell would be put into a graveyard, exile it instead."
2. Reflexive optional {X} payment + targeted exact-MV cast:
   "You may pay {X}. When you do, you may cast target instant or sorcery card with
   mana value X from a graveyard without paying its mana cost. If that spell would be
   put into a graveyard, exile it instead."
"""

from __future__ import annotations

from typing import Any

from ..creature_subtypes import canonical_creature_subtype_surface
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..reflexive_trigger_model import REFLEXIVE_PAYMENT_MECHANIC
from ..rules.gy_free_spell_cast_exile import (
    MECHANIC,
    REFLEXIVE_X_MECHANIC,
    REFLEXIVE_X_TEMPLATE,
    SUBTYPE_BOUND_MECHANIC,
    SUBTYPE_BOUND_TEMPLATE,
    reflexive_paid_x_payment_effect,
    subtype_count_free_cast_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_SUBTYPE_COUNT_PATTERN = re.compile(
    r"you may cast an instant or sorcery spell with mana value less than or equal to "
    r"the number of (?P<subtype>[a-z'\u2019 -]+?) you control from a graveyard "
    r"without paying its mana cost\. "
    r"if that spell would be put into a graveyard, exile it instead\.?",
    re.IGNORECASE,
)

_REFLEXIVE_X_PATTERN = re.compile(
    r"you may pay \{x\}\. when you do, "
    r"you may cast target instant or sorcery card with mana value x from a graveyard "
    r"without paying its mana cost\. "
    r"if that spell would be put into a graveyard, exile it instead\.?",
    re.IGNORECASE,
)


def _normalize_body(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def gy_free_spell_cast_exile_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile either closed graveyard free-cast + exile-replacement trigger body.

    Strictly fails closed on non-permanent/unknown sources, unknown creature subtypes,
    narrowed graveyard scopes ('your graveyard'), paid casts, missing exile riders,
    or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize_body(text)
    if not normalized:
        return None

    if subtype_match := _SUBTYPE_COUNT_PATTERN.fullmatch(normalized):
        subtype = canonical_creature_subtype_surface(subtype_match["subtype"])
        if subtype is None:
            return None
        effect = subtype_count_free_cast_effect(subtype, owner_relation="any", player="$controller")
        return (
            SUBTYPE_BOUND_TEMPLATE,
            (effect,),
            None,
            (
                "cr-107-numbers-and-symbols",
                "cr-601-casting-spells",
                "cr-608-resolving-spells-and-abilities",
                "cr-614-replacement-effects",
                MECHANIC,
                SUBTYPE_BOUND_MECHANIC,
            ),
        )

    if _REFLEXIVE_X_PATTERN.fullmatch(normalized):
        effect = reflexive_paid_x_payment_effect(owner_relation="any", player="$controller")
        return (
            REFLEXIVE_X_TEMPLATE,
            (effect,),
            None,
            (
                "cr-107-numbers-and-symbols",
                "cr-115-targets",
                "cr-601-casting-spells",
                "cr-603-handling-triggered-abilities",
                "cr-614-replacement-effects",
                FIXED_EFFECT_PAYMENT_MECHANIC,
                REFLEXIVE_PAYMENT_MECHANIC,
                MECHANIC,
                REFLEXIVE_X_MECHANIC,
            ),
        )

    return None


def gy_free_spell_cast_exile_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-entry trigger whose body matches either closed variant."""
    if (binding.event.value, binding.active_zone) != ("permanent.enter.self", "battlefield"):
        return None
    return gy_free_spell_cast_exile_template(body, source_is_permanent=True)


__all__ = [
    "gy_free_spell_cast_exile_template",
    "gy_free_spell_cast_exile_trigger_template",
]
