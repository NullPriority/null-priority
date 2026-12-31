"""Neutral compiler template for upkeep optional target exile + source control donation."""

from __future__ import annotations

from ..rules.exile_donate_source import (
    MECHANIC,
    TEMPLATE,
    canonical_source_permanent_type,
    exile_donate_source_effect,
)
from ..rules.source_references import source_self_permanent_pattern
from . import regex_working_set as re
from .direct_target import direct_permanent_target_spec
from .effect_template_result import CompiledEffectTemplate


_SOURCE_SELF_PATTERN = source_self_permanent_pattern()

_BODY_TEXT = (
    r"you may exile (?P<target>target [^.]+?)\. "
    r"if you do, (?:its|that permanent's) controller gains control of "
    rf"(?P<source>{_SOURCE_SELF_PATTERN})\.?"
)

_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"at the beginning of your upkeep, {_BODY_TEXT}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match) -> CompiledEffectTemplate | None:
    target_text = match["target"].strip()
    target_spec = direct_permanent_target_spec(target_text)
    if target_spec is None:
        return None
    target_schema = target_spec.to_target_schema()
    if (
        not isinstance(target_schema, dict)
        or target_schema.get("zones") != ["battlefield"]
        or target_schema.get("categories") != ["permanent"]
        or target_schema.get("count") != 1
        or target_schema.get("up_to")
    ):
        return None
    source_type = canonical_source_permanent_type(match["source"])
    if source_type is None:
        return None
    effect = exile_donate_source_effect(
        controller="$controller",
        target="$target.0",
        source="$source.zone_object",
        optional=True,
        source_permanent_type=source_type,
    )
    return (
        TEMPLATE,
        (effect,),
        target_schema,
        (
            "cr-115-targets",
            "cr-608-resolving-spells-and-abilities",
            "cr-611-continuous-effects",
            "exile",
            "fixed-recipient-control",
            "fixed-target-controller-information",
            MECHANIC,
        ),
    )


def exile_donate_source_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'you may exile target <types>. If you do, its controller gains control
    of this <source-type>.'

    Generalized across closed direct permanent target predicates and supported self
    permanent descriptors. Strictly fails closed on non-permanent/unknown sources,
    mandatory wording, 'then' instead of 'If you do', owner instead of controller,
    up-to/multi targets, non-battlefield zones, durations, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def exile_donate_source_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your upkeep, you may exile target <types>.
    If you do, its controller gains control of this <source-type>.'

    Strictly fails closed on non-permanent/unknown sources, non-upkeep timing,
    altered recipients, duration clauses, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def exile_donate_source_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield 'your upkeep' trigger whose body matches this closed template."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (event_value, getattr(binding, "active_zone", None)) != ("step.begin", "battlefield"):
        return None
    variant = getattr(binding, "variant", None)
    if variant is None or str(variant).casefold() != "your upkeep":
        return None
    return exile_donate_source_body_template(body, source_is_permanent=True)


__all__ = [
    "exile_donate_source_body_template",
    "exile_donate_source_template",
    "exile_donate_source_trigger_template",
]
