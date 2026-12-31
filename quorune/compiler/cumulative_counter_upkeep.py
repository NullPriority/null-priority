"""Source-spanned non-target counter costs for cumulative upkeep."""

from ..cumulative_counter_upkeep import compile_counter_cumulative_upkeep
from .cumulative_object_upkeep import build_cumulative_upkeep_node


def cumulative_counter_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    return build_cumulative_upkeep_node(
        parser_fn=compile_counter_cumulative_upkeep,
        template_id="cumulative-upkeep-counter-costs-v1",
        reason="Counter upkeep lacks its cost and source ownership",
        node_id=node_id, line=line, material_line=material_line, span=span,
        mechanics=mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
