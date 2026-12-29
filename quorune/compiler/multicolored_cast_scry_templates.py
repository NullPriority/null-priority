"""Neutral compiler helper for multicolored-cast scry with an all-colors token bonus."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.cast_spell_all_colors_bonus import (
    MECHANIC,
    TEMPLATE,
    cast_spell_all_colors_bonus_node_capabilities,
    multicolored_cast_event_condition,
    scry_effect,
    token_bonus_effect,
)
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .scry_templates import fixed_scry_effect_template
from .token_templates import _single_fixed_token_creation_effect_template


_PATTERN = re.compile(
    r"Whenever you cast a multicolored spell, "
    r"(?P<scry>scry [1-9][0-9]*)\. "
    r"If that spell was all colors, "
    r"(?P<token>create (?:an?|[1-9][0-9]*|[a-z]+) .+ creature tokens?(?: with .+?)?)\.?",
    re.IGNORECASE,
)


def multicolored_cast_scry_template(text: str):
    """Compile 'Whenever you cast a multicolored spell, scry <N>. If that spell was all colors,
    create a <P/T> <color> <subtypes> creature token [with <keywords>].'

    Delegates scry and token lowering strictly to canonical templates and fails closed
    on non-canonical counts, non-creature tokens, extra clauses, or unmapped keywords.
    """
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    if not normalized:
        return None
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    scry = fixed_scry_effect_template(match.group("scry") + ".")
    if scry is None:
        return None
    token_body = match.group("token")
    lowered_token = _single_fixed_token_creation_effect_template(token_body + ".")
    if lowered_token is None or lowered_token.template_id != "create-fixed-creature-token-v2":
        return None
    try:
        scry_eff = scry_effect(scry.count)
        bonus_eff = token_bonus_effect(lowered_token.effect)
    except (TypeError, ValueError, KeyError):
        return None
    effects = (scry_eff, bonus_eff)
    event_condition = multicolored_cast_event_condition()
    dependencies = cast_spell_all_colors_bonus_node_capabilities(
        effects,
        None,
        event_condition=event_condition,
    )
    if not dependencies:
        return None
    mechanics = tuple(
        dict.fromkeys((
            "cr-603-handling-triggered-abilities",
            "trigger-event-normalized-spell-cast",
            *scry.mechanics,
            *lowered_token.mechanics,
            MECHANIC,
        ))
    )
    return TEMPLATE, event_condition, effects, dependencies, mechanics


def multicolored_cast_scry_all_colors_token_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    """Lower a multicolored-cast scry trigger with an all-colors creature token bonus."""
    compiled = multicolored_cast_scry_template(material_line)
    if compiled is None:
        return None
    template_id, event_condition, effects, dependencies, mechanics = compiled
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="spell.cast",
        reason=(
            "Multicolored-cast scry with an all-colors token bonus requires "
            "normalized cast color snapshots, fixed scry, and fixed token creation"
        ),
        template_id=template_id,
        event_condition=event_condition,
        effects=effects,
        mechanics=mechanics,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )


__all__ = [
    "multicolored_cast_scry_all_colors_token_node",
    "multicolored_cast_scry_template",
]
