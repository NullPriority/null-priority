from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import opposing_token_copy as rules
from ..rules.trigger_limits import TriggerLimitSpec
from .gated_node import build_gated_triggered_node


def opposing_token_copy_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_opposing_token_copy(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=rules.DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event="permanent.enter", event_condition=rules.condition(), effects=(rules.effect(),),
        reason="The opposing arrivals require an original once-per-turn and simultaneous tapped copy contract",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"),
        trigger_limit=TriggerLimitSpec().to_dict(), template_id=rules.TEMPLATE,
    )
