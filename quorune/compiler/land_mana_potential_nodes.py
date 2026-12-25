from __future__ import annotations

"""Source-spanned lowering for mana based on another land's live potential."""

from ..land_mana_potential import (
    LAND_MANA_POTENTIAL_HANDLER_ID, compile_land_potential_mana,
)
from .activated_costs import activated_ability_cost
from .descriptor_template_common import descriptor_envelope
from .gated_node import build_gated_mana_node


def land_potential_mana_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
    spec = compile_land_potential_mana(ability)
    if spec is None:
        return None
    return build_gated_mana_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=spec.output.capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="Land mana potential lacks trusted output ownership",
        template_id="activated-mana-land-potential-v1",
        cost=activated_ability_cost(ability),
        handlers=(descriptor_envelope(
            LAND_MANA_POTENTIAL_HANDLER_ID,
            "activate",
            ability=spec.to_dict(),
        ),),
        exact_uses_blockers=True,
    )
