"""Closed source-spanned per-age alternative-color mana prices."""

from ..cumulative_alternative_mana_upkeep import compile_alternative_mana_upkeep
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
from .gated_node import build_gated_triggered_node


def cumulative_alternative_mana_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    if mechanics != ("cumulative upkeep",):
        return None
    spec = compile_alternative_mana_upkeep(material_line)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=spec.capabilities,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="step.begin", event_condition=CONTROLLER_UPKEEP,
        reason="Alternative mana upkeep lacks its source and price ownership",
        template_id="cumulative-upkeep-alternative-mana-v1", effects=(spec.effect(),),
        mechanics=(*mechanics, FIXED_EFFECT_PAYMENT_MECHANIC), runtime_coverage=(),
    )
