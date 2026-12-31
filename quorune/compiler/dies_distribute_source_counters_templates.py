"""Generic compiler template for optional non-targeted death counter distribution."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.dies_distribute_source_counters import (
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    SUPPORTED_COUNTER_NAMES,
    TEMPLATE,
    dies_distribute_source_counters_effect,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node


_SUBJECT_PATTERN = (
    r"this (?:artifact|creature|enchantment|land|permanent)|"
    r"[A-Z][A-Za-z0-9', -]{0,80}"
)

_FULL_PATTERN = re.compile(
    rf"^When (?P<subject>{_SUBJECT_PATTERN}) dies, you may distribute a number "
    r"of (?P<counter>[+-]\d+/[+-]\d+) counters equal to the number of "
    r"(?P<ref_counter>[+-]\d+/[+-]\d+) counters on "
    rf"(?P<ref>{_SUBJECT_PATTERN}|it) among any number of creatures you control\.$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _subject_key(subject: str, *, source_name: str | None = None) -> tuple[str, str] | None:
    cleaned = _normalize(subject)
    if not cleaned:
        return None
    self_type = source_self_permanent_type(cleaned)
    if self_type is not None:
        return ("self_type", self_type.casefold())
    if source_name and SourceReferenceSpec(source_name).matches(cleaned):
        return ("source_name", _normalize(source_name).casefold())
    return None


def _matches_pair(first: str, second: str, *, source_name: str | None) -> bool:
    first_key = _subject_key(first, source_name=source_name)
    if first_key is None:
        return False
    if _normalize(second).casefold() == "it":
        return True
    second_key = _subject_key(second, source_name=source_name)
    return second_key is not None and second_key == first_key


def dies_distribute_source_counters_template(
    text: str,
    *,
    source_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When <self> dies, you may distribute a number of +1/+1 counters
    equal to the number of +1/+1 counters on <self|it> among any number of
    creatures you control.'
    """
    if source_is_permanent is not True or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or "(" in normalized or ")" in normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_pair(match["subject"], match["ref"], source_name=source_name):
        return None
    counter_name = match["counter"].casefold()
    ref_counter = match["ref_counter"].casefold()
    if counter_name != ref_counter or counter_name not in SUPPORTED_COUNTER_NAMES:
        return None
    try:
        effect = dies_distribute_source_counters_effect(
            counter_name=counter_name,
            optional=True,
            controller_relation="you",
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        CORE_MECHANICS,
    )


def dies_distribute_source_counters_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
):
    """Lower a matching non-targeted death counter distribution line into a gated node."""
    compiled = dies_distribute_source_counters_template(
        material_line,
        source_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=EVENT,
        reason=(
            "Dies counter distribution trigger requires source death LKI counter "
            "capture and non-targeted counter placement"
        ),
        template_id=template_id,
        effects=effects,
        target_schema=target_schema,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=mechanics,
    )


__all__ = [
    "dies_distribute_source_counters_node",
    "dies_distribute_source_counters_template",
]
