"""Shared helpers extracted from ``quorune.rules.p2_sa_33``..``p2_sa_48``.

Centralizes mana-symbol extraction, parameterized mana-value calculation, and
permanent type-line classification where semantics match across multiple
Stage A modules in this slice. Reuses ``quorune.rules.p2_common``.
"""

from __future__ import annotations

from collections.abc import Iterable
import re

from .p2_common import PERMANENT_TYPES, primary_types

MANA_SYMBOL_RE: re.Pattern[str] = re.compile(r"\{([^}]+)\}")
_DEFAULT_VARIABLE_SYMBOLS: frozenset[str] = frozenset({"X"})

__all__ = [
    "MANA_SYMBOL_RE",
    "extract_mana_symbols",
    "is_permanent_type_line",
    "mana_value_from_cost",
    "mana_value_from_symbols",
]


def extract_mana_symbols(mana_cost: str | None) -> tuple[str, ...]:
    """Extract stripped, uppercased brace-delimited mana symbols from ``mana_cost``."""
    return tuple(token.strip().upper() for token in MANA_SYMBOL_RE.findall(str(mana_cost or "")))


def mana_value_from_symbols(
    symbols: Iterable[str],
    *,
    variable_symbols: frozenset[str] = _DEFAULT_VARIABLE_SYMBOLS,
    hybrid_max: bool = True,
) -> int:
    """Compute mana value from normalized uppercased mana symbols."""
    total = 0
    for sym in symbols:
        if sym in variable_symbols:
            continue
        if sym.isdigit():
            total += int(sym)
            continue
        if hybrid_max and "/" in sym:
            nums = [int(part) for part in sym.split("/") if part.isdigit()]
            total += max(nums) if nums else 1
            continue
        total += 1
    return total


def mana_value_from_cost(
    mana_cost: str | None,
    *,
    variable_symbols: frozenset[str] = _DEFAULT_VARIABLE_SYMBOLS,
    hybrid_max: bool = True,
) -> int:
    """Compute mana value directly from a mana cost string."""
    return mana_value_from_symbols(
        extract_mana_symbols(mana_cost),
        variable_symbols=variable_symbols,
        hybrid_max=hybrid_max,
    )


def is_permanent_type_line(type_line: str) -> bool:
    """Return ``True`` if ``type_line`` includes at least one permanent card type."""
    return bool(primary_types(type_line) & PERMANENT_TYPES)
