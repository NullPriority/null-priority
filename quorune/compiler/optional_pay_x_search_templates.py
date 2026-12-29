"""Neutral compiler template for self-entry optional pay-{X} subtype library search triggers."""

from __future__ import annotations

from ..rules.optional_pay_x_search import (
    MECHANIC,
    TEMPLATE,
    optional_pay_x_search_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_TAIL = (
    r"you may pay \{X\}\. "
    r"If you do, search your library for (?:a|an) (?P<subtype>[A-Za-z]+(?: [A-Za-z]+)*) card "
    r"with mana value X or less, put that card onto the battlefield, then shuffle\.?"
)

_FULL_SELF_PATTERN = re.compile(
    rf"When (?:this creature|it) enters(?: the battlefield)?, {_BODY_TAIL}",
    re.IGNORECASE,
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)

_EXACT_X_PAYMENT_PATTERN = re.compile(r"you may pay \{X\}\.")
_EXACT_MV_BOUND_PATTERN = re.compile(r"with mana value X or less,")


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_subtype(raw_subtype: str) -> str | None:
    words = raw_subtype.split()
    if not words or any(not word.isalpha() or not word[0].isupper() or not word[1:].islower() for word in words):
        return None
    return " ".join(words)


def _compile_match(raw_body: str, match) -> CompiledEffectTemplate | None:
    # Keep {X} and bound token casing strict to avoid silently accepting malformed cost text.
    if _EXACT_X_PAYMENT_PATTERN.search(raw_body) is None or _EXACT_MV_BOUND_PATTERN.search(raw_body) is None:
        return None
    subtype = _parse_subtype(match["subtype"])
    if subtype is None:
        return None
    try:
        effect = optional_pay_x_search_effect(
            controller="$controller",
            subtype=subtype,
            destination="battlefield",
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-107-numbers-and-symbols",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            "cr-701-23-search",
            "cr-701-24-shuffle",
            MECHANIC,
        ),
    )


def _full_pattern_for_source(source_name: str | None) -> re.Pattern[str]:
    if not source_name or not source_name.strip():
        return _FULL_SELF_PATTERN
    escaped = re.escape(_normalize(source_name))
    return re.compile(
        rf"When (?:this creature|it|{escaped}) enters(?: the battlefield)?, {_BODY_TAIL}",
        re.IGNORECASE,
    )


def optional_pay_x_search_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    source_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, you may pay {X}. If you do, search your library
    for a(n) <Subtype> card with mana value X or less, put that card onto the battlefield,
    then shuffle.'

    Strictly fails closed on non-permanent sources, mandatory payment, fixed or colored mana
    costs, altered destinations/modifiers, non-'X or less' mana value bounds, missing shuffle,
    reserved non-subtype words, lowercase subtype casing, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    pattern = _full_pattern_for_source(source_name)
    match = pattern.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(normalized, match)


def optional_pay_x_search_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after the self-entry prefix has been stripped."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(normalized, match)


def optional_pay_x_search_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield permanent.enter.self trigger with no intervening condition."""
    if (
        binding is None
        or (
            getattr(getattr(binding, "event", None), "value", None),
            getattr(binding, "active_zone", None),
        )
        != ("permanent.enter.self", "battlefield")
        or getattr(binding, "event_condition", None) is not None
    ):
        return None
    return optional_pay_x_search_body_template(body, source_is_permanent=True)


__all__ = [
    "optional_pay_x_search_body_template",
    "optional_pay_x_search_template",
    "optional_pay_x_search_trigger_template",
]
