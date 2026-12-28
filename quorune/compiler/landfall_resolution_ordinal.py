"""Lower ordered results of a controlled Landfall ability."""

from __future__ import annotations

import re

from ..rules.landfall_resolution_ordinal import (
    CONDITION, DEPENDENCIES, INVESTIGATE_DEPENDENCIES, TEMPLATE, instruction, life_investigate_instruction,
)
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"(?:landfall [—-] )?whenever a land you control enters, "
    r"you gain 4 life if this is the first time this ability has resolved this turn\. "
    r"if it's the second time, add \{r\}\{g\}\{w\}\{u\}\. "
    r"if it's the third time, (?P<source>.+?) deals 4 damage to each opponent and each planeswalker you don't control\.",
    re.IGNORECASE,
)
_LIFE_INVESTIGATE = re.compile(
    r"(?:landfall [—-] )?whenever a land you control enters, you gain 1 life\. "
    r"if this is the second time this ability has resolved this turn, investigate\.",
    re.IGNORECASE,
)


def landfall_ordinal_node(*, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.replace("’", "'").split())
    if _LIFE_INVESTIGATE.fullmatch(normalized):
        result = life_investigate_instruction()
        dependencies = INVESTIGATE_DEPENDENCIES
        mechanics = ("investigate", "fixed-token-production", "cr-111-tokens")
    elif (match := _CLAUSE.fullmatch(normalized)) and SourceReferenceSpec(card_name).matches(match["source"]):
        result = instruction()
        dependencies = DEPENDENCIES
        mechanics = ("fixed-resolution-mana", "cr-120-damage")
    else:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="land.enter",
        reason="Landfall requires its committed ability-resolution ordinal and fixed results",
        template_id=TEMPLATE, effects=(result,), event_condition=CONDITION,
        mechanics=("cr-603-handling-triggered-abilities", "cr-119-life", *mechanics),
    )
