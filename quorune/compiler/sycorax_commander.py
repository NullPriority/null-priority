"""Lower Sycorax Commander's ETB villainous choice trigger."""

from __future__ import annotations

from ..rules.sycorax_commander import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def sycorax_commander_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Sycorax Commander requires damage, draw, discard, and choice capabilities",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-701-55-villainous-choice"),
    )
