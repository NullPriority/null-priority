"""Lower combat-damage self-sacrifice triggers revealing a creature and dealing Demon power damage."""

from __future__ import annotations

from ..rules.sacrifice_reveal_creature_demon import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def sacrifice_reveal_creature_demon_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line, card_name=card_name):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Sacrifice reveal creature Demon requires combat damage, reveal, shuffle, and damage",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "reveal-until-library-selection",
            "cr-120-damage",
        ),
    )
