"""Lower Charitable Levy's noncreature-spell collection counter / sacrifice / draw / optional Plains fetch trigger."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.noncreature_cast_collection_sacrifice import (
    CONDITION, DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Collection counter sacrifice trigger requires counter placement, sacrifice, draw, Plains search, and shuffle ownership",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=CONDITION, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "cr-122-counters",
            "cr-701-17-sacrifice",
            "cr-121-drawing-a-card",
            "cr-701-19-search",
            "cr-701-20-shuffle",
        ),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
