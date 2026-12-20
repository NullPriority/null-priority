"""Shared WUBRG color helpers for ``quorune.rules.p2_sa_17``–``p2_sa_32``."""

from __future__ import annotations

from collections.abc import Iterable

WUBRG_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
WUBRG_SET: frozenset[str] = frozenset(WUBRG_COLORS)

__all__ = [
    "WUBRG_COLORS",
    "WUBRG_SET",
    "count_wubrg_colors",
]


def count_wubrg_colors(colors: Iterable[str]) -> int:
    """Count distinct WUBRG colors (0 to 5), ignoring non-string or unknown tokens."""
    return len(
        {
            c.strip().upper()
            for c in colors
            if isinstance(c, str) and c.strip().upper() in WUBRG_SET
        }
    )
