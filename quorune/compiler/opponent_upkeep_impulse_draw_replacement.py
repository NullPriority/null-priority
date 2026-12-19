"""Lower 'At the beginning of each opponent's upkeep, the next time they would draw a card this turn, ...'"""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.opponent_upkeep_impulse_draw_replacement import (
    CONDITION, DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Opponent upkeep draw replacement requires scheduled draw replacement, impulse exile, and upkeep trigger ownership",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=CONDITION, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-614-replacement-effects", "cr-121-drawing-a-card"),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
