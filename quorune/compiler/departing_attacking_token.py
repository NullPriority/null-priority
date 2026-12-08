from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import departing_attacking_token as rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def departing_attacking_token_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_departing_attacking_token(material_line):
        return None
    gate = explicit_capabilities_gate(rules.DEPENDENCIES, capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="A creature token departure needs the sealed prior attacking state for its exclusive result",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.leave", event_condition=rules.condition(), effects=(rules.effect(),),
        lowerable=True, exact=not blockers, template_id=rules.TEMPLATE, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blockers, capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
