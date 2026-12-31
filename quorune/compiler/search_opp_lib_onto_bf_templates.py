"""Neutral compiler template for targeted opponent-library searches onto the battlefield."""

from __future__ import annotations

from ..rules.search_opp_lib_onto_bf import (
    ACTIVE_ZONE,
    EVENT,
    MECHANIC,
    SUPPORTED_CARD_TYPES,
    TEMPLATE,
    search_opp_lib_onto_bf_effect,
    search_opp_lib_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_FULL_PATTERN = re.compile(
    r"Search target opponent's library for (?P<article>a|an) (?P<card_type>creature|artifact) card "
    r"and put (?:that card|it) onto the battlefield under your control\. "
    r"Then that player shuffles(?: (?:their|that) library)?\.?",
    re.IGNORECASE,
)

_EXPECTED_ARTICLES = {
    "artifact": "an",
    "creature": "a",
}


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def search_opp_lib_onto_bf_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Search target opponent's library for a [creature|artifact] card and put
    that card onto the battlefield under your control. Then that player shuffles.'

    Fails closed on permanent sources, unsupported card types, mismatched articles,
    non-opponent scopes ('target player', 'your library'), alternate destinations,
    controller mismatches, missing shuffle clauses, optional phrasing, and trailing text.
    """
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    card_type = match["card_type"].casefold()
    article = match["article"].casefold()
    if card_type not in SUPPORTED_CARD_TYPES or _EXPECTED_ARTICLES.get(card_type) != article:
        return None
    effect = search_opp_lib_onto_bf_effect(
        controller="$controller",
        card_type=card_type,
    )
    return (
        TEMPLATE,
        (effect,),
        search_opp_lib_target_schema(),
        (
            MECHANIC,
        ),
    )


def search_opp_lib_onto_bf_spell_template(
    binding,
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile a stack-resolving spell binding matching this closed template."""
    if (
        binding is None
        or getattr(binding, "event", None) != EVENT
        or getattr(binding, "active_zone", None) != ACTIVE_ZONE
        or getattr(binding, "text", None) != text
    ):
        return None
    return search_opp_lib_onto_bf_template(text, source_is_permanent=False)


__all__ = [
    "search_opp_lib_onto_bf_spell_template",
    "search_opp_lib_onto_bf_template",
]
