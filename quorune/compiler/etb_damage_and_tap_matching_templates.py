"""Neutral compiler template for ETB damage-and-tap matching permanent triggers."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.etb_damage_and_tap_matching import (
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    SUPPORTED_KEYWORDS,
    TEMPLATE,
    etb_damage_and_tap_matching_effect,
    event_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node


_KEYWORDS_ALT = "|".join(
    re.escape(kw) for kw in sorted(SUPPORTED_KEYWORDS, key=len, reverse=True)
)
_FULL_PATTERN = re.compile(
    r"When this creature (?:enters|enters the battlefield), "
    r"it deals (?P<amount>[1-9][0-9]*) damage to each (?P<ptype>creature)"
    rf"(?: (?P<kw_mode>with|without) (?P<keyword>{_KEYWORDS_ALT}))?"
    r"(?: (?P<scope>your opponents control|you control))?"
    r"\. Tap those creatures\.?",
    re.IGNORECASE,
)

_SCOPE_MAP = {
    None: "all",
    "your opponents control": "opponents_control",
    "you control": "you_control",
}


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def etb_damage_and_tap_matching_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, it deals <N> damage to each creature
    [with/without <keyword>] [your opponents control | you control]. Tap those
    creatures.'
    """
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _FULL_PATTERN.fullmatch(_normalize(text))
    if match is None:
        return None
    amount = int(match["amount"])
    ptype = match["ptype"].casefold()
    raw_scope = match["scope"].casefold() if match["scope"] is not None else None
    scope = _SCOPE_MAP.get(raw_scope)
    if scope is None:
        return None
    kw_mode = match["kw_mode"].casefold() if match["kw_mode"] is not None else None
    keyword = match["keyword"].casefold() if match["keyword"] is not None else None
    required_keywords = (keyword,) if kw_mode == "with" and keyword is not None else ()
    excluded_keywords = (keyword,) if kw_mode == "without" and keyword is not None else ()
    try:
        effect = etb_damage_and_tap_matching_effect(
            controller="$controller",
            amount=amount,
            permanent_type=ptype,
            scope=scope,
            required_keywords=required_keywords,
            excluded_keywords=excluded_keywords,
            tap_matched=True,
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        CORE_MECHANICS,
    )


def etb_damage_and_tap_matching_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    """Lower a matching ETB damage-and-tap trigger into a gated triggered node."""
    compiled = etb_damage_and_tap_matching_template(
        material_line,
        source_is_permanent=True,
    )
    if compiled is None:
        return None
    template_id, effects, _target_schema, mechanics = compiled
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=EVENT,
        reason="ETB damage-and-tap matching trigger requires canonical damage batching and tap-state transition",
        template_id=template_id,
        event_condition=event_condition(),
        effects=effects,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=mechanics,
    )


__all__ = [
    "etb_damage_and_tap_matching_node",
    "etb_damage_and_tap_matching_template",
]
