from __future__ import annotations

"""Compile the complete chosen-use sacrifice trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import sacrifice_lesser_return as rules
from ..rules.trigger_limits import OPTIONAL_RESULT_LIMIT_KIND, TriggerLimitSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def sacrifice_lesser_return_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_sacrifice_lesser_return(material_line):
        return None
    gate = explicit_capabilities_gate(rules.DEPENDENCIES, capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The chosen sacrifice return requires its exact target, prior mana value and once-per-turn use",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.sacrificed", event_condition=rules.condition(),
        effects=rules.effects(), target_schema=rules.target(), lowerable=True, exact=not blockers,
        template_id=rules.TEMPLATE, trigger_limit=TriggerLimitSpec(rules.LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND).to_dict(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blockers,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
