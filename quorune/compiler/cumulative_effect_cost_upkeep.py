"""Source-spanned beneficial actions used as complete cumulative upkeep costs."""

from ..cumulative_effect_cost_upkeep import compile_effect_cost_upkeep
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
from .gated_node import build_gated_triggered_node


def cumulative_effect_cost_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    if mechanics != ("cumulative upkeep",):
        return None
    spec = compile_effect_cost_upkeep(material_line)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=spec.capabilities,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="step.begin", event_condition=CONTROLLER_UPKEEP,
        reason="Beneficial upkeep cost lacks its complete cost/source ownership",
        template_id="cumulative-upkeep-beneficial-cost-v1", effects=(spec.effect(),),
        mechanics=(*mechanics, FIXED_EFFECT_PAYMENT_MECHANIC), runtime_coverage=(),
    )
