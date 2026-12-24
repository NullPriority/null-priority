"""Lower Omen Machine's draw-step exile top -> land onto battlefield or cast free if able."""

from __future__ import annotations

import re

from ..rules.draw_step_exile_land_or_free_cast import (
    CONDITION, DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"at the beginning of each player's draw step, that player exiles the top card of their library\. "
    r"if it's a land card, the player puts it onto the battlefield\. "
    r"otherwise, the player casts it without paying its mana cost if able\.",
    re.IGNORECASE,
)


def draw_step_exile_land_or_free_cast_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    if _CLAUSE.fullmatch(normalized) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=CONDITION,
        reason="Draw-step exile land-or-free-cast requires top exile, battlefield entry, free cast, and draw-step trigger ownership",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-601-casting-spells", "cr-608-resolving-spells-and-abilities"),
    )
