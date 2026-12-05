"""Compile the exact own-turn sacrifice source-power counter result."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import sacrifice_source_power as rules
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def sacrifice_source_power_node(*, node_id, line, material_line, span, card_name,
                                capability_registry, capability_profile, residuals):
    subject = native.sacrifice_source_power_subject(material_line)
    if subject is None or not (source_self_permanent_type(subject) or SourceReferenceSpec(card_name).matches(subject)):
        return None
    gate = explicit_capabilities_gate(rules.DEPENDENCIES, capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The own-turn sacrifice and exact other-creature residue need their original source-power owner",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.sacrificed", event_condition=rules.condition(), effects=(rules.effect(),),
        target_schema=rules.target_schema(), lowerable=True, exact=not blockers, template_id=rules.TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blockers,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
