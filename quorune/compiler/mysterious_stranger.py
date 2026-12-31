"""Lower Mysterious Stranger's ETB per-graveyard exile and conditional random copy-cast."""

from __future__ import annotations


def mysterious_stranger_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    from .typed_observer_nodes import _build_rules_triggered_node

    return _build_rules_triggered_node(
        "mysterious_stranger",
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
