"""Lower optional pay-life-equal-to-entrant's-power +1/+1 counter entry triggers."""

from __future__ import annotations

from ..rules.entry_pay_life_counters import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_triggered_node


def entry_pay_life_counters_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Entry pay-life-equal-power counters requires optional choice, life payment, and counter placement",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "fixed-optional-effect-choice",
            "cr-119-life",
            "cr-122-counters",
        ),
    )
