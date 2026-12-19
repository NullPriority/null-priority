"""Lower combat-damage self-sacrifice triggers revealing a creature and dealing Demon power damage."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.sacrifice_reveal_creature_demon import (
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def sacrifice_reveal_creature_demon_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line, card_name=card_name):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Sacrifice reveal creature Demon requires combat damage, reveal, shuffle, and damage",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=EVENT_CONDITION, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "reveal-until-library-selection",
            "cr-120-damage",
        ),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
