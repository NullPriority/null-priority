"""Neutral compiler template for revealing a target opponent's hand and drawing per union match."""

from __future__ import annotations

from ..rules.reveal_hand_draw_per_match import (
    COLOR_LETTERS,
    LAND_SUBTYPE_CANONICAL,
    MECHANIC,
    TEMPLATE,
    reveal_hand_draw_per_match_effect,
    reveal_hand_draw_per_match_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_FULL_PATTERN = re.compile(
    r"target opponent reveals their hand\. "
    r"you draw a card for each (?P<subtype>plains|island|swamp|mountain|forest) "
    r"and (?:each )?(?P<color>white|blue|black|red|green) card in it\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def reveal_hand_draw_per_match_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Target opponent reveals their hand. You draw a card for each
    <land subtype> and each <color> card in it.'

    Strictly fails closed on permanent sources, non-opponent targets, look-at
    wording, 'or' instead of 'and each', altered draw counts, unsupported land
    subtypes or colors, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    land_subtype = LAND_SUBTYPE_CANONICAL[match["subtype"].casefold()]
    color = COLOR_LETTERS[match["color"].casefold()]
    return (
        TEMPLATE,
        (
            reveal_hand_draw_per_match_effect(
                land_subtype=land_subtype,
                color=color,
                controller="$controller",
                target="$target.0",
            ),
        ),
        reveal_hand_draw_per_match_target_schema(),
        (
            "cr-115-targets",
            "cr-121-drawing-a-card",
            "cr-402-hand",
            MECHANIC,
        ),
    )


__all__ = [
    "reveal_hand_draw_per_match_template",
]
