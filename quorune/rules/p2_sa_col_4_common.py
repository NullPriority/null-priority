"""Shared type-line and card-type helpers for ``quorune.rules.p2_sa_49..64``.

Builds directly on :mod:`quorune.rules.p2_common` to eliminate duplicated
standard card-type sets and syntactic type-line predicates across the slice.
"""

from __future__ import annotations

from .p2_common import PERMANENT_TYPES, primary_types, split_type_line

STANDARD_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)

_ARTIFACT_OR_ENCHANTMENT: frozenset[str] = frozenset({"artifact", "enchantment"})

__all__ = [
    "STANDARD_CARD_TYPES",
    "extract_standard_card_types",
    "is_artifact_or_enchantment_type_line",
    "is_permanent_type_line",
]


def extract_standard_card_types(type_line: str) -> frozenset[str]:
    """Return only official MTG card types present on ``type_line`` (ignores supertypes/subtypes)."""
    primary, _ = split_type_line(type_line)
    return primary & STANDARD_CARD_TYPES


def is_permanent_type_line(type_line: str) -> bool:
    """Return ``True`` iff ``type_line`` includes a permanent card type."""
    return bool(primary_types(type_line) & PERMANENT_TYPES)


def is_artifact_or_enchantment_type_line(type_line: str) -> bool:
    """Return ``True`` iff ``type_line`` includes ``artifact`` or ``enchantment``."""
    return bool(primary_types(type_line) & _ARTIFACT_OR_ENCHANTMENT)
