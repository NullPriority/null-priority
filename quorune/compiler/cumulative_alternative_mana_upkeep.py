"""Closed source-spanned per-age alternative-color mana prices."""

from ..cumulative_alternative_mana_upkeep import compile_alternative_mana_upkeep
from .cumulative_object_upkeep import build_cumulative_upkeep_node


def cumulative_alternative_mana_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    return build_cumulative_upkeep_node(
        parser_fn=compile_alternative_mana_upkeep,
        template_id="cumulative-upkeep-alternative-mana-v1",
        reason="Alternative mana upkeep lacks its source and price ownership",
        node_id=node_id, line=line, material_line=material_line, span=span,
        mechanics=mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
