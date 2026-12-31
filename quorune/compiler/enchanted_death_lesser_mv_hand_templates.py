"""Neutral compiler template for enchanted-creature death lesser-MV hand/command entry with delayed Aura reattachment."""

from __future__ import annotations

from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.enchanted_death_lesser_mv_hand import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    DEFAULT_ORIGINS,
    EVENT,
    TEMPLATE,
    VARIANT,
    enchanted_death_condition,
    enchanted_death_lesser_mv_effect,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"you may put a creature card you own with lesser mana value "
    r"from your hand or from the command zone onto the battlefield\. "
    r"If you do, return (?P<aura>.+?) to the battlefield attached to that creature "
    r"at the beginning of the next end step\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"When enchanted creature dies, "
    r"you may put a creature card you own with lesser mana value "
    r"from your hand or from the command zone onto the battlefield\. "
    r"If you do, return (?P<aura>.+?) to the battlefield attached to that creature "
    r"at the beginning of the next end step\.",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _aura_self_reference_matches(aura_text: str, *, card_name: str | None) -> bool:
    cleaned = aura_text.strip()
    if cleaned.casefold() == "this card":
        return True
    if not card_name or type(card_name) is not str:
        return False
    return bool(SourceReferenceSpec(card_name).matches(cleaned))


def enchanted_death_lesser_mv_hand_body(
    body: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact trigger body after 'When enchanted creature dies, '.

    Accepts ``this card`` or the exact printed ``card_name`` self-reference in the
    delayed reattachment sentence. Fails closed on altered zones, relations, types,
    ownership, optionality, timing, or trailing clauses.
    """
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _aura_self_reference_matches(match["aura"], card_name=card_name):
        return None
    return (
        TEMPLATE,
        (
            enchanted_death_lesser_mv_effect(
                origins=DEFAULT_ORIGINS,
                reattach_at_next_end_step=True,
                player="$controller",
            ),
        ),
        None,
        CORE_MECHANICS,
    )


def enchanted_death_lesser_mv_hand_template(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full enchanted-creature death lesser-MV hand/command reattachment trigger.

    Strictly validates exact wording and fails closed when ``source_is_permanent`` is False.
    """
    if source_is_permanent is False or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _aura_self_reference_matches(match["aura"], card_name=card_name):
        return None
    return (
        TEMPLATE,
        (
            enchanted_death_lesser_mv_effect(
                origins=DEFAULT_ORIGINS,
                reattach_at_next_end_step=True,
                player="$controller",
            ),
        ),
        None,
        CORE_MECHANICS,
    )


def enchanted_death_lesser_mv_hand_result(
    binding: Any,
    body: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Adapter for trigger binding dispatch matching ``enchanted_creature_dies``."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    condition = getattr(binding, "event_condition", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or FrozenMap(thaw_value(condition) or {}) != FrozenMap(enchanted_death_condition())
        or getattr(binding, "body", None) != body
    ):
        return None
    return enchanted_death_lesser_mv_hand_body(body, card_name=card_name)


__all__ = [
    "enchanted_death_lesser_mv_hand_body",
    "enchanted_death_lesser_mv_hand_result",
    "enchanted_death_lesser_mv_hand_template",
]
