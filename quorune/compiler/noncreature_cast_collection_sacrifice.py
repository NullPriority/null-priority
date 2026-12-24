"""Lower Charitable Levy's noncreature-spell collection counter / sacrifice / draw / optional Plains fetch trigger."""

from __future__ import annotations

import re

from ..rules.noncreature_cast_collection_sacrifice import (
    CONDITION, DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"whenever a player casts a noncreature spell, put a collection counter on this enchantment\. "
    r"then if there are three or more collection counters on it, sacrifice it\. "
    r"if you do, draw a card, then you may search your library for a plains card, "
    r"put it onto the battlefield tapped, then shuffle\.",
    re.IGNORECASE,
)


def noncreature_cast_collection_sacrifice_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    if _CLAUSE.fullmatch(normalized) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=CONDITION,
        reason="Collection counter sacrifice trigger requires counter placement, sacrifice, draw, Plains search, and shuffle ownership",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "cr-122-counters",
            "cr-701-17-sacrifice",
            "cr-121-drawing-a-card",
            "cr-701-19-search",
            "cr-701-20-shuffle",
        ),
    )
