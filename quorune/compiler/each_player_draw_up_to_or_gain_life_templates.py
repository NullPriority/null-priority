"""Neutral compiler template for APNAP optional draw-up-to or gain-life effects."""

from __future__ import annotations

from ..rules.each_player_draw_up_to_or_gain_life import (
    MECHANIC,
    TEMPLATE,
    each_player_draw_up_to_or_gain_life_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_NUMBER_WORDS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

_COUNT_TOKEN = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
_PATTERN = re.compile(
    rf"each player may draw up to (?P<max_draws>{_COUNT_TOKEN}) cards?\. "
    rf"for each card less than (?P<ref_draws>{_COUNT_TOKEN}) a player draws this way, "
    rf"that player gains (?P<life>{_COUNT_TOKEN}) life\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_positive_count(token: str) -> int | None:
    lowered = token.casefold()
    if lowered in _NUMBER_WORDS:
        return _NUMBER_WORDS[lowered]
    if lowered.isdigit():
        value = int(lowered)
        return value if value > 0 else None
    return None


def each_player_draw_up_to_or_gain_life_template(
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile 'Each player may draw up to N cards. For each card less than N a player
    draws this way, that player gains M life.'

    Fails closed on mismatched draw counts, non-positive counts, altered subjects,
    optional life gain, life loss, or trailing extra clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    max_draws = _parse_positive_count(match.group("max_draws"))
    ref_draws = _parse_positive_count(match.group("ref_draws"))
    life_per_skipped = _parse_positive_count(match.group("life"))
    if max_draws is None or ref_draws is None or life_per_skipped is None:
        return None
    if max_draws != ref_draws:
        return None
    return (
        TEMPLATE,
        (
            each_player_draw_up_to_or_gain_life_effect(
                controller="$controller",
                max_draws=max_draws,
                life_per_skipped=life_per_skipped,
            ),
        ),
        None,
        (
            "cr-119-life",
            "cr-121-drawing-a-card",
            MECHANIC,
        ),
    )


__all__ = [
    "each_player_draw_up_to_or_gain_life_template",
]
