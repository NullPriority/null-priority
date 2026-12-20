"""Lower Boonweaver Giant's ETB Aura search across graveyard, hand, and library."""

from __future__ import annotations

from ..rules.boonweaver_giant import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def boonweaver_giant_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Boonweaver Giant requires Aura attachment, optional choice, and library selection",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-701-19-search", "cr-303-4-aura"),
    )
