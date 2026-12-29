"""Neutral compiler template for player-attacks-opponent Treasure triggers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import thaw_value
from ..rules.opponent_attack_treasure_trigger import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    VARIANT,
    opponent_attack_treasure_condition,
    opponent_attack_treasure_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_TREASURE_REMINDER_SUFFIX = re.compile(
    r'\s*\(It[\'’]s an artifact with "[\{]T[\}], Sacrifice this token: '
    r'Add one mana of any color\."\)$',
    re.IGNORECASE,
)

_BODY_PATTERN = re.compile(
    r"that attacking player creates a Treasure token\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"Whenever a player attacks one or more of your opponents, "
    r"that attacking player creates a Treasure token\.",
    re.IGNORECASE,
)


def _normalize_strip_reminder(text: str) -> str:
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    return _TREASURE_REMINDER_SUFFIX.sub("", normalized).strip()


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (opponent_attack_treasure_effect(),),
        None,
        CORE_MECHANICS,
    )


def opponent_attack_treasure_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it creates one Treasure for the attacking player."""
    if type(body) is not str:
        return None
    normalized = _normalize_strip_reminder(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def opponent_attack_treasure_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever a player attacks one or more of your opponents,
    that attacking player creates a Treasure token.' with optional exact
    Treasure reminder text.

    Strictly fails closed on non-permanent sources, altered actors/recipients/
    token kinds/counts/tapped state, optionality, per-opponent multiplicity,
    intervening conditions, non-reminder parentheticals, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize_strip_reminder(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def opponent_attack_treasure_result(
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
    if not isinstance(event_condition, Mapping):
        return None
    try:
        if thaw_value(event_condition) != opponent_attack_treasure_condition():
            return None
    except (TypeError, ValueError):
        return None
    compiled = opponent_attack_treasure_body(body)
    if compiled is None:
        return None
    return compiled, False


__all__ = [
    "opponent_attack_treasure_body",
    "opponent_attack_treasure_result",
    "opponent_attack_treasure_template",
]
