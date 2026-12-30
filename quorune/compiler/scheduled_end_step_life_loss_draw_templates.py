"""Neutral compiler template for each-player end-step other-player life-loss draw.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
"At the beginning of each player's end step, that player may draw a card if a
player other than you lost life this turn."
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.scheduled_end_step_life_loss_draw import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EACH_PLAYER_END_STEP_CONDITION,
    EVENT,
    TEMPLATE,
    VARIANT,
    end_step_life_loss_draw_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"that player may draw a card if a player other than you lost life this turn\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of each player's end step, "
    r"that player may draw a card if a player other than you lost life this turn\.",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (end_step_life_loss_draw_effect(),),
        None,
        CORE_MECHANICS,
    )


def scheduled_end_step_life_loss_draw_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact optional draw clause."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def scheduled_end_step_life_loss_draw_template(
    printed_text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full printed trigger text; strictly fail closed on variants."""
    if type(printed_text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(printed_text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def scheduled_end_step_life_loss_draw_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``scheduled_player_triggers.py``'s ``(compiled, requires_current)`` contract."""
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
            if FrozenMap(thaw_value(event_condition)) != EACH_PLAYER_END_STEP_CONDITION:
                return None
        except (TypeError, ValueError):
            return None
    compiled = scheduled_end_step_life_loss_draw_body(body)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "scheduled_end_step_life_loss_draw_body",
    "scheduled_end_step_life_loss_draw_result",
    "scheduled_end_step_life_loss_draw_template",
]
