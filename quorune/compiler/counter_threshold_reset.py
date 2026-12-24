"""Lower a source ordinal threshold only from its complete printed clause."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_transition_model import COUNTER_TRANSITION_EVENT
from ..rules.counter_threshold_reset import DEPENDENCIES, MECHANIC, printed_threshold_reset, hour_threshold_effects
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def counter_threshold_reset_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    parsed = printed_threshold_reset(material_line)
    if parsed is None:
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = gate.blocked_residuals(
        residuals, text=line, span=span,
        reason="Counter threshold reset requires the committed crossing and complete ordered effects",
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=COUNTER_TRANSITION_EVENT, lowerable=True, exact=not blocked,
        template_id=parsed[0],
        event_condition=parsed[1], effects=hour_threshold_effects(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", MECHANIC),
        residual_ids=blocked, **gate.node_capabilities(),
    )
