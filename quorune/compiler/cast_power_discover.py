"""Compile a qualified creature cast into a Discover using its committed mana value."""

from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from ..rules.discover_capability_shapes import (
    cast_creature_discover_capabilities, cast_creature_discover_condition, cast_creature_discover_effect,
    cast_creature_discover_mechanics,
)


_CAST_DISCOVER = re.compile(
    r"Whenever you cast a creature spell with power (?P<minimum>0|[1-9][0-9]{0,2}) or greater, "
    r"discover X, where X is that spell['’]s mana value\.?",
    re.IGNORECASE,
)


def cast_creature_discover_node(*, node_id, line, material_line, span,
                               capability_registry, capability_profile, residuals):
    match = _CAST_DISCOVER.fullmatch(material_line)
    if match is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=cast_creature_discover_capabilities(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        reason="Power-qualified Discover requires the committed creature spell and mana value",
        template_id="controller-creature-spell-power-discover-v1",
        effects=(cast_creature_discover_effect(),),
        event_condition=cast_creature_discover_condition(int(match["minimum"])),
        mechanics=cast_creature_discover_mechanics(),
    )
