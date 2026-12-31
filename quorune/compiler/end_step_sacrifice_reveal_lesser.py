"""Lower own end-step optional sacrifice triggers revealing a lesser-MV nonlegendary creature."""

from __future__ import annotations


def end_step_sacrifice_reveal_lesser_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    from .typed_observer_nodes import _build_rules_triggered_node

    return _build_rules_triggered_node(
        "end_step_sacrifice_reveal_lesser",
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
