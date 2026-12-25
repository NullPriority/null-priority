"""Source-spanned beneficial actions used as complete cumulative upkeep costs."""

from ..cumulative_effect_cost_upkeep import compile_effect_cost_upkeep
from .cumulative_object_upkeep import build_cumulative_upkeep_node


def cumulative_effect_cost_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    return build_cumulative_upkeep_node(
        parser_fn=compile_effect_cost_upkeep,
        template_id="cumulative-upkeep-beneficial-cost-v1",
        reason="Beneficial upkeep cost lacks its complete cost/source ownership",
        node_id=node_id, line=line, material_line=material_line, span=span,
        mechanics=mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
