"""Shared helpers and constants extracted from ``p2_sa_01``..``p2_sa_16``."""

from __future__ import annotations

from collections.abc import Iterable
import re

MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
VARIABLE_MANA_SYMBOLS: frozenset[str] = frozenset({"X", "Y", "Z"})

# Shared Magic supertypes (CR 205.4a), core card types (CR 205.2a), and
# non-creature subtype baselines preserved during Assimilate (CR 205.3).
ASSIMILATE_SUPERTYPES: frozenset[str] = frozenset(
    {"basic", "legendary", "ongoing", "snow", "world"}
)
ASSIMILATE_BASE_CARD_TYPES: frozenset[str] = frozenset(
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


def mana_value_from_cost_symbols(
    symbols: Iterable[str],
    *,
    variable_symbols: frozenset[str] = VARIABLE_MANA_SYMBOLS,
) -> int:
    """Compute mana value from bare mana symbols (CR 202.3 / 202.3e / 202.3f)."""
    total = 0
    for raw in symbols:
        token = raw.strip().upper()
        if not token or token in variable_symbols:
            continue
        if token.isdigit():
            total += int(token)
        elif "/" in token:
            numeric = [int(p) for p in (part.strip() for part in token.split("/")) if p.isdigit()]
            total += max(numeric) if numeric else 1
        else:
            total += 1
    return total


def mana_value_from_cost(
    mana_cost: str | None,
    *,
    variable_symbols: frozenset[str] = VARIABLE_MANA_SYMBOLS,
) -> int:
    """Compute mana value from a braced mana cost string, treating ``variable_symbols`` as 0."""
    if not mana_cost or not mana_cost.strip():
        return 0
    return mana_value_from_cost_symbols(
        MANA_SYMBOL_RE.findall(mana_cost),
        variable_symbols=variable_symbols,
    )


__all__ = [
    "ASSIMILATE_BASE_ARTIFACT_SUBTYPES",
    "ASSIMILATE_BASE_CARD_TYPES",
    "ASSIMILATE_BASE_LAND_SUBTYPES",
    "ASSIMILATE_BASE_NON_CREATURE_SUBTYPES",
    "ASSIMILATE_ENCHANTMENT_SUBTYPES",
    "ASSIMILATE_SUPERTYPES",
    "MANA_SYMBOL_RE",
    "VARIABLE_MANA_SYMBOLS",
    "mana_value_from_cost",
    "mana_value_from_cost_symbols",
]
