"""Neutral compiler template for untargeted bounce-creature + LKI power counters."""

from __future__ import annotations

from ..rules.bounce_power_counters import (
    MECHANIC,
    TEMPLATE,
    bounce_power_counters_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PATTERN = re.compile(
    r"(?P<optional>You may )?return (?P<which>another|a) creature you control to its owner's hand, "
    r"then put a number of \+1/\+1 counters equal to that creature's power on this creature\.?",
    re.IGNORECASE,
)


def bounce_power_counters_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile '[You may] return another/a creature you control to its owner's hand,
    then put a number of +1/+1 counters equal to that creature's power on this creature.'

    Strictly fails closed on non-permanent sources (when ``source_is_permanent`` is not True),
    targeted wording, altered counter kinds, non-power stats, conditional 'if you do' clauses,
    or trailing extra clauses.
    """
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    if not normalized:
        return None
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if source_is_permanent is not True:
        return None
    optional = match["optional"] is not None
    exclude_source = match["which"].casefold() == "another"
    effect = bounce_power_counters_effect(
        controller="$controller",
        optional=optional,
        exclude_source=exclude_source,
        counter_name="+1/+1",
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-107-numbers-and-symbols",
            "cr-400-zones",
            "cr-608-resolving-spells-and-abilities",
            "return-to-owner-hand",
            MECHANIC,
        ),
    )


def bounce_power_counters_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield step trigger whose body matches this closed template."""
    if (binding.event.value, binding.active_zone) != ("step.begin", "battlefield"):
        return None
    return bounce_power_counters_template(body, source_is_permanent=True)


__all__ = [
    "bounce_power_counters_template",
    "bounce_power_counters_trigger_template",
]
