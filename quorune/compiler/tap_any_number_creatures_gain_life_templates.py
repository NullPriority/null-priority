"""Neutral compiler template for tapping any number of untapped creatures you control to gain life.

Matches closed wordings of the form:
    Tap any number of untapped creatures you control. You gain <N> life for
    each creature tapped this way.

Parameterizes the positive integer life gained per tapped creature (digits or
English number words). Strictly fails closed on permanent sources, missing
``untapped`` qualifiers, non-controller subjects, zero/negative/variable
amounts, and trailing extra clauses.
"""

from __future__ import annotations

from ..rules.tap_any_number_creatures_gain_life import (
    MECHANIC,
    TEMPLATE,
    tap_any_number_creatures_gain_life_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_FULL_PATTERN = re.compile(
    rf"tap any number of untapped creatures you control\. "
    rf"you gain (?P<amount>{FIXED_COUNT_PATTERN}) life for each creature tapped this way\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_positive_amount(raw: str) -> int | None:
    try:
        value = fixed_number(raw.casefold())
    except (KeyError, ValueError):
        return None
    if type(value) is not int or value < 1:
        return None
    return value


def tap_any_number_creatures_gain_life_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Tap any number of untapped creatures you control. You gain N life
    for each creature tapped this way.'

    Fails closed on permanent sources, missing 'untapped', non-creature types,
    non-controller subjects, non-positive or variable amounts, or extra clauses.
    """
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    amount = _parse_positive_amount(match["amount"])
    if amount is None:
        return None
    return (
        TEMPLATE,
        (
            tap_any_number_creatures_gain_life_effect(
                life_per_creature=amount,
                controller="$controller",
            ),
        ),
        None,
        (
            "cr-119-life",
            MECHANIC,
        ),
    )


__all__ = [
    "tap_any_number_creatures_gain_life_template",
]
