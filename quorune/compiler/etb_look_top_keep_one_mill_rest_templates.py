"""Neutral compiler template for ETB private look-top-N, optional keep 1 on top, rest to graveyard."""

from __future__ import annotations

from typing import Any

from ..rules.etb_look_top_keep_one_mill_rest import (
    MECHANIC,
    TEMPLATE,
    etb_look_top_keep_one_mill_rest_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_BODY_TEXT = (
    rf"look at the top (?P<count>{FIXED_COUNT_PATTERN}) cards of your library\. "
    r"you may put one of (?:those cards|them) back on top of your library\. "
    r"put the rest(?: of the cards)? into your graveyard\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_ETB_PATTERN = re.compile(
    rf"when this (?:creature|artifact|enchantment|land|planeswalker|battle|permanent) "
    rf"enters(?: the battlefield)?, {_BODY_TEXT}",
    re.IGNORECASE,
)

_MECHANICS = (
    "cr-400-zones",
    "cr-401-library",
    "cr-404-graveyard",
    "cr-608-resolving-spells-and-abilities",
    "cr-701-keyword-actions",
    "fixed-library-selection",
    MECHANIC,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match: Any) -> CompiledEffectTemplate | None:
    try:
        look_count = fixed_number(match.group("count"))
    except (KeyError, ValueError):
        return None
    if type(look_count) is not int or look_count < 2:
        return None
    try:
        effect = etb_look_top_keep_one_mill_rest_effect(
            look_count=look_count,
            controller="$controller",
        )
    except ValueError:
        return None
    return (TEMPLATE, (effect,), None, _MECHANICS)


def etb_look_top_keep_one_mill_rest_body_template(
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile 'Look at the top <N> cards of your library. You may put one of those cards
    back on top of your library. Put the rest into your graveyard.'

    Strictly fails closed on:
    - look counts < 2 or dynamic X counts
    - 'reveal' instead of 'look at'
    - mandatory keep (missing 'you may')
    - keeping more than one card
    - remainder going to bottom of library, exile, or hand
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


def etb_look_top_keep_one_mill_rest_template(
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


def etb_look_top_keep_one_mill_rest_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield permanent.enter self trigger whose body matches this template."""
    if binding is None:
        return None
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    variant = getattr(binding, "variant", None)
    if (event, active_zone) not in (
        ("permanent.enter", "battlefield"),
        ("permanent.enter.self", "battlefield"),
    ):
        return None
    if variant not in (None, "self", "source_enters"):
        return None
    return etb_look_top_keep_one_mill_rest_body_template(body)


__all__ = [
    "etb_look_top_keep_one_mill_rest_body_template",
    "etb_look_top_keep_one_mill_rest_template",
    "etb_look_top_keep_one_mill_rest_trigger_template",
]
