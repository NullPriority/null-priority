"""Lower the first three ordered results of a controlled Landfall ability."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.landfall_resolution_ordinal import CONDITION, DEPENDENCIES, TEMPLATE, instruction
from ..rules.source_references import SourceReferenceSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Landfall requires its committed ability-resolution ordinal and three fixed results",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="land.enter", event_condition=CONDITION, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-119-life", "fixed-resolution-mana", "cr-120-damage"),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
