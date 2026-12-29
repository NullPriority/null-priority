"""Neutral compiler template for end-step intervening-if pay-X-life X/X token triggers."""

from __future__ import annotations

from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..replacement.immutable import FrozenMap
from ..rules.life_gained_pay_token import (
    COLOR_WORD_TO_CODE,
    MECHANIC,
    SUPPORTED_KEYWORDS,
    TEMPLATE,
    WUBRG_ORDER,
    life_gained_pay_token_effect,
    life_gained_pay_token_event_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_TAIL = (
    r"you may pay X life, where X is the amount of life you gained this turn\. "
    r"If you do, create an X/X "
    r"(?P<colors>(?:white|blue|black|red|green)(?: and (?:white|blue|black|red|green))*) "
    r"(?P<subtypes>[A-Za-z]+(?: [A-Za-z]+)*) "
    r"creature token"
    r"(?: with (?P<keyword>[a-z]+(?: [a-z]+)?))?\.?"
)

_FULL_PATTERN = re.compile(
    rf"At the beginning of your end step, if you gained life this turn, {_BODY_TAIL}",
    re.IGNORECASE,
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_colors(raw_colors: str) -> tuple[str, ...] | None:
    parts = [part.strip().casefold() for part in re.split(r"\band\b", raw_colors, flags=re.IGNORECASE)]
    if not parts or any(part not in COLOR_WORD_TO_CODE for part in parts):
        return None
    codes = [COLOR_WORD_TO_CODE[part] for part in parts]
    if len(set(codes)) != len(codes):
        return None
    return tuple(code for code in WUBRG_ORDER if code in set(codes))


def _parse_subtypes(raw_subtypes: str) -> tuple[str, ...] | None:
    words = raw_subtypes.split()
    if not words or any(not word.isalpha() or not word[0].isupper() or not word[1:].islower() for word in words):
        return None
    return tuple(words)


def _parse_keywords(raw_keyword: str | None) -> tuple[str, ...] | None:
    if raw_keyword is None:
        return ()
    canonical = SUPPORTED_KEYWORDS.get(raw_keyword.strip().casefold())
    if canonical is None:
        return None
    return (canonical,)


def _compile_match(match) -> CompiledEffectTemplate | None:
    colors = _parse_colors(match["colors"])
    subtypes = _parse_subtypes(match["subtypes"])
    keywords = _parse_keywords(match["keyword"])
    if colors is None or subtypes is None or keywords is None:
        return None
    try:
        effect = life_gained_pay_token_effect(
            controller="$controller",
            colors=colors,
            subtypes=subtypes,
            keywords=keywords,
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-107-numbers-and-symbols",
            "cr-111-tokens",
            "cr-119-life",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
            MECHANIC,
        ),
    )


def life_gained_pay_token_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your end step, if you gained life this turn, you may pay
    X life, where X is the amount of life you gained this turn. If you do, create an X/X
    <color(s)> <subtype(s)> creature token [with <keyword>].'

    Strictly fails closed on non-permanent sources (when ``source_is_permanent`` is not True),
    missing intervening-if, 'each end step', non-life-gained X definitions, mandatory payment,
    altered token sizes/types, tapped modifiers, unsupported keywords, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def life_gained_pay_token_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after the controller end-step intervening-if prefix."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def life_gained_pay_token_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield step.begin trigger whose condition is controller end-step life gained."""
    if (
        binding is None
        or (getattr(getattr(binding, "event", None), "value", None), getattr(binding, "active_zone", None))
        != ("step.begin", "battlefield")
    ):
        return None
    if FrozenMap(getattr(binding, "event_condition", None) or {}) != FrozenMap(
        life_gained_pay_token_event_condition()
    ):
        return None
    return life_gained_pay_token_body_template(body, source_is_permanent=True)


__all__ = [
    "life_gained_pay_token_body_template",
    "life_gained_pay_token_template",
    "life_gained_pay_token_trigger_template",
]
