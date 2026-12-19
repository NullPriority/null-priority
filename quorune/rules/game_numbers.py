"""Exact game numbers, with result policies chosen by the instruction (CR 107)."""

from typing import Any, Mapping, TypeGuard

from ..errors import GameRuleError


def nonnegative_integer(value: object) -> TypeGuard[int]:
    """Check a magnitude without rounding or interpreting missing data as zero."""
    return type(value) is int and value >= 0


def ordinary_fraction(value: int, divisor: int, rounding: str) -> int:
    """CR 107.1a-b. Round exactly, then apply the ordinary effect floor."""
    if type(value) is not int or type(divisor) is not int or divisor <= 0:
        raise ValueError("A game fraction requires an integer and a positive integer divisor")
    if type(rounding) is not str or rounding not in ("up", "down"):
        raise ValueError("A game fraction requires an explicit rounding direction")
    quotient, remainder = divmod(value, divisor)
    if rounding == "up" and remainder:
        quotient += 1
    return max(0, quotient)


def multiplied_total(value: int, factor: int) -> int:
    """CR 107.1b. Double or triple life, power or toughness without a floor."""
    if type(value) is not int or type(factor) is not int or factor not in (2, 3):
        raise ValueError("Expected a signed game value and a double or triple instruction")
    return value * factor


def creature_stat_operand(value: int | None) -> int:
    """CR 107.2. Here None means a resolved creature has no such stat.

    This is an internal characteristic read, never a response or cache decoder.
    """
    if value is None:
        return 0
    if type(value) is not int:
        raise ValueError("A creature's resolved characteristics must be integers or absent")
    return value


def reject_fixed_special_action_x(response: Mapping[str, Any]) -> None:
    """CR 107.3d reserves an X choice for costs containing X."""
    if "x" in response or "x_value" in response:
        raise GameRuleError("This special action has no X choice")
