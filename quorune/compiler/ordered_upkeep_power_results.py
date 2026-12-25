"""Build one original upkeep node with independently gated ordered results."""

from ..native_rules import native
native_ordered_upkeep_power_thresholds = native.native_ordered_upkeep_power_thresholds

from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
from ..rules.ordered_upkeep_power_results import DEPENDENCIES, MECHANIC, TEMPLATE, ordered_upkeep_power_stages
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


def ordered_upkeep_power_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    shape = native_ordered_upkeep_power_thresholds(" ".join(material_line.split()), re)
    if shape is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin',
        reason='The ordered upkeep power results require their independent condition and outcome owners.',
        template_id=TEMPLATE, effects=ordered_upkeep_power_stages(*shape), event_condition=CONTROLLER_UPKEEP,
        mechanics=(RESOLUTION_CONDITION_MECHANIC, MECHANIC), runtime_coverage=(),
    )
