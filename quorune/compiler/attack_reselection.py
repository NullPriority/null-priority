"""Lower the declare-attackers self-entry window separately from resolution."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.attack_reselection import DEPENDENCIES, EFFECT, TARGET
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def reselection_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()) != (
            "when this artifact enters during the declare attackers step, you may reselect which "
            "player or permanent target attacking creature is attacking."):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Attack reselection requires the current defending recipient and attacking target",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.enter.self", lowerable=True, exact=not blocked,
        template_id="declare-attackers-entry-reselect-v1", effects=(dict(EFFECT),), target_schema=dict(TARGET),
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)


def reselection_batch_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..rules.attack_reselection_batch import DEPENDENCIES as BATCH_DEPS, EFFECT as BATCH_EFFECT, TEMPLATE as BATCH_TEMPLATE

    normalized = " ".join(material_line.casefold().split())
    if normalized != (
        "when this creature enters during the declare attackers step, for each attacking creature, "
        "you may reselect which player or permanent that creature is attacking."
    ):
        return None
    gate = explicit_capabilities_gate(BATCH_DEPS, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Batch attack reselection requires the current defending recipients for attacking creatures",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.enter.self", lowerable=True, exact=not blocked,
        template_id=BATCH_TEMPLATE, effects=(dict(BATCH_EFFECT),), target_schema=None,
        mechanics=("cr-603-handling-triggered-abilities",),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
