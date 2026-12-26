"""Lower the first three ordered results of a controlled Landfall ability."""

from __future__ import annotations

import re

from ..rules.landfall_resolution_ordinal import CONDITION, DEPENDENCIES, TEMPLATE, instruction
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"(?:landfall [—-] )?whenever a land you control enters, "
    r"you gain 4 life if this is the first time this ability has resolved this turn\. "
    r"if it's the second time, add \{r\}\{g\}\{w\}\{u\}\. "
    r"if it's the third time, (?P<source>.+?) deals 4 damage to each opponent and each planeswalker you don't control\.",
    re.IGNORECASE,
)


def landfall_ordinal_node(*, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.replace("’", "'").split())
    match = _CLAUSE.fullmatch(normalized)
    if match is None or not SourceReferenceSpec(card_name).matches(match.group("source")):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="land.enter",
        reason="Landfall requires its committed ability-resolution ordinal and three fixed results",
        template_id=TEMPLATE, effects=(instruction(),), event_condition=CONDITION,
        mechanics=("cr-603-handling-triggered-abilities", "cr-119-life", "fixed-resolution-mana", "cr-120-damage"),
    )
