"""Source-spanned cumulative upkeep with one repeated closed object cost."""

from __future__ import annotations

from ..cumulative_object_upkeep import compile_cumulative_object_upkeep
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
from .gated_node import build_gated_triggered_node


def build_cumulative_upkeep_node(
    *,
    parser_fn,
    template_id: str,
    reason: str,
    node_id,
    line,
    material_line,
    span,
    mechanics,
    capability_registry,
    capability_profile,
    residuals,
):
    if mechanics != ("cumulative upkeep",):
        return None
    spec = parser_fn(material_line)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=spec.capabilities,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="step.begin", event_condition=CONTROLLER_UPKEEP,
        reason=reason, template_id=template_id, effects=(spec.effect(),),
        mechanics=(*mechanics, FIXED_EFFECT_PAYMENT_MECHANIC), runtime_coverage=(),
    )


def cumulative_object_upkeep_node(
    *, node_id, line, material_line, span, mechanics, capability_registry, capability_profile, residuals,
):
    return build_cumulative_upkeep_node(
        parser_fn=compile_cumulative_object_upkeep,
        template_id="cumulative-upkeep-fixed-objects-v1",
        reason="Object cumulative upkeep lacks its repeated cost ownership",
        node_id=node_id, line=line, material_line=material_line, span=span,
        mechanics=mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
