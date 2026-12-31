"""Neutral compiler template for optional land-subtype search to target player tapped."""

from __future__ import annotations

from ..library_search_selectors import SEARCH_LAND_SUBTYPES
from ..rules.land_search_recipient import (
    MECHANIC,
    TEMPLATE,
    land_search_recipient_effect,
)
from . import regex_working_set as re
from .descriptor_template_common import player_target_schema
from .effect_template_result import CompiledEffectTemplate


_VOWEL_INITIAL_LAND_SUBTYPES = frozenset({"island"})
_SUBTYPE_PATTERN = "|".join(
    sorted(SEARCH_LAND_SUBTYPES, key=lambda item: (-len(item), item))
)
_BODY_TEXT = (
    rf"(?P<optional>you may )?search your library for (?P<article>an?) "
    rf"(?P<subtype>{_SUBTYPE_PATTERN}) card, "
    r"put it onto the battlefield tapped under target player's control, then shuffle\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"when this creature enters, {_BODY_TEXT}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _article_matches_subtype(article: str, subtype: str) -> bool:
    expected = "an" if subtype in _VOWEL_INITIAL_LAND_SUBTYPES else "a"
    return article.casefold() == expected


def _compiled(*, land_subtype: str, optional: bool) -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (
            land_search_recipient_effect(
                controller="$controller",
                target_player="$target.0",
                land_subtype=land_subtype,
                optional=optional,
                tapped=True,
            ),
        ),
        player_target_schema("any"),
        (
            "cr-115-targets",
            "cr-608-resolving-spells-and-abilities",
            "cr-611-continuous-effects",
            "cr-701-keyword-actions",
            MECHANIC,
        ),
    )


def land_search_recipient_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile '[You may] search your library for a/an <land_subtype> card,
    put it onto the battlefield tapped under target player's control, then shuffle.'

    Strictly fails closed on non-permanent or unknown sources, unsupported land
    subtypes, mismatched articles, basic-only wording, untapped entry, altered
    recipient wording, compound selectors, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    subtype = match["subtype"].casefold()
    if subtype not in SEARCH_LAND_SUBTYPES:
        return None
    if not _article_matches_subtype(match["article"], subtype):
        return None
    return _compiled(
        land_subtype=subtype,
        optional=match["optional"] is not None,
    )


def land_search_recipient_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, [you may] search your library for a/an
    <land_subtype> card, put it onto the battlefield tapped under target player's
    control, then shuffle.'
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    subtype = match["subtype"].casefold()
    if subtype not in SEARCH_LAND_SUBTYPES:
        return None
    if not _article_matches_subtype(match["article"], subtype):
        return None
    return _compiled(
        land_subtype=subtype,
        optional=match["optional"] is not None,
    )


def land_search_recipient_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-entry trigger whose body matches this closed template."""
    if (binding.event.value, binding.active_zone) != ("permanent.enter.self", "battlefield"):
        return None
    return land_search_recipient_body_template(body, source_is_permanent=True)


__all__ = [
    "land_search_recipient_body_template",
    "land_search_recipient_template",
    "land_search_recipient_trigger_template",
]
