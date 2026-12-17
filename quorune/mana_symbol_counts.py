from __future__ import annotations

"""Count colored symbols in one complete current copiable mana cost."""

from .printed_mana_cost_model import MANA_HUES, PrintedSymbol


def valid_symbol_references(references, *, devotion):
    """H selects Phyrexian symbols but cannot name a devotion color."""
    if not isinstance(references, (list, tuple)):
        return False
    values = tuple(references)
    if not devotion and values == ("H",):
        return True
    return (
        len(values) in ((1, 2) if devotion else (1,))
        and all(type(value) is str and value in MANA_HUES for value in values)
        and values == tuple(sorted(set(values)))
    )


def colored_mana_symbol_count(cost, colors):
    if cost is not None and type(cost) is not str:
        raise ValueError("A matched mana cost is unavailable")
    text = (cost or "").strip()
    if not text:
        return 0
    references = tuple(colors)
    return sum(
        any(symbol.matches_reference(reference) for reference in references)
        for symbol in PrintedSymbol.parse_cost(text)
    )
