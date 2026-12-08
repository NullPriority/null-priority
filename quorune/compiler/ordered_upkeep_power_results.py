"""Build one original upkeep node with independently gated ordered results."""

from _quorune_rules_native import native_ordered_upkeep_power_thresholds

from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
from ..rules.ordered_upkeep_power_results import DEPENDENCIES, MECHANIC, TEMPLATE, ordered_upkeep_power_stages
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def ordered_upkeep_power_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    shape = native_ordered_upkeep_power_thresholds(" ".join(material_line.split()), re)
    if shape is None:
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    bad = ()
    if gate.blockers:
        bad = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span, blockers=gate.blockers,
            reason="The ordered upkeep power results require their independent condition and outcome owners.",
        ),)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="step.begin", lowerable=True, exact=not gate.blockers, template_id=TEMPLATE,
        event_condition=CONTROLLER_UPKEEP, effects=ordered_upkeep_power_stages(*shape),
        mechanics=(RESOLUTION_CONDITION_MECHANIC, MECHANIC),
        residual_ids=bad, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
