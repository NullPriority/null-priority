from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import opposing_token_copy as rules
from ..rules.trigger_limits import TriggerLimitSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def opposing_token_copy_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_opposing_token_copy(material_line):
        return None
    gate = explicit_capabilities_gate(rules.DEPENDENCIES, capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The opposing arrivals require an original once-per-turn and simultaneous tapped copy contract",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter", event_condition=rules.condition(), effects=(rules.effect(),),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"),
        trigger_limit=TriggerLimitSpec().to_dict(), lowerable=True, exact=not blockers, template_id=rules.TEMPLATE,
        residual_ids=blockers, capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
