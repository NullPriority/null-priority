"""Lower a source ordinal threshold only from its complete printed clause."""

from ..counter_transition_model import COUNTER_TRANSITION_EVENT
from ..rules.counter_threshold_reset import DEPENDENCIES, MECHANIC, printed_threshold_reset, hour_threshold_effects
from .gated_node import build_gated_triggered_node


def counter_threshold_reset_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    parsed = printed_threshold_reset(material_line)
    if parsed is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=COUNTER_TRANSITION_EVENT,
        reason="Counter threshold reset requires the committed crossing and complete ordered effects",
        template_id=parsed[0], effects=hour_threshold_effects(), event_condition=parsed[1],
        mechanics=("cr-603-handling-triggered-abilities", MECHANIC),
    )
