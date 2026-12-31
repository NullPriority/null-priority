"""Lower Industrial Advancement's end-step optional sacrifice and look-at-top-X trigger."""

from __future__ import annotations


def industrial_advancement_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    from .typed_observer_nodes import _build_rules_triggered_node

    return _build_rules_triggered_node(
        "industrial_advancement",
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
