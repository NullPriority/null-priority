"""Neutral compiler template for combat-damage triggers removing that many time counters from a chosen suspended card.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
- "Whenever this creature deals combat damage to a player, choose a suspended
  card you own and remove that many time counters from it."
- Self-name subject variant when ``card_name`` is supplied from printed data.
"""

from __future__ import annotations

from typing import Any

from ..rules.combat_damage_remove_time_counters import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE_ID,
    combat_damage_remove_time_counters_condition,
    combat_damage_remove_time_counters_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"choose a suspended card you own and remove that many time counters from it\.?",
    re.IGNORECASE,
)

_LINE_PATTERN = re.compile(
    r"^Whenever (?P<subject>.+?) deals combat damage to a player, (?P<body>.+)$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _matches_self_subject(subject: str, card_name: str | None) -> bool:
    folded = subject.casefold()
    if folded == "this creature":
        return True
    if type(card_name) is str and card_name.strip():
        return folded == _normalize(card_name).casefold()
    return False


def combat_damage_remove_time_counters_body(
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile the exact trigger body removing combat-damage time counters."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE_ID,
        (combat_damage_remove_time_counters_effect(),),
        None,
        CORE_MECHANICS,
    )


def combat_damage_remove_time_counters_template(
    line: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full printed trigger line for self combat-damage time-counter removal."""
    if type(line) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(line)
    match = _LINE_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_self_subject(match.group("subject"), card_name):
        return None
    return combat_damage_remove_time_counters_body(match.group("body"))


def combat_damage_remove_time_counters_result(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Binding adapter for ``trigger_result_templates`` integration."""
    if binding is None:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", event)
    if getattr(binding, "variant", None) != "source_combat_damage_player":
        if event_value != EVENT:
            return None
    if getattr(binding, "active_zone", None) != ACTIVE_ZONE:
        return None
    if getattr(binding, "public_state_condition", None) is not None:
        return None
    return combat_damage_remove_time_counters_body(body)


def combat_damage_remove_time_counters_gate() -> dict[str, Any]:
    """Return the normalized trigger event condition descriptor."""
    return combat_damage_remove_time_counters_condition()


__all__ = [
    "combat_damage_remove_time_counters_body",
    "combat_damage_remove_time_counters_gate",
    "combat_damage_remove_time_counters_result",
    "combat_damage_remove_time_counters_template",
]
