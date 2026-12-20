"""Lower Aura entry triggers that tap enchanted permanent and unattach it if it's an Equipment."""

from __future__ import annotations

import re

from ..rules.tap_enchanted_unattach_equipment import (
    DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"when this aura enters, tap enchanted permanent\. if it's an equipment, unattach it\.",
    re.IGNORECASE,
)


def tap_enchanted_unattach_equipment_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    if _CLAUSE.fullmatch(normalized) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT,
        reason="Aura entry tap and Equipment unattach require attachment info and tap effect",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", "tap-and-untap", "cr-701-3-attach"),
    )
