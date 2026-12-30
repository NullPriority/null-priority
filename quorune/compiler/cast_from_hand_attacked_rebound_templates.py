"""Neutral compiler template for granting Rebound on hand-cast instant/sorcery spells.

Matches strictly on the normalized binding shape and printed body text:
- ``that spell gains rebound.`` (with exact ``from == 'hand'`` and
  ``source_attacked_this_turn`` intervening-if public-state condition).

Zero card-name, set, collector-number, or Oracle-ID dispatch.
"""

from __future__ import annotations

from ..replacement.immutable import FrozenMap
from ..rules.cast_from_hand_attacked_rebound import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    expected_event_condition,
    grant_spell_rebound_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .oracle_source_text import without_parenthetical_reminder


_BODY_RE = re.compile(r"that spell gains rebound\.?", re.IGNORECASE)


def _normalize_body(text: str) -> str:
    cleaned = without_parenthetical_reminder(text).replace("\u2019", "'")
    return " ".join(cleaned.strip().split())


def cast_from_hand_attacked_rebound_body(body: str) -> CompiledEffectTemplate | None:
    """Match the printed trigger body text independently of card identity."""
    if type(body) is not str:
        return None
    normalized = _normalize_body(body)
    if not normalized or _BODY_RE.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (grant_spell_rebound_effect(),),
        None,
        CORE_MECHANICS,
    )


def cast_from_hand_attacked_rebound_trigger_template(
    binding: object,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Match a trigger binding and body for ``trigger_result_templates._binding_early_event_result``."""
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    if event != EVENT or active_zone != ACTIVE_ZONE:
        return None
    actual_cond = getattr(binding, "event_condition", None)
    if not isinstance(actual_cond, dict) or FrozenMap(actual_cond) != FrozenMap(expected_event_condition()):
        return None
    tpl = cast_from_hand_attacked_rebound_body(body)
    if tpl is None:
        return None
    return tpl, False


__all__ = [
    "cast_from_hand_attacked_rebound_body",
    "cast_from_hand_attacked_rebound_trigger_template",
]
