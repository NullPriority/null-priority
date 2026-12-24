"""Static replacement node for Library of Leng's effect-only discard redirection."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.effect_discard_library_top import (
    EFFECT_DISCARD_LIBRARY_TOP_DEPENDENCIES,
    effect_discard_library_top_descriptor,
)
from .static_runtime_nodes import runtime_handler_node


_EFFECT_DISCARD_LIBRARY_TOP_TEXT = (
    "if an effect causes you to discard a card, discard it, "
    "but you may put it on top of your library instead of into your graveyard."
)


def effect_discard_library_top_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split()).casefold()
    if normalized != _EFFECT_DISCARD_LIBRARY_TOP_TEXT:
        return None
    return runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        compiled=(
            "fixed-effect-discard-library-top-v1",
            effect_discard_library_top_descriptor(),
            EFFECT_DISCARD_LIBRARY_TOP_DEPENDENCIES,
        ),
        kind="replacement_effect",
        event="zone.change",
        active_zone="battlefield",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            "Effect-only discard library-top replacement requires sealed discard-effect "
            "provenance and destination replacement authority."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
