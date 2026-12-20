"""Lower self-death optional exile triggers that queue a per-opponent creature exile reflexive trigger."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.self_death_exile_reflexive import (
    DEPENDENCIES, EVENT, TEMPLATE, instruction, matches_clause,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def self_death_exile_reflexive_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if not matches_clause(material_line, card_name=card_name):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Self-death optional exile reflexive requires optional choice, reflexive trigger, and per-opponent exile",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "fixed-optional-effect-choice",
            "exile",
            "cr-115-targets",
            "fixed-homogeneous-target-set",
            "any-number-target-set",
            "fixed-per-player-target-set",
        ),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
