"""Neutral compiler template for becomes-blocked shrink-per-extra-blocker triggers."""

from __future__ import annotations

from ..rules.blocked_shrink_beyond_first import (
    CORE_MECHANICS,
    TEMPLATE,
    blocked_shrink_beyond_first_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"it gets -(?P<power>\d+)/-(?P<toughness>\d+) until end of turn "
    r"for each creature blocking it beyond the first\.?",
    re.IGNORECASE,
)

_FULL_SELF_PATTERN = re.compile(
    r"Whenever (?:this creature|~) becomes blocked, "
    r"it gets -(?P<power>\d+)/-(?P<toughness>\d+) until end of turn "
    r"for each creature blocking it beyond the first\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _build_compiled(power_digits: str, toughness_digits: str) -> CompiledEffectTemplate | None:
    power_delta = -int(power_digits)
    toughness_delta = -int(toughness_digits)
    try:
        effect = blocked_shrink_beyond_first_effect(power_delta, toughness_delta)
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        CORE_MECHANICS,
    )


def blocked_shrink_beyond_first_body(body: str) -> CompiledEffectTemplate | None:
    """Compile 'it gets -P/-T until end of turn for each creature blocking it beyond the first.'"""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _build_compiled(match.group("power"), match.group("toughness"))


def blocked_shrink_beyond_first_template(
    text: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever <self> becomes blocked, it gets -P/-T until end of turn
    for each creature blocking it beyond the first.'

    Accepts ``this creature`` or ``~`` as self-reference by default, and also
    accepts an explicit ``card_name`` when supplied by the caller. Fails closed
    on zero/positive deltas, altered trigger events, missing duration, missing
    ``beyond the first``, optionality, or trailing clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_SELF_PATTERN.fullmatch(normalized)
    if match is None and type(card_name) is str:
        name = _normalize(card_name)
        if name:
            named_pattern = re.compile(
                rf"Whenever {re.escape(name)} becomes blocked, "
                r"it gets -(?P<power>\d+)/-(?P<toughness>\d+) until end of turn "
                r"for each creature blocking it beyond the first\.?",
                re.IGNORECASE,
            )
            match = named_pattern.fullmatch(normalized)
    if match is None:
        return None
    return _build_compiled(match.group("power"), match.group("toughness"))


__all__ = [
    "blocked_shrink_beyond_first_body",
    "blocked_shrink_beyond_first_template",
]
