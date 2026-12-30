"""Neutral compiler template for coin-flip cast triggers that bounce or copy the spell.

Matches strictly on the normalized binding shape and printed body text:
- ``flip a coin. If you lose the flip, return that spell to its owner's hand.
   If you win the flip, copy that spell, and you may choose new targets for the
   copy.``

Zero card-name, set, collector-number, or Oracle-ID dispatch.
"""

from __future__ import annotations

from ..replacement.immutable import FrozenMap
from ..rules.cast_coin_bounce_or_copy import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    cast_coin_bounce_or_copy_effect,
    expected_event_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .oracle_source_text import without_parenthetical_reminder


_BODY_RE = re.compile(
    r"flip a coin\. If you lose the flip, return that spell to its owner's hand\. "
    r"If you win the flip, copy that spell, and you may choose new targets for the copy\.?",
    re.IGNORECASE,
)


def _normalize_body(text: str) -> str:
    cleaned = without_parenthetical_reminder(text).replace("\u2019", "'")
    return " ".join(cleaned.strip().split())


def cast_coin_bounce_or_copy_body(body: str) -> CompiledEffectTemplate | None:
    """Match the printed trigger body text independently of card identity."""
    if type(body) is not str:
        return None
    normalized = _normalize_body(body)
    if not normalized or _BODY_RE.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (cast_coin_bounce_or_copy_effect(),),
        None,
        CORE_MECHANICS,
    )


def cast_coin_bounce_or_copy_trigger_template(
    binding: object,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Match a trigger binding and body for ``trigger_result_templates._binding_early_event_result``."""
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    if event != EVENT or active_zone != ACTIVE_ZONE:
        return None
    if getattr(binding, "public_state_condition", None) is not None:
        return None
    actual_cond = getattr(binding, "event_condition", None)
    if not isinstance(actual_cond, dict) or FrozenMap(actual_cond) != FrozenMap(expected_event_condition()):
        return None
    tpl = cast_coin_bounce_or_copy_body(body)
    if tpl is None:
        return None
    return tpl, False


__all__ = [
    "cast_coin_bounce_or_copy_body",
    "cast_coin_bounce_or_copy_trigger_template",
]
