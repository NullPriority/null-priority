"""Lower 'At the beginning of each opponent's upkeep, the next time they would draw a card this turn, ...'"""

from __future__ import annotations

import re

from ..rules.opponent_upkeep_impulse_draw_replacement import (
    CONDITION, DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"at the beginning of each opponent's upkeep, the next time they would draw a card this turn, "
    r"instead they exile the top card of their library\. they may play it this turn\.",
    re.IGNORECASE,
)


def opponent_upkeep_impulse_draw_replacement_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    if _CLAUSE.fullmatch(normalized) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=CONDITION,
        reason="Opponent upkeep draw replacement requires scheduled draw replacement, impulse exile, and upkeep trigger ownership",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-614-replacement-effects", "cr-121-drawing-a-card"),
    )
