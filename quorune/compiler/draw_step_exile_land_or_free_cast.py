"""Lower Omen Machine's draw-step exile top -> land onto battlefield or cast free if able."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.draw_step_exile_land_or_free_cast import (
    CONDITION, DEPENDENCIES, EVENT, TEMPLATE, instruction,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Draw-step exile land-or-free-cast requires top exile, battlefield entry, free cast, and draw-step trigger ownership",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=CONDITION, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-601-casting-spells", "cr-608-resolving-spells-and-abilities"),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
