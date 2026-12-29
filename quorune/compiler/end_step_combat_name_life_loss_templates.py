"""Neutral compiler template for end-step combat-damage-by-name life-loss triggers."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.end_step_combat_name_life_loss import (
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    TEMPLATE,
    end_step_combat_name_life_loss_effect,
    event_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node


_FULL_PATTERN = re.compile(
    r"At the beginning of your end step, each opponent dealt combat damage this game "
    r"by a creature named (?P<name>[^.;:\n]+?) loses life equal to the amount of life "
    r"you gained this turn\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def end_step_combat_name_life_loss_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your end step, each opponent dealt combat damage
    this game by a creature named <NAME> loses life equal to the amount of life you
    gained this turn.'
    """
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _FULL_PATTERN.fullmatch(_normalize(text))
    if match is None:
        return None
    source_name = match["name"].strip()
    try:
        effect = end_step_combat_name_life_loss_effect(
            controller="$controller",
            source_name=source_name,
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        CORE_MECHANICS,
    )


def end_step_combat_name_life_loss_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    """Lower a matching end-step combat-damage-name life-loss trigger into a gated node."""
    compiled = end_step_combat_name_life_loss_template(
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
        reason="End-step combat-damage-name life-loss trigger requires game-long combat damage attribution and current-turn life gain",
        template_id=template_id,
        event_condition=event_condition(),
        effects=effects,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=mechanics,
    )


__all__ = [
    "end_step_combat_name_life_loss_node",
    "end_step_combat_name_life_loss_template",
]
