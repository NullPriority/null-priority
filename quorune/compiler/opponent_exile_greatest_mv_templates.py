"""Neutral compiler template for targeted-opponent greatest-MV permanent exile."""

from __future__ import annotations

from ..rules.opponent_exile_greatest_mv import (
    CORE_MECHANICS,
    SUPPORTED_TYPES,
    TEMPLATE,
    opponent_exile_greatest_mv_effect,
    opponent_exile_greatest_mv_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_FULL_PATTERN = re.compile(
    r"Target opponent exiles a creature or planeswalker they control "
    r"with the greatest mana value among creatures and planeswalkers they control\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def opponent_exile_greatest_mv_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact targeted-opponent greatest-mana-value exile clause.

    Matches:
        "Target opponent exiles a creature or planeswalker they control with the
        greatest mana value among creatures and planeswalkers they control."

    Strictly fails closed on permanent sources, altered actors/targets/verbs/
    metrics/type sets, optionality, targeting qualifiers, parentheticals, or
    trailing clauses.
    """
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (
            opponent_exile_greatest_mv_effect(
                actor="$controller",
                target="$target.0",
                types_any=SUPPORTED_TYPES,
            ),
        ),
        opponent_exile_greatest_mv_target_schema(opponent_only=True),
        CORE_MECHANICS,
    )


__all__ = ["opponent_exile_greatest_mv_template"]
