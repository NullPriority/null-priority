"""Neutral compiler templates for upkeep least-power destroy and empty-board self-sacrifice."""

from __future__ import annotations

from ..rules.upkeep_destroy_least_power_self_sac import (
    ACTIVE_ZONE,
    EVENT,
    MECHANIC,
    STATE_TEMPLATE,
    TEMPLATE,
    no_creatures_state_trigger_effect,
    no_creatures_state_trigger_spec,
    upkeep_destroy_least_power_effect,
)
from ..state_trigger_model import STATE_TRIGGER_MECHANIC
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_UPKEEP_BODY_TAIL = (
    r"destroy the creature with the least power\. "
    r"It can't be regenerated\. "
    r"If two or more creatures are tied for least power, you choose one of them\.?"
)

_UPKEEP_BODY_PATTERN = re.compile(_UPKEEP_BODY_TAIL, re.IGNORECASE)
_UPKEEP_FULL_PATTERN = re.compile(
    rf"At the beginning of your upkeep, {_UPKEEP_BODY_TAIL}",
    re.IGNORECASE,
)

_STATE_FULL_PATTERN = re.compile(
    r"When there are no creatures on the battlefield, "
    r"sacrifice (?:this enchantment|this permanent|~)\.?",
    re.IGNORECASE,
)

_UPKEEP_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "cr-608-resolving-spells-and-abilities",
    "cr-701-destroy",
    "cr-701-regenerate",
    MECHANIC,
)

_STATE_MECHANICS: tuple[str, ...] = (
    STATE_TRIGGER_MECHANIC,
    "fixed-source-maintenance",
    "cr-603-handling-triggered-abilities",
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def upkeep_destroy_least_power_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after an ``At the beginning of your upkeep,`` prefix."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized or _UPKEEP_BODY_PATTERN.fullmatch(normalized) is None:
        return None
    effect = upkeep_destroy_least_power_effect(
        controller="$controller",
        regeneration_prohibited=True,
        untargeted=True,
        tie_breaker="controller_choice",
    )
    return (TEMPLATE, (effect,), None, _UPKEEP_MECHANICS)


def upkeep_destroy_least_power_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full upkeep least-power destroy line."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _UPKEEP_FULL_PATTERN.fullmatch(normalized) is None:
        return None
    effect = upkeep_destroy_least_power_effect(
        controller="$controller",
        regeneration_prohibited=True,
        untargeted=True,
        tie_breaker="controller_choice",
    )
    return (TEMPLATE, (effect,), None, _UPKEEP_MECHANICS)


def upkeep_destroy_least_power_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield controller-upkeep trigger binding matching this closed template."""
    if (
        binding is None
        or getattr(getattr(binding, "event", None), "value", None) != EVENT
        or getattr(binding, "active_zone", None) != ACTIVE_ZONE
        or getattr(binding, "variant", None) != "controller_upkeep"
        or body != getattr(binding, "body", None)
    ):
        return None
    return upkeep_destroy_least_power_body_template(body, source_is_permanent=True)


def no_creatures_self_sac_state_template(
    text: str,
    *,
    source_is_enchantment: bool | None = None,
) -> tuple[str, tuple[dict, ...], dict, tuple[str, ...]] | None:
    """Compile the CR 603.8 empty-battlefield self-sacrifice state trigger."""
    if type(text) is not str or source_is_enchantment is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _STATE_FULL_PATTERN.fullmatch(normalized) is None:
        return None
    spec = no_creatures_state_trigger_spec()
    return (
        STATE_TEMPLATE,
        (no_creatures_state_trigger_effect(),),
        spec.event_condition(),
        _STATE_MECHANICS,
    )


def upkeep_destroy_least_power_self_sac_template(
    text: str,
    *,
    source_is_enchantment: bool | None = None,
) -> tuple[CompiledEffectTemplate, tuple[str, tuple[dict, ...], dict, tuple[str, ...]]] | None:
    """Compile both lines together (upkeep least-power destroy + empty-board self-sacrifice)."""
    if type(text) is not str or source_is_enchantment is not True:
        return None
    lines = [_normalize(line) for line in text.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    upkeep = upkeep_destroy_least_power_template(lines[0], source_is_permanent=True)
    state = no_creatures_self_sac_state_template(lines[1], source_is_enchantment=True)
    if upkeep is None or state is None:
        return None
    return upkeep, state


__all__ = [
    "no_creatures_self_sac_state_template",
    "upkeep_destroy_least_power_body_template",
    "upkeep_destroy_least_power_self_sac_template",
    "upkeep_destroy_least_power_template",
    "upkeep_destroy_least_power_trigger_template",
]
