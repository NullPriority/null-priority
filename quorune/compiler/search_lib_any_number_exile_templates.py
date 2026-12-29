"""Neutral compiler template for searching your library for any number of matching cards and exiling them.

Matches closed wordings of the form:
    Search your library for any number of <land|nonland> cards, exile them,
    then shuffle.

Strictly fails closed on permanent sources, unsupported card filters, fixed or
bounded counts, non-exile destinations, missing shuffle clauses, opponent
libraries, and trailing extra clauses.
"""

from __future__ import annotations

from ..rules.search_lib_any_number_exile import (
    ALLOWED_CARD_FILTERS,
    MECHANIC,
    TEMPLATE,
    search_lib_any_number_exile_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_FULL_PATTERN = re.compile(
    r"search your library for any number of (?P<card_filter>land|nonland) cards, "
    r"exile them, then shuffle\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def search_lib_any_number_exile_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Search your library for any number of <land|nonland> cards, exile them, then shuffle.'

    Fails closed on permanent sources, unsupported filters, bounded counts,
    other destinations, missing shuffles, non-controller subjects, or extra
    clauses.
    """
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    card_filter = match["card_filter"].casefold()
    if card_filter not in ALLOWED_CARD_FILTERS:
        return None
    return (
        TEMPLATE,
        (
            search_lib_any_number_exile_effect(
                card_filter=card_filter,
                controller="$controller",
            ),
        ),
        None,
        (
            MECHANIC,
        ),
    )


__all__ = [
    "search_lib_any_number_exile_template",
]
