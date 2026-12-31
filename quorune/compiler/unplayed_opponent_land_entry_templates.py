"""Neutral compiler template for unplayed opponent land-entry optional subtype search."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..library_search_selectors import SEARCH_LAND_SUBTYPES
from ..replacement.immutable import thaw_value
from ..rules.unplayed_opponent_land_entry import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    VARIANT,
    unplayed_opponent_land_entry_condition,
    unplayed_opponent_land_entry_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_VOWEL_INITIAL_LAND_SUBTYPES = frozenset({"island"})
_SUBTYPE_PATTERN = "|".join(
    sorted(SEARCH_LAND_SUBTYPES, key=lambda item: (-len(item), item))
)
_ABILITY_WORD_PREFIX = r"(?:[A-Za-z][A-Za-z0-9' -]*? \u2014 )?"
_BODY_TEXT = (
    rf"you may search your library for (?P<article>an?) "
    rf"(?P<subtype>{_SUBTYPE_PATTERN}) card, "
    r"put it onto the battlefield tapped, then shuffle\. "
    r"do this only once each turn\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"{_ABILITY_WORD_PREFIX}"
    r"whenever one or more lands enter(?: the battlefield)? "
    r"under an opponent's control without being played, "
    rf"{_BODY_TEXT}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _article_matches_subtype(article: str, subtype: str) -> bool:
    expected = "an" if subtype in _VOWEL_INITIAL_LAND_SUBTYPES else "a"
    return article.casefold() == expected


def _compiled(*, land_subtype: str) -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (
            unplayed_opponent_land_entry_effect(
                controller="$controller",
                land_subtype=land_subtype,
                optional=True,
                tapped=True,
                once_per_turn=True,
            ),
        ),
        None,
        CORE_MECHANICS,
    )


def _compile_match(match: Any) -> CompiledEffectTemplate | None:
    subtype = match["subtype"].casefold()
    if subtype not in SEARCH_LAND_SUBTYPES:
        return None
    if not _article_matches_subtype(match["article"], subtype):
        return None
    return _compiled(land_subtype=subtype)


def unplayed_opponent_land_entry_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'You may search your library for a/an <land_subtype> card, put it
    onto the battlefield tapped, then shuffle. Do this only once each turn.'

    Strictly fails closed on non-permanent or unknown sources, unsupported land
    subtypes, mismatched articles, basic-only wording, untapped entry, missing
    once-per-turn clause, trigger-only-once wording, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def unplayed_opponent_land_entry_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile '[<Ability word> — ]Whenever one or more lands enter[ the battlefield]
    under an opponent's control without being played, you may search your library
    for a/an <land_subtype> card, put it onto the battlefield tapped, then shuffle.
    Do this only once each turn.'

    Strictly fails closed on non-permanent or unknown sources, malformed ability-
    word prefixes, missing 'without being played', missing 'one or more', altered
    controller scope, unsupported land subtypes, mismatched articles, basic-only
    selectors, untapped entry, missing/altered once-per-turn limits, or trailing
    extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    if normalized.count("\u2014") > 1:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def unplayed_opponent_land_entry_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield grouped unplayed-opponent-land-entry trigger binding."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (
            event_value,
            getattr(binding, "active_zone", None),
            getattr(binding, "variant", None),
        )
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return None
    try:
        if thaw_value(event_condition) != unplayed_opponent_land_entry_condition():
            return None
    except (TypeError, ValueError):
        return None
    return unplayed_opponent_land_entry_body_template(body, source_is_permanent=True)


__all__ = [
    "unplayed_opponent_land_entry_body_template",
    "unplayed_opponent_land_entry_template",
    "unplayed_opponent_land_entry_trigger_template",
]
