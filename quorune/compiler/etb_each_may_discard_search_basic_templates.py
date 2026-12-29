"""Neutral compiler template for ETB each-player optional discard then basic-land search."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.etb_each_may_discard_search_basic import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    TEMPLATE,
    VARIANT,
    etb_each_may_discard_search_basic_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node


_BODY_TAIL = (
    r"each player may discard a card\. "
    r"Each player who discarded a card this way may search their library for a "
    r"basic land card, reveal it, put it into their hand, then shuffle(?: their library)?\.?"
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"When (?:this (?:creature|permanent)|~) enters(?: the battlefield)?, {_BODY_TAIL}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _compile_match() -> CompiledEffectTemplate:
    effect = etb_each_may_discard_search_basic_effect(
        controller="$controller",
        card_filter="basic_land",
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        CORE_MECHANICS,
    )


def etb_each_may_discard_search_basic_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after a self-ETB trigger prefix."""
    if source_is_permanent is not True or type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compile_match()


def etb_each_may_discard_search_basic_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters[ the battlefield], each player may discard a card.
    Each player who discarded a card this way may search their library for a basic land card,
    reveal it, put it into their hand, then shuffle[ their library].'

    Fails closed on non-permanent sources, non-optional wording, restricted player scopes
    ('each opponent', 'target player'), non-basic land filters, alternate destinations,
    missing shuffle clauses, and trailing clauses.
    """
    if source_is_permanent is not True or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compile_match()


def etb_each_may_discard_search_basic_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-ETB trigger binding matching this closed template."""
    if (
        binding is None
        or getattr(getattr(binding, "event", None), "value", None) not in {EVENT, "permanent.enter"}
        or getattr(binding, "active_zone", None) != ACTIVE_ZONE
        or getattr(binding, "variant", None) != VARIANT
        or body != getattr(binding, "body", None)
    ):
        return None
    return etb_each_may_discard_search_basic_body_template(body, source_is_permanent=True)


def etb_each_may_discard_search_basic_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    """Lower a matching ETB each-player optional discard and basic-land search trigger."""
    compiled = etb_each_may_discard_search_basic_template(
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
        reason=(
            "ETB each-player optional discard and basic-land search requires APNAP "
            "simultaneous discard reveal and simultaneous basic-land reveal/shuffle"
        ),
        template_id=template_id,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        effects=effects,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=mechanics,
    )


__all__ = [
    "etb_each_may_discard_search_basic_body_template",
    "etb_each_may_discard_search_basic_node",
    "etb_each_may_discard_search_basic_template",
    "etb_each_may_discard_search_basic_trigger_template",
]
