from __future__ import annotations

"""Compile the complete chosen-use sacrifice trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import sacrifice_lesser_return as rules
from ..rules.trigger_limits import OPTIONAL_RESULT_LIMIT_KIND, TriggerLimitSpec
from .gated_node import build_gated_triggered_node


def sacrifice_lesser_return_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_sacrifice_lesser_return(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=rules.DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event="permanent.sacrificed", event_condition=rules.condition(),
        effects=rules.effects(), target_schema=rules.target(),
        reason="The chosen sacrifice return requires its exact target, prior mana value and once-per-turn use",
        template_id=rules.TEMPLATE,
        trigger_limit=TriggerLimitSpec(rules.LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND).to_dict(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )
