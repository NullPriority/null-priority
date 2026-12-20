"""Shared constants and helpers for ``quorune.rules.p2_sa_65`` through ``p2_sa_80``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

OUTLAW_CREATURE_TYPES: frozenset[str] = frozenset(
    {"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}
)


def is_outlaw(obj: Mapping[str, Any]) -> bool:
    """Return True iff ``obj`` has at least one outlaw subtype (CR 700.12).

    "Outlaw" is not itself a creature type; Assassins, Mercenaries, Pirates,
    Rogues, and Warlocks are outlaws regardless of how many of those types apply.
    """
    subtypes = {str(s) for s in obj.get("subtypes", ())}
    return bool(subtypes & OUTLAW_CREATURE_TYPES)


__all__ = [
    "OUTLAW_CREATURE_TYPES",
    "is_outlaw",
]
