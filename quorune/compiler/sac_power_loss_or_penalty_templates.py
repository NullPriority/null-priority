"""Neutral compiler template for upkeep sacrifice-creature-for-opponent-life-loss or tap+life penalty."""

from __future__ import annotations

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.condition_schema_common import controller_step_condition
from ..rules.sac_power_loss_or_penalty import (
    MECHANIC,
    TEMPLATE,
    sac_power_loss_or_penalty_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"sacrifice a creature(?P<other> other than this creature)?, "
    r"then each opponent loses life equal to the sacrificed creature's power\. "
    r"if you can't sacrifice a creature, tap this creature and you lose (?P<penalty>[1-9]\d*) life\.?",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of your upkeep, "
    r"sacrifice a creature(?P<other> other than this creature)?, "
    r"then each opponent loses life equal to the sacrificed creature's power\. "
    r"if you can't sacrifice a creature, tap this creature and you lose (?P<penalty>[1-9]\d*) life\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _build_compiled(match: re.Match[str]) -> CompiledEffectTemplate:
    exclude_source = match.group("other") is not None
    penalty_life = int(match.group("penalty"))
    effect = sac_power_loss_or_penalty_effect(
        penalty_life=penalty_life,
        controller="$controller",
        exclude_source=exclude_source,
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-107-numbers-and-symbols",
            "cr-119-life",
            "cr-400-zones",
            "cr-608-resolving-spells-and-abilities",
            "cr-701-keyword-actions",
            MECHANIC,
        ),
    )


def sac_power_loss_or_penalty_body(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body matching the closed sacrifice-for-power-loss or tap+penalty wording.

    Strictly fails closed when ``source_is_permanent`` is not True or on any altered wording.
    """
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None or source_is_permanent is not True:
        return None
    return _build_compiled(match)


def sac_power_loss_or_penalty_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your upkeep, sacrifice a creature [other than this creature],
    then each opponent loses life equal to the sacrificed creature's power. If you can't sacrifice
    a creature, tap this creature and you lose <N> life.'

    Strictly fails closed on non-permanent sources, non-upkeep timing, optional/targeted wording,
    non-positive or variable penalty life, altered stats/recipients, or trailing extra clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None or source_is_permanent is not True:
        return None
    return _build_compiled(match)


def sac_power_loss_or_penalty_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield controller-upkeep trigger whose body matches this closed template."""
    if (binding.event.value, binding.active_zone) != ("step.begin", "battlefield"):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if event_condition is None:
        return None
    if FrozenMap(thaw_value(event_condition)) != FrozenMap(controller_step_condition("upkeep")):
        return None
    return sac_power_loss_or_penalty_body(body, source_is_permanent=True)


__all__ = [
    "sac_power_loss_or_penalty_body",
    "sac_power_loss_or_penalty_template",
    "sac_power_loss_or_penalty_trigger_template",
]
