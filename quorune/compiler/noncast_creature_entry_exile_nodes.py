"""Static replacement node for non-cast creature entry exile (Containment Priest)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.noncast_creature_entry_exile import (
    NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES,
    noncast_creature_entry_exile_descriptor,
)
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_STATIC_TEXT = re.compile(
    r"if a (?P<nontoken>nontoken )?creature would enter(?: the battlefield)? and it wasn['’]t cast, exile it instead\.",
    re.I,
)


def noncast_creature_entry_exile_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    normalized = " ".join(material_line.split())
    match = _STATIC_TEXT.fullmatch(normalized)
    if match is None:
        return None
    nontoken_only = bool(match["nontoken"])
    return runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        compiled=(
            "fixed-noncast-creature-entry-exile-v1",
            noncast_creature_entry_exile_descriptor(nontoken_only=nontoken_only),
            NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES,
        ),
        kind="replacement_effect",
        event="zone.change",
        active_zone="battlefield",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            "Non-cast creature entry exile replacement requires cast-origin tracking "
            "and destination replacement authority."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
