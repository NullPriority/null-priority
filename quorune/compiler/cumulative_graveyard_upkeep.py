"""Source-spanned grouped graveyard costs over the existing upkeep owner."""

from ..cumulative_graveyard_upkeep import compile_graveyard_library_upkeep
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
from .gated_node import build_gated_triggered_node


def cumulative_graveyard_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    if mechanics != ("cumulative upkeep",):
        return None
    spec = compile_graveyard_library_upkeep(material_line)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=spec.capabilities,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="step.begin", event_condition=CONTROLLER_UPKEEP,
        reason="Grouped graveyard upkeep lacks its complete cost and source owners",
        template_id="cumulative-graveyard-library-upkeep-v1", effects=(spec.effect(),),
        mechanics=(*mechanics, FIXED_EFFECT_PAYMENT_MECHANIC), runtime_coverage=(),
    )
