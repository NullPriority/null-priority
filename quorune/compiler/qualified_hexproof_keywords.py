from __future__ import annotations

"""Compile closed printed variants; runtime consumes keyword values only."""

from ..qualified_hexproof import HEXPROOF_COLORS, HEXPROOF_TYPES, QUALIFIED_HEXPROOF_KEYWORDS


def qualified_hexproof_keywords(text):
    value=' '.join(text.casefold().strip().rstrip('.').split())
    if not value.startswith('hexproof from '):return None
    quality=value.removeprefix('hexproof from ')
    if quality=='each color':return tuple('hexproof from '+color for color in HEXPROOF_COLORS)
    if ", and " in quality:
        *first, last = quality.split(", ")
        types = (*first, last.removeprefix("and "))
        if (not last.startswith("and ") or len(types) < 3 or len(set(types)) != len(types)
                or not set(types).issubset(HEXPROOF_TYPES)):
            return None
        return tuple("hexproof from " + kind for kind in types)
    values=tuple('hexproof from '+part for part in quality.split(' and from '))
    return values if all(v in QUALIFIED_HEXPROOF_KEYWORDS for v in values) else None
