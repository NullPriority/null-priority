"""Neutral compiler template for deaths of lone attackers or blockers with exile and investigate."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.alone_combat_death_exile import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    TEMPLATE,
    VARIANT,
    alone_combat_death_event_condition,
    alone_combat_death_exile_effect,
)
from . import regex_working_set as re
from .draw_templates import trigger_ability_word_material_line
from .effect_template_result import CompiledEffectTemplate


_INVESTIGATE_REMINDER_SUFFIX = re.compile(
    r'\s*\(Create a Clue token\. It\'s an artifact with "\{2\}, Sacrifice this token: Draw a card\."\)$',
    re.IGNORECASE,
)

_BODY_PATTERN = re.compile(
    r"if it was attacking or blocking alone, exile it and investigate\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"whenever another creature dies, "
    r"if it was attacking or blocking alone, exile it and investigate\.",
    re.IGNORECASE,
)


def _normalize_strip_reminder(text: str) -> str:
    normalized = (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    return _INVESTIGATE_REMINDER_SUFFIX.sub("", normalized).strip()


def _strip_ability_word_and_reminder(text: str) -> str:
    normalized = _normalize_strip_reminder(text)
    if not normalized:
        return ""
    stripped = trigger_ability_word_material_line(normalized)
    return _INVESTIGATE_REMINDER_SUFFIX.sub("", stripped).strip()


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (alone_combat_death_exile_effect(),),
        None,
        CORE_MECHANICS,
    )


def alone_combat_death_exile_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact lone-combat exile/investigate clause."""
    if type(body) is not str:
        return None
    normalized = _normalize_strip_reminder(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def alone_combat_death_exile_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile '[Ability word — ]Whenever another creature dies, if it was attacking
    or blocking alone, exile it and investigate.' with optional canonical Investigate
    reminder text.

    Strictly fails closed on non-permanent sources, altered subjects/events,
    missing 'or blocking'/'attacking or'/'alone', optionality, intervening-clause
    mutations, non-reminder parentheticals, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _strip_ability_word_and_reminder(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def alone_combat_death_exile_binding(material_line: str) -> dict[str, Any] | None:
    """Return a binding spec dict for ``fixed_public_event_trigger_bindings.py``."""
    if type(material_line) is not str:
        return None
    normalized = _strip_ability_word_and_reminder(material_line)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    body = normalized[len("Whenever another creature dies, "):]
    return {
        "event": EVENT,
        "variant": VARIANT,
        "body": body,
        "template_id": TEMPLATE,
        "active_zone": ACTIVE_ZONE,
        "condition": alone_combat_death_event_condition(),
        "capabilities": DEPENDENCIES,
    }


def alone_combat_death_exile_result(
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
        if FrozenMap(thaw_value(event_condition)) != FrozenMap(
            alone_combat_death_event_condition()
        ):
            return None
    except (TypeError, ValueError):
        return None
    compiled = alone_combat_death_exile_body(body)
    if compiled is None:
        return None
    return compiled, False


__all__ = [
    "alone_combat_death_exile_binding",
    "alone_combat_death_exile_body",
    "alone_combat_death_exile_result",
    "alone_combat_death_exile_template",
]
