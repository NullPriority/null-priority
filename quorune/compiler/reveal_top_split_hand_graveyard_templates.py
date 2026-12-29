"""Neutral compiler template for reveal-top-N split 1 hand / rest graveyard with optional life gain."""

from __future__ import annotations

from typing import Any

from ..rules.reveal_top_split_hand_graveyard import (
    MECHANIC,
    SUPPORTED_CARD_TYPES,
    TEMPLATE,
    reveal_top_split_hand_graveyard_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_VOWEL_CARD_TYPES = frozenset({"artifact", "enchantment", "instant"})
_CARD_TYPE_PATTERN = "|".join(sorted(SUPPORTED_CARD_TYPES))

_BODY_TEXT = (
    rf"reveal the top (?P<count>{FIXED_COUNT_PATTERN}) cards of your library\. "
    r"put one(?: of them)? into your hand and the (?P<remainder>other|rest(?: of the cards)?) "
    r"into your graveyard\.?"
    rf"(?:\s+if you put (?P<article>an|a) (?P<bonus_type>{_CARD_TYPE_PATTERN}) card "
    r"into your hand this way, you gain (?P<life>[1-9][0-9]*) life\.?)?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_ETB_PATTERN = re.compile(
    rf"when this (?:creature|artifact|enchantment|land|planeswalker|battle|permanent) enters, {_BODY_TEXT}",
    re.IGNORECASE,
)

_BASE_MECHANICS = (
    "cr-400-zones",
    "cr-401-library",
    "cr-404-graveyard",
    "cr-608-resolving-spells-and-abilities",
    "cr-701-keyword-actions",
    MECHANIC,
)
_LIFE_MECHANICS = (
    *_BASE_MECHANICS,
    "cr-119-life",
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

    remainder = match.group("remainder").casefold()
    if remainder == "other" and look_count != 2:
        return None

    raw_bonus_type = match.group("bonus_type")
    raw_article = match.group("article")
    raw_life = match.group("life")

    bonus_card_type: str | None = None
    bonus_life_gain: int | None = None
    if raw_bonus_type is not None:
        bonus_card_type = raw_bonus_type.casefold()
        expected_article = "an" if bonus_card_type in _VOWEL_CARD_TYPES else "a"
        if raw_article is None or raw_article.casefold() != expected_article:
            return None
        if raw_life is None or not raw_life.isdigit():
            return None
        bonus_life_gain = int(raw_life)
        if bonus_life_gain <= 0:
            return None

    try:
        effect = reveal_top_split_hand_graveyard_effect(
            look_count=look_count,
            controller="$controller",
            bonus_card_type=bonus_card_type,
            bonus_life_gain=bonus_life_gain,
        )
    except ValueError:
        return None

    mechanics = _LIFE_MECHANICS if bonus_card_type is not None else _BASE_MECHANICS
    return (TEMPLATE, (effect,), None, mechanics)


def reveal_top_split_hand_graveyard_body_template(
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile 'Reveal the top <N> cards of your library. Put one [of them] into your hand
    and the other/rest into your graveyard. [If you put a(n) <type> card into your hand
    this way, you gain <M> life.]'

    Strictly fails closed on:
    - look counts < 2 or dynamic X counts
    - 'look at' instead of 'reveal'
    - 'the other' when N != 2
    - mismatched 'a'/'an' article or unknown card type
    - life gain <= 0, life loss, draw, or altered zones
    - optional wording or trailing extra clauses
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


def reveal_top_split_hand_graveyard_template(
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


def reveal_top_split_hand_graveyard_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield permanent.enter self trigger whose body matches this template."""
    if binding is None:
        return None
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    variant = getattr(binding, "variant", None)
    if (event, active_zone) != ("permanent.enter", "battlefield"):
        return None
    if variant not in (None, "self", "source_enters"):
        return None
    return reveal_top_split_hand_graveyard_body_template(body)


__all__ = [
    "reveal_top_split_hand_graveyard_body_template",
    "reveal_top_split_hand_graveyard_template",
    "reveal_top_split_hand_graveyard_trigger_template",
]
