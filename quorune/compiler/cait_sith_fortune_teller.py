"""Lower Cait Sith, Fortune Teller's Lucky Slots beginning-of-combat trigger."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.cait_sith_fortune_teller import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, effects, matches_clause,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def cait_sith_fortune_teller_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Cait Sith, Fortune Teller requires scry, impulse exile, reflexive trigger, and +X/+0 capabilities",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=EVENT_CONDITION, effects=effects(),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-603-12-reflexive-triggered-abilities", "cr-701-22-scry"),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
