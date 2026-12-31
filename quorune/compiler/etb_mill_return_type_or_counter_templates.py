"""Neutral compiler template for ETB mill N, optionally return a typed milled card to hand, else add counters to self."""

from __future__ import annotations

from typing import Any

from ..counter_names import normalized_counter_name
from ..rules.etb_mill_return_type_or_counter import (
    ALLOWED_CARD_TYPES,
    CORE_MECHANICS,
    TEMPLATE,
    etb_mill_return_type_or_counter_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_REMINDER_RE = re.compile(r"\s*\([^)]*\)\s*$")
_CARD_TYPE_PATTERN = "|".join(sorted(ALLOWED_CARD_TYPES, key=len, reverse=True))
_PERMANENT_SUBJECT = r"(?:creature|artifact|enchantment|land|planeswalker|battle|permanent)"

_BODY_TEXT = (
    rf"mill (?P<mill_count>{FIXED_COUNT_PATTERN}) cards?\. "
    rf"you may put (?:a|an) (?P<card_type>{_CARD_TYPE_PATTERN}) card "
    r"from among the cards milled this way into your hand\. "
    rf"if you don't, put (?P<counter_count>a|an|{FIXED_COUNT_PATTERN}) "
    rf"(?P<counter_name>[+-]\d+/[+-]\d+) counters? on this {_PERMANENT_SUBJECT}\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_ETB_PATTERN = re.compile(
    rf"when this {_PERMANENT_SUBJECT} enters(?: the battlefield)?, {_BODY_TEXT}",
    re.IGNORECASE,
)

_MECHANICS = CORE_MECHANICS


def _normalize(text: str) -> str:
    collapsed = " ".join(text.strip().replace("\u2019", "'").split())
    return _REMINDER_RE.sub("", collapsed).strip()


def _parse_counter_count(token: str) -> int | None:
    lowered = token.casefold()
    if lowered in ("a", "an"):
        return 1
    try:
        value = fixed_number(lowered)
    except ValueError:
        return None
    if type(value) is not int or value < 1:
        return None
    return value


def _compile_match(match: Any) -> CompiledEffectTemplate | None:
    try:
        mill_count = fixed_number(match.group("mill_count"))
    except (KeyError, ValueError):
        return None
    if type(mill_count) is not int or mill_count < 1:
        return None
    card_type = str(match.group("card_type")).casefold()
    if card_type not in ALLOWED_CARD_TYPES:
        return None
    counter_amount = _parse_counter_count(str(match.group("counter_count")))
    if counter_amount is None:
        return None
    counter_name = normalized_counter_name(str(match.group("counter_name")))
    try:
        effect = etb_mill_return_type_or_counter_effect(
            mill_count=mill_count,
            card_type=card_type,
            counter_name=counter_name,
            counter_amount=counter_amount,
            controller="$controller",
        )
    except ValueError:
        return None
    return (TEMPLATE, (effect,), None, _MECHANICS)


def etb_mill_return_type_or_counter_body_template(
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile 'Mill <N> cards. You may put a/an <card_type> card from among the cards
    milled this way into your hand. If you don't, put <M> <counter_name> counter(s)
    on this <permanent>.'

    Strictly fails closed on:
    - dynamic X mill or counter counts
    - unsupported card types
    - mandatory return (missing 'you may')
    - wrong destination (exile, battlefield, library top)
    - missing 'If you don't' fallback clause
    - trailing extra clauses
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_mill_return_type_or_counter_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a full self-ETB trigger line matching this closed template.

    Strictly fails closed when ``source_is_permanent`` is not True.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_ETB_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_mill_return_type_or_counter_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield permanent.enter self trigger whose body matches this template."""
    if binding is None:
        return None
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    variant = getattr(binding, "variant", None)
    if event not in {"permanent.enter", "permanent.enter.self"} or active_zone != "battlefield":
        return None
    if variant not in (None, "self", "source_enters"):
        return None
    return etb_mill_return_type_or_counter_body_template(body)


__all__ = [
    "etb_mill_return_type_or_counter_body_template",
    "etb_mill_return_type_or_counter_template",
    "etb_mill_return_type_or_counter_trigger_template",
]
