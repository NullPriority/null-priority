"""Neutral compiler template for attack-triggered free instant-or-sorcery hand casts."""

from __future__ import annotations

from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.free_hand_spell_attack import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    SOURCE_ATTACK_CONDITION,
    TEMPLATE,
    VARIANT,
    free_hand_spell_attack_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"you may cast an instant or sorcery spell from your hand without paying its mana cost\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"whenever this creature attacks, "
    r"you may cast an instant or sorcery spell from your hand without paying its mana cost\.",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def free_hand_spell_attack_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact free instant/sorcery hand cast clause."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (free_hand_spell_attack_effect(),),
        None,
        CORE_MECHANICS,
    )


def free_hand_spell_attack_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever this creature attacks, you may cast an instant or sorcery spell
    from your hand without paying its mana cost.'

    Strictly validates exact wording and fails closed on altered pronouns,
    spell types, zones, optionality, mana-value limits, conditions, or trailing clauses.
    """
    if source_is_permanent is False or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (free_hand_spell_attack_effect(),),
        None,
        CORE_MECHANICS,
    )


def free_hand_spell_attack_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``attack_event_results.py``'s ``(compiled, requires_current_ability)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    condition = getattr(binding, "event_condition", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or FrozenMap(thaw_value(condition) or {}) != SOURCE_ATTACK_CONDITION
        or getattr(binding, "body", None) != body
    ):
        return None
    compiled = free_hand_spell_attack_body(body)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "free_hand_spell_attack_body",
    "free_hand_spell_attack_result",
    "free_hand_spell_attack_template",
]
