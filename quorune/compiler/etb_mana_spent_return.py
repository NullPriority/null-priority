"""Isolated compiler for ETB noncreature/nonland permanent return with MV <= mana spent (Astelli Reclaimer)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import etb_mana_spent_return as rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def etb_mana_spent_return_node(
    *,
    card_name: str,
    node_id: str,
    line: str,
    material_line: str,
    span,
    capability_registry,
    capability_profile: str,
    residuals,
):
    if not rules.matches_clause(material_line, card_name=card_name):
        return None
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
            reason="ETB mana-spent graveyard return requires its dedicated capability",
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
        effects=(rules.instruction(),),
        target_schema=rules.target_schema(),
        lowerable=True,
        exact=not blockers,
        template_id=rules.TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets", "cr-400-7-object-identity"),
        residual_ids=blockers,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
