"""Source-spanned grouped graveyard costs over the existing upkeep owner."""

from ..cumulative_graveyard_upkeep import compile_graveyard_library_upkeep
from .cumulative_object_upkeep import build_cumulative_upkeep_node


def cumulative_graveyard_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    return build_cumulative_upkeep_node(
        parser_fn=compile_graveyard_library_upkeep,
        template_id="cumulative-graveyard-library-upkeep-v1",
        reason="Grouped graveyard upkeep lacks its complete cost and source owners",
        node_id=node_id, line=line, material_line=material_line, span=span,
        mechanics=mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
