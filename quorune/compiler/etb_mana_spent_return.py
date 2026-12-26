"""Isolated compiler for ETB noncreature/nonland permanent return with MV <= mana spent (Astelli Reclaimer)."""

from __future__ import annotations

from ..rules import etb_mana_spent_return as rules
from .gated_node import build_gated_triggered_node


def etb_mana_spent_return_node(
    *,
    card_name: str,
    node_id: str,
    line: str,
    material_line: str,
    span,
    capability_registry,
    capability_profile: str,
    residuals,
):
    if not rules.matches_clause(material_line, card_name=card_name):
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=rules.DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=rules.EVENT,
        reason="ETB mana-spent graveyard return requires its dedicated capability",
        template_id=rules.TEMPLATE,
        event_condition=None,
        effects=(rules.instruction(),),
        target_schema=rules.target_schema(),
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets", "cr-400-7-object-identity"),
    )
