"""Neutral compiler template for controller end-step opponent turn life loss."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.opponent_life_lost_turn import (
    ACTIVE_ZONE,
    CONTROLLER_END_STEP_CONDITION,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    VARIANT,
    opponent_life_lost_turn_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_REMINDER_SUFFIX = re.compile(r"\s*\(Damage causes loss of life\.\)$", re.IGNORECASE)

_BODY_PATTERN = re.compile(
    r"each opponent loses life equal to the life (?:they|that player) lost this turn\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of your end step, "
    r"each opponent loses life equal to the life (?:they|that player) lost this turn\.",
    re.IGNORECASE,
)


def _normalize_strip_reminder(text: str) -> str:
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    return _REMINDER_SUFFIX.sub("", normalized).strip()


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (opponent_life_lost_turn_effect(),),
        None,
        CORE_MECHANICS,
    )


def opponent_life_lost_turn_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact opponent turn life-loss clause."""
    if type(body) is not str:
        return None
    normalized = _normalize_strip_reminder(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def opponent_life_lost_turn_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your end step, each opponent loses life equal
    to the life they lost this turn.' with optional '(Damage causes loss of life.)'
    reminder text.

    Strictly fails closed on 'each end step', non-permanent sources, altered
    pronouns/scope/timeframes/amounts, optionality, intervening conditions,
    non-reminder parentheticals, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize_strip_reminder(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def opponent_life_lost_turn_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if event_condition is not None:
        if not isinstance(event_condition, Mapping):
            return None
        try:
            if FrozenMap(thaw_value(event_condition)) != CONTROLLER_END_STEP_CONDITION:
                return None
        except (TypeError, ValueError):
            return None
    compiled = opponent_life_lost_turn_body(body)
    if compiled is None:
        return None
    return compiled, False


__all__ = [
    "opponent_life_lost_turn_body",
    "opponent_life_lost_turn_result",
    "opponent_life_lost_turn_template",
]
