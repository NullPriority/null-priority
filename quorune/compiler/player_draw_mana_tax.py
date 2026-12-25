"""Isolated compiler for any-player draw optional fixed generic mana tax (Phyrexian Tyranny)."""

from __future__ import annotations

from ..rules import player_draw_mana_tax as rules
from .gated_node import build_gated_triggered_node


def player_draw_mana_tax_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span,
    capability_registry,
    capability_profile: str,
    residuals,
):
    parsed = rules.parse_clause(material_line)
    if parsed is None:
        return None
    cost_generic, life_loss = parsed
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=rules.DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=rules.EVENT,
        reason="Any-player draw mana tax requires its dedicated optional payment / life-loss capability",
        template_id=rules.TEMPLATE,
        effects=(rules.instruction(cost_generic=cost_generic, life_loss=life_loss),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-119-life", "cr-118-costs"),
    )
