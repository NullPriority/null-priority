"""Lower own end-step optional sacrifice triggers revealing a lesser-MV nonlegendary creature."""

from __future__ import annotations

from ..rules.end_step_sacrifice_reveal_lesser import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def end_step_sacrifice_reveal_lesser_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="End-step sacrifice reveal lesser requires optional choice, sacrifice, and reveal-until",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "reveal-until-library-selection"),
    )
