"""Source-spanned ingress for the original controlled-creature death."""

from _quorune_rules_native import native_death_toughness_return_body

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.death_toughness_return import (
    DEPENDENCIES, EVENT, MECHANIC, TEMPLATE, death_toughness_condition,
    death_toughness_return_effect, death_toughness_target_schema,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def death_toughness_return_node(*, node_id, line, material_line, span, card_name,
                                capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"Whenever (?P<source>.+?) or another creature you control dies, (?P<body>.+)",
        " ".join(material_line.split()), re.I,
    )
    if (match is None or not SourceReferenceSpec(card_name).matches(match["source"])
            or not native_death_toughness_return_body(match["body"])):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blockers = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span, blockers=gate.blockers,
        reason="The target needs the original death's last-known toughness and incarnation.",
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        event=EVENT, active_zone="battlefield", lowerable=True, exact=not gate.blockers,
        template_id=TEMPLATE, event_condition=death_toughness_condition(),
        effects=(death_toughness_return_effect(),), target_schema=death_toughness_target_schema(),
        mechanics=("return-to-owner-hand", "cr-115-targets", MECHANIC),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blockers,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )
