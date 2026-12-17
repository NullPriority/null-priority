"""Expand printed hexproof into the independent abilities consumed by targeting."""

from __future__ import annotations

from ..qualified_hexproof import (
    HEXPROOF_COLORS,
    HEXPROOF_TYPES,
    QUALIFIED_HEXPROOF_KEYWORDS,
    color_hexproof_keywords,
)

_PREFIX = "hexproof from "


def expand_hexproof_qualities(quality: str) -> tuple[str, ...] | None:
    """Expand one normalized clause atomically, retaining printed instance order."""
    if ", and " in quality:
        # The compact Oracle list is restricted to distinct source types.
        *first, last = quality.split(", ")
        terms = (*first, last.removeprefix("and "))
        if (
            not last.startswith("and ")
            or len(terms) < 3
            or len(set(terms)) != len(terms)
            or not set(terms).issubset(HEXPROOF_TYPES)
        ):
            return None
    else:
        terms = tuple(quality.split(" and from "))

    variants: list[str] = []
    for term in terms:
        if term == "each color":
            variants.extend(color_hexproof_keywords(HEXPROOF_COLORS.values()))
        elif term == "each permanent type":
            # CR 110.4 is closed. CR 205.2a includes additional card types,
            # so the runtime type vocabulary cannot stand for "each card type".
            from .face_type_context import PERMANENT_CARD_TYPES

            names = {kind: name for name, kind in HEXPROOF_TYPES.items()}
            if not PERMANENT_CARD_TYPES or not PERMANENT_CARD_TYPES.issubset(names):
                return None
            variants.extend(_PREFIX + names[kind] for kind in sorted(PERMANENT_CARD_TYPES))
        else:
            variants.append(_PREFIX + term)

    if not variants or not QUALIFIED_HEXPROOF_KEYWORDS.issuperset(variants):
        return None
    return tuple(variants)


def qualified_hexproof_keywords(text: str) -> tuple[str, ...] | None:
    value = " ".join(text.casefold().strip().rstrip(".").split())
    if not value.startswith(_PREFIX):
        return None
    return expand_hexproof_qualities(value.removeprefix(_PREFIX))
