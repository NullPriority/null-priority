"""Lower Mysterious Stranger's ETB per-graveyard exile and conditional random copy-cast."""

from __future__ import annotations

from ..rules.mysterious_stranger import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def mysterious_stranger_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Mysterious Stranger requires graveyard exile, random selection, and copy-cast capabilities",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-707-12-casting-card-copies"),
    )
