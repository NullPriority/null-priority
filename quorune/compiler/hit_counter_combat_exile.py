"""Lower combat-damage exile + hit counter + 3-card loss + shuffle-self triggers (Etrata)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.hit_counter_combat_exile import (
    DEPENDENCIES, EVENT, TARGET_SCHEMA, TEMPLATE, event_condition, instruction, matches_clause,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def hit_counter_combat_exile_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line, card_name=card_name):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Combat-damage hit-counter exile requires exile, counters, loss, and shuffle owners",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=event_condition(), target_schema=dict(TARGET_SCHEMA),
        effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "exile",
            "cr-115-targets",
            "cr-122-counters",
            "fixed-controller-shuffle",
        ),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
