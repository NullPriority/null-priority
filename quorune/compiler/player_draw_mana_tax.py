"""Isolated compiler for any-player draw optional fixed generic mana tax (Phyrexian Tyranny)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import player_draw_mana_tax as rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def player_draw_mana_tax_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span,
    capability_registry,
    capability_profile: str,
    residuals,
):
    parsed = rules.parse_clause(material_line)
    if parsed is None:
        return None
    cost_generic, life_loss = parsed
    gate = explicit_capabilities_gate(
        rules.DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blockers = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason="Any-player draw mana tax requires its dedicated optional payment / life-loss capability",
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event=rules.EVENT,
        event_condition=None,
        effects=(rules.instruction(cost_generic=cost_generic, life_loss=life_loss),),
        lowerable=True,
        exact=not blockers,
        template_id=rules.TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-119-life", "cr-118-costs"),
        residual_ids=blockers,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
