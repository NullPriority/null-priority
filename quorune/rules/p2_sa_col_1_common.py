"""Slice-specific Assimilate subtype/supertype baselines for ``p2_sa_01``..``p2_sa_16``."""

from __future__ import annotations

from collections.abc import Iterable

# Shared Magic supertypes (CR 205.4a) and non-creature subtype baselines
# preserved during Assimilate (CR 205.3).
ASSIMILATE_SUPERTYPES: frozenset[str] = frozenset(
    {"basic", "legendary", "ongoing", "snow", "world"}
)
ASSIMILATE_BASE_LAND_SUBTYPES: frozenset[str] = frozenset(
    {
        "cave",
        "desert",
        "forest",
        "gate",
        "island",
        "lair",
        "locus",
        "mine",
        "mountain",
        "plains",
        "power-plant",
        "sphere",
        "swamp",
        "tower",
        "urza's",
    }
)
ASSIMILATE_BASE_ARTIFACT_SUBTYPES: frozenset[str] = frozenset(
    {
        "attraction",
        "blood",
        "bobblehead",
        "clue",
        "contraption",
        "equipment",
        "food",
        "fortification",
        "gold",
        "incubator",
        "junk",
        "map",
        "powerstone",
        "treasure",
        "vehicle",
    }
)
ASSIMILATE_ENCHANTMENT_SUBTYPES: frozenset[str] = frozenset(
    {
        "aura",
        "background",
        "case",
        "class",
        "curse",
        "role",
        "room",
        "rune",
        "saga",
        "shard",
        "shrine",
    }
)
ASSIMILATE_BASE_NON_CREATURE_SUBTYPES: frozenset[str] = (
    ASSIMILATE_BASE_LAND_SUBTYPES
    | ASSIMILATE_BASE_ARTIFACT_SUBTYPES
    | ASSIMILATE_ENCHANTMENT_SUBTYPES
)
KLINGON_OR_WARRIOR_SUBTYPES: frozenset[str] = frozenset({"klingon", "warrior"})


def has_klingon_or_warrior_subtype(subtypes: Iterable[str]) -> bool:
    """Return True if ``subtypes`` contains ``klingon`` or ``warrior`` (case-insensitive)."""
    return any(str(tok).casefold() in KLINGON_OR_WARRIOR_SUBTYPES for tok in subtypes)


__all__ = [
    "ASSIMILATE_BASE_ARTIFACT_SUBTYPES",
    "ASSIMILATE_BASE_LAND_SUBTYPES",
    "ASSIMILATE_BASE_NON_CREATURE_SUBTYPES",
    "ASSIMILATE_ENCHANTMENT_SUBTYPES",
    "ASSIMILATE_SUPERTYPES",
    "KLINGON_OR_WARRIOR_SUBTYPES",
    "has_klingon_or_warrior_subtype",
]
