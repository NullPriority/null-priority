"""Neutral compiler leaf templates for adjusting time counters.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
- "Remove <N|X> time counters from target permanent or suspended card."
- "Put <N|X> time counters on target permanent with a time counter on it or suspended card."
- "Remove <N> time counters from each permanent and each suspended card."
- "Put <N> time counters on each permanent with a time counter on it and each suspended card."
"""

from __future__ import annotations

from ..query_effect_amount_model import CastXAmountSpec
from ..rules.adjust_time_counters import (
    DIRECTION_ADD,
    DIRECTION_REMOVE,
    MECHANIC,
    SCOPE_EACH,
    SCOPE_TARGET,
    adjust_time_counters_effect,
    adjust_time_counters_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_WORD_NUMBERS = {
    "a": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

_COUNT = r"(?P<count>a|one|two|three|four|five|six|seven|eight|nine|ten|\d+|X)"

_TARGET_REMOVE = re.compile(
    rf"Remove {_COUNT} time counters? from target permanent or suspended card\.?",
    re.IGNORECASE,
)
_TARGET_ADD = re.compile(
    rf"Put {_COUNT} time counters? on target permanent with a time counter on it or suspended card\.?",
    re.IGNORECASE,
)
_EACH_REMOVE = re.compile(
    rf"Remove {_COUNT} time counters? from each permanent and each suspended card\.?",
    re.IGNORECASE,
)
_EACH_ADD = re.compile(
    rf"Put {_COUNT} time counters? on each permanent with a time counter on it and each suspended card\.?",
    re.IGNORECASE,
)

_SPECS: tuple[tuple[re.Pattern[str], str, str, str], ...] = (
    (_TARGET_REMOVE, DIRECTION_REMOVE, SCOPE_TARGET, "adjust-time-counters-target-remove-v1"),
    (_TARGET_ADD, DIRECTION_ADD, SCOPE_TARGET, "adjust-time-counters-target-add-v1"),
    (_EACH_REMOVE, DIRECTION_REMOVE, SCOPE_EACH, "adjust-time-counters-each-remove-v1"),
    (_EACH_ADD, DIRECTION_ADD, SCOPE_EACH, "adjust-time-counters-each-add-v1"),
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_amount(token: str, *, cast_x_available: bool) -> int | dict[str, object] | None:
    lowered = token.casefold()
    if lowered == "x":
        return CastXAmountSpec().to_dict() if cast_x_available else None
    if lowered in _WORD_NUMBERS:
        return _WORD_NUMBERS[lowered]
    value = int(lowered)
    return value if value > 0 else None


def adjust_time_counters_effect_template(
    text: str,
    *,
    cast_x_available: bool = False,
) -> CompiledEffectTemplate | None:
    """Compile one fixed or announced-X time-counter adjustment sentence."""
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    for pattern, direction, scope, template_id in _SPECS:
        match = pattern.fullmatch(normalized)
        if match is None:
            continue
        amount = _parse_amount(match.group("count"), cast_x_available=cast_x_available)
        if amount is None:
            return None
        if scope == SCOPE_EACH and not isinstance(amount, int):
            return None
        target_schema = (
            adjust_time_counters_target_schema(direction)
            if scope == SCOPE_TARGET
            else None
        )
        mechanics: tuple[str, ...] = (
            (MECHANIC, "cr-115-targets", "cr-702-62-suspend")
            if scope == SCOPE_TARGET
            else (MECHANIC, "cr-702-62-suspend")
        )
        return (
            template_id,
            (
                adjust_time_counters_effect(
                    direction=direction,
                    scope=scope,
                    amount=amount,
                ),
            ),
            target_schema,
            mechanics,
        )
    return None


def time_counter_x_mode_pair(first: str, second: str) -> tuple[CompiledEffectTemplate, CompiledEffectTemplate] | None:
    """Compile a pair of bulleted announced-X targeted time-counter modes."""
    if not first.startswith("• ") or not second.startswith("• "):
        return None
    left = adjust_time_counters_effect_template(first[2:], cast_x_available=True)
    right = adjust_time_counters_effect_template(second[2:], cast_x_available=True)
    if left is None or right is None:
        return None
    if not all(isinstance(branch[1][0].get("amount"), dict) for branch in (left, right)):
        return None
    return left, right


__all__ = [
    "adjust_time_counters_effect_template",
    "time_counter_x_mode_pair",
]
