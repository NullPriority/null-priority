"""Lower combat-damage exile + hit counter + 3-card loss + shuffle-self triggers (Etrata)."""

from __future__ import annotations

from ..rules.hit_counter_combat_exile import (
    DEPENDENCIES, EVENT, TARGET_SCHEMA, TEMPLATE, event_condition, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def hit_counter_combat_exile_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line, card_name=card_name):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=event_condition(),
        target_schema=dict(TARGET_SCHEMA),
        reason="Combat-damage hit-counter exile requires exile, counters, loss, and shuffle owners",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "exile",
            "cr-115-targets",
            "cr-122-counters",
            "fixed-controller-shuffle",
        ),
    )
