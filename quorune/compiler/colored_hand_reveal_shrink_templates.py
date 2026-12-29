"""Neutral compiler template for optional colored-hand reveal target shrink triggers."""

from __future__ import annotations

from ..rules.colored_hand_reveal_shrink import (
    COLOR_LETTERS,
    MECHANIC,
    TEMPLATE,
    colored_hand_reveal_shrink_effect,
    colored_hand_reveal_shrink_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_TEXT = (
    r"you may reveal X (?P<color>white|blue|black|red|green) cards in your hand\. "
    r"if you do, target creature gets -X/-X until end of turn\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"when this creature enters, {_BODY_TEXT}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compiled(color_word: str) -> CompiledEffectTemplate:
    color = COLOR_LETTERS[color_word.casefold()]
    return (
        TEMPLATE,
        (colored_hand_reveal_shrink_effect(color=color, controller="$controller"),),
        colored_hand_reveal_shrink_target_schema(),
        (
            "cr-115-targets",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            "cr-611-continuous-effects",
            "cr-701-keyword-actions",
            MECHANIC,
        ),
    )


def colored_hand_reveal_shrink_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'you may reveal X <color> cards in your hand. If you do, target creature
    gets -X/-X until end of turn.'

    Strictly fails closed on non-permanent or unknown sources and any altered wording.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compiled(match["color"])


def colored_hand_reveal_shrink_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, you may reveal X <color> cards in your hand.
    If you do, target creature gets -X/-X until end of turn.'

    Strictly fails closed on non-permanent or unknown sources, non-ETB timing,
    mandatory wording, non-creature targets, altered stat deltas, missing duration,
    unsupported colors, 'any number of' wording, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compiled(match["color"])


def colored_hand_reveal_shrink_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-entry trigger whose body matches this closed template."""
    if (binding.event.value, binding.active_zone) != ("permanent.enter.self", "battlefield"):
        return None
    return colored_hand_reveal_shrink_body_template(body, source_is_permanent=True)


__all__ = [
    "colored_hand_reveal_shrink_body_template",
    "colored_hand_reveal_shrink_template",
    "colored_hand_reveal_shrink_trigger_template",
]
