"""Neutral compiler template for sorcery-speed Suspend-cost hand casts.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
``{T}: You may cast a spell with suspend from your hand. If you do, pay its
suspend cost rather than its mana cost. Activate only as a sorcery.``
"""

from __future__ import annotations

from ..rules.suspend_cost_hand_cast import (
    CORE_MECHANICS,
    TEMPLATE,
    sorcery_tap_cost_schema,
    suspend_cost_hand_cast_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .oracle_source_text import without_parenthetical_reminder


_ABILITY_WORD_PREFIX = re.compile(r"^[A-Za-z0-9 .,!'’\-]+\s+\u2014\s+")

_BODY_RE = re.compile(
    r"You may cast a spell with suspend from your hand\. "
    r"If you do, pay its suspend cost rather than its mana cost\. "
    r"Activate only as a sorcery\.?",
    re.IGNORECASE,
)

_STRIPPED_BODY_RE = re.compile(
    r"You may cast a spell with suspend from your hand\. "
    r"If you do, pay its suspend cost rather than its mana cost\.?",
    re.IGNORECASE,
)


def _normalize_printed(text: str) -> str:
    cleaned = without_parenthetical_reminder(text).replace("\u2019", "'")
    collapsed = " ".join(cleaned.strip().split())
    return _ABILITY_WORD_PREFIX.sub("", collapsed)


def suspend_cost_hand_cast_body_template(
    body_text: str,
    *,
    sorcery_speed_verified: bool = False,
) -> CompiledEffectTemplate | None:
    """Match the body of a sorcery-speed ``{T}:`` Suspend-cost hand-cast ability."""
    if type(body_text) is not str:
        return None
    normalized = _normalize_printed(body_text)
    pattern = _STRIPPED_BODY_RE if sorcery_speed_verified else _BODY_RE
    if pattern.fullmatch(normalized) is None and _BODY_RE.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (suspend_cost_hand_cast_effect(),),
        None,
        CORE_MECHANICS,
    )


def suspend_cost_hand_cast_activated_template(
    cost_text: str,
    body_text: str,
) -> tuple[CompiledEffectTemplate, dict[str, object]] | None:
    """Match a ``{T}:`` activated ability body for casting a Suspend spell from hand."""
    if type(cost_text) is not str or type(body_text) is not str:
        return None
    if _normalize_printed(cost_text) != "{T}":
        return None
    compiled = suspend_cost_hand_cast_body_template(body_text)
    if compiled is None:
        return None
    return compiled, sorcery_tap_cost_schema()


def suspend_cost_hand_cast_template(text: str) -> CompiledEffectTemplate | None:
    """Compile one full printed ``{T}: You may cast a spell with suspend...`` line."""
    if type(text) is not str:
        return None
    normalized = _normalize_printed(text)
    if ":" not in normalized:
        return None
    cost_text, body_text = normalized.split(":", 1)
    matched = suspend_cost_hand_cast_activated_template(cost_text, body_text)
    return matched[0] if matched is not None else None


__all__ = [
    "suspend_cost_hand_cast_activated_template",
    "suspend_cost_hand_cast_body_template",
    "suspend_cost_hand_cast_template",
]
