"""Lower Cait Sith, Fortune Teller's Lucky Slots beginning-of-combat trigger."""

from __future__ import annotations

from ..rules.cait_sith_fortune_teller import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, effects, matches_clause,
)
from .gated_node import build_gated_triggered_node


def cait_sith_fortune_teller_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Cait Sith, Fortune Teller requires scry, impulse exile, reflexive trigger, and +X/+0 capabilities",
        template_id=TEMPLATE, effects=effects(),
        mechanics=("cr-603-handling-triggered-abilities", "cr-603-12-reflexive-triggered-abilities", "cr-701-22-scry"),
    )
