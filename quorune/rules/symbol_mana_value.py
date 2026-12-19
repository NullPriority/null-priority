"""CR 202.3, 202.3e-g for one already selected mana cost."""

from __future__ import annotations

import math

from ..errors import GameRuleError
from ..printed_mana_cost_model import MANA_HUES, PrintedSymbol


def valid_mana_value(value: object) -> bool:
    """Public numeric facts exclude booleans, negatives and nonfinite values."""
    return ((type(value) is int and value >= 0)
            or (type(value) is float and math.isfinite(value) and value >= 0))


def mana_value_of_cost(cost: str, *, x_value: int = 0) -> float:
    """Use zero for printed costs and the announcement for a spell or its copy.

    Payment, discounts and life alternatives are deliberately absent. Half
    symbols are a valuation extension only, never new legal payment arms.
    """
    if type(cost) is not str or type(x_value) is not int or x_value < 0:
        raise GameRuleError("Mana-value inputs are malformed")
    if not cost:
        return 0.0
    if not cost.isascii() or not cost.startswith("{") or not cost.endswith("}"):
        raise GameRuleError("Mana value requires a canonical mana cost")

    half_units = 0
    try:
        for token in cost[1:-1].upper().split("}{"):
            if token.startswith("H") and token[1:] in MANA_HUES:
                half_units += 1
                continue
            symbol = PrintedSymbol(token)
            if symbol.token == "X":
                half_units += 2 * x_value
            else:
                # Arms exclude life, including for hybrid Phyrexian mana.
                half_units += 2 * max(amount for _, amount in symbol.production_arms())
        value = half_units / 2
        if value * 2 != half_units:
            raise ValueError("Inexact mana value")
        return value
    except (ValueError, OverflowError) as exc:
        raise GameRuleError("Unsupported or unrepresentable mana value") from exc
