"""Lower self-death optional exile triggers that queue their declared reflexive trigger."""

from __future__ import annotations

from ..rules.self_death_exile_reflexive import (
    DEPENDENCIES, EVENT, TEMPLATE, RETURN_TEMPLATE, RETURN_VERSION, RETURN_DEPENDENCIES,
    instruction, matches_clause, matches_return_clause,
)
from .gated_node import build_gated_triggered_node


def self_death_exile_reflexive_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if matches_return_clause(material_line, card_name=card_name):
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=RETURN_DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event=EVENT,
            reason="Self-exile must commit before the controller targets a creature card in their graveyard",
            template_id=RETURN_TEMPLATE, effects=(instruction(RETURN_VERSION),),
            mechanics=("cr-603-handling-triggered-abilities", "fixed-optional-effect-choice",
                       "exile", "return-to-owner-hand", "cr-115-targets"),
        )
    if not matches_clause(material_line, card_name=card_name):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT,
        reason="Self-death optional exile reflexive requires optional choice, reflexive trigger, and per-opponent exile",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "fixed-optional-effect-choice",
            "exile",
            "cr-115-targets",
            "fixed-homogeneous-target-set",
            "any-number-target-set",
            "fixed-per-player-target-set",
        ),
    )
