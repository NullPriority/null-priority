"""Neutral compiler templates for self-attack triggers paired with Backup N.

Compiles three exact self-attack trigger clauses (both body-only adapter for
``trigger_source_event_results.py`` / ``attack_event_results.py`` and full
``Whenever this creature attacks, ...`` form):

1. ``Whenever this creature attacks, return target nonland permanent card with
   mana value X or less from your graveyard to the battlefield, where X is this
   creature's power.``
2. ``Whenever this creature attacks, for each attacking modified creature you
   control, create a tapped and attacking token that's a copy of that creature.
   Exile those tokens at end of combat.`` (optional CR 700.9 reminder text)
3. ``Whenever this creature attacks, look at the top X cards of your library,
   where X is its power. You may put a permanent card with mana value X or less
   from among them onto the battlefield. Put the rest on the bottom of your
   library in a random order.``
"""

from __future__ import annotations

from typing import Any

from ..rules.backup_attack_triggers import (
    ACTIVE_ZONE,
    COPY_MODIFIED_CORE_MECHANICS,
    COPY_MODIFIED_TEMPLATE,
    EVENT,
    LOOK_TOP_POWER_CORE_MECHANICS,
    LOOK_TOP_POWER_TEMPLATE,
    REANIMATE_CORE_MECHANICS,
    REANIMATE_TEMPLATE,
    SOURCE_ATTACK_CONDITION,
    VARIANT,
    attack_copy_modified_effect,
    attack_look_top_power_effect,
    attack_reanimate_nonland_effect,
    attack_reanimate_nonland_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_SELF_ATTACK_PREFIX = r"whenever this creature attacks,\s*"

_REANIMATE_BODY = (
    r"return target nonland permanent card with mana value X or less "
    r"from your graveyard to the battlefield, where X is this creature's power\.?"
)
_COPY_MODIFIED_BODY = (
    r"for each attacking modified creature you control, "
    r"create a tapped and attacking token that's a copy of that creature\. "
    r"exile those tokens at end of combat\.?"
    r"(?:\s*\(equipment, auras you control, and counters are modifications\.\))?"
)
_LOOK_TOP_POWER_BODY = (
    r"look at the top X cards of your library, where X is its power\. "
    r"you may put a permanent card with mana value X or less from among them onto the battlefield\. "
    r"put the rest on the bottom of your library in a random order\.?"
)

_REANIMATE_BODY_RE = re.compile(_REANIMATE_BODY, re.IGNORECASE)
_REANIMATE_FULL_RE = re.compile(_SELF_ATTACK_PREFIX + _REANIMATE_BODY, re.IGNORECASE)

_COPY_MODIFIED_BODY_RE = re.compile(_COPY_MODIFIED_BODY, re.IGNORECASE)
_COPY_MODIFIED_FULL_RE = re.compile(_SELF_ATTACK_PREFIX + _COPY_MODIFIED_BODY, re.IGNORECASE)

_LOOK_TOP_POWER_BODY_RE = re.compile(_LOOK_TOP_POWER_BODY, re.IGNORECASE)
_LOOK_TOP_POWER_FULL_RE = re.compile(_SELF_ATTACK_PREFIX + _LOOK_TOP_POWER_BODY, re.IGNORECASE)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _binding_matches_source_attack(binding: Any, body: str) -> bool:
    if binding is None or type(body) is not str:
        return False
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    return (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        == (EVENT, ACTIVE_ZONE, VARIANT)
        and getattr(binding, "event_condition", None) == SOURCE_ATTACK_CONDITION
        and getattr(binding, "body", None) == body
    )


def _reanimate_compiled() -> CompiledEffectTemplate:
    return (
        REANIMATE_TEMPLATE,
        (attack_reanimate_nonland_effect(),),
        attack_reanimate_nonland_target_schema(),
        REANIMATE_CORE_MECHANICS,
    )


def _copy_modified_compiled() -> CompiledEffectTemplate:
    return (
        COPY_MODIFIED_TEMPLATE,
        (attack_copy_modified_effect(),),
        None,
        COPY_MODIFIED_CORE_MECHANICS,
    )


def _look_top_power_compiled() -> CompiledEffectTemplate:
    return (
        LOOK_TOP_POWER_TEMPLATE,
        (attack_look_top_power_effect(),),
        None,
        LOOK_TOP_POWER_CORE_MECHANICS,
    )


# ---------------------------------------------------------------------------
# Owner 1: Attack reanimate nonland permanent (MV <= source power)
# ---------------------------------------------------------------------------


def attack_reanimate_nonland_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the exact trigger body for nonland permanent MV <= power reanimation."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _REANIMATE_BODY_RE.fullmatch(normalized) is None:
        return None
    return _reanimate_compiled()


def attack_reanimate_nonland_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile full 'Whenever this creature attacks, return target nonland permanent card...'."""
    del source_is_permanent
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _REANIMATE_FULL_RE.fullmatch(normalized) is None:
        return None
    return _reanimate_compiled()


# ---------------------------------------------------------------------------
# Owner 2: Attack copy attacking modified creatures (exile at end of combat)
# ---------------------------------------------------------------------------


def attack_copy_modified_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the exact trigger body for copying attacking modified creatures."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _COPY_MODIFIED_BODY_RE.fullmatch(normalized) is None:
        return None
    return _copy_modified_compiled()


def attack_copy_modified_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile full 'Whenever this creature attacks, for each attacking modified creature...'."""
    del source_is_permanent
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _COPY_MODIFIED_FULL_RE.fullmatch(normalized) is None:
        return None
    return _copy_modified_compiled()


# ---------------------------------------------------------------------------
# Owner 3: Attack look top X (power), put permanent (MV <= X), rest bottom random
# ---------------------------------------------------------------------------


def attack_look_top_power_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the exact trigger body for private top-X look (X = power)."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _LOOK_TOP_POWER_BODY_RE.fullmatch(normalized) is None:
        return None
    return _look_top_power_compiled()


def attack_look_top_power_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile full 'Whenever this creature attacks, look at the top X cards...'."""
    del source_is_permanent
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _LOOK_TOP_POWER_FULL_RE.fullmatch(normalized) is None:
        return None
    return _look_top_power_compiled()


# ---------------------------------------------------------------------------
# Shared hub adapters matching trigger_source_event_results / attack_event_results
# ---------------------------------------------------------------------------


def backup_attack_trigger_body(body: str) -> CompiledEffectTemplate | None:
    """Try all three closed Backup-compatible self-attack trigger bodies."""
    return (
        attack_reanimate_nonland_body(body)
        or attack_copy_modified_body(body)
        or attack_look_top_power_body(body)
    )


def backup_attack_trigger_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Try all three closed Backup-compatible self-attack trigger full clauses."""
    return (
        attack_reanimate_nonland_template(text, source_is_permanent=source_is_permanent)
        or attack_copy_modified_template(text, source_is_permanent=source_is_permanent)
        or attack_look_top_power_template(text, source_is_permanent=source_is_permanent)
    )


def backup_attack_trigger_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``attack_event_results.py``'s ``(compiled, requires_fragment)`` contract."""
    if not _binding_matches_source_attack(binding, body):
        return None
    compiled = backup_attack_trigger_body(body)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "attack_copy_modified_body",
    "attack_copy_modified_template",
    "attack_look_top_power_body",
    "attack_look_top_power_template",
    "attack_reanimate_nonland_body",
    "attack_reanimate_nonland_template",
    "backup_attack_trigger_body",
    "backup_attack_trigger_result",
    "backup_attack_trigger_template",
]
