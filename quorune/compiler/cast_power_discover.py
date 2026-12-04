"""Compile a qualified creature cast into a Discover using its committed mana value."""

from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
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
    gate = explicit_capabilities_gate(
        cast_creature_discover_capabilities(),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Power-qualified Discover requires the committed creature spell and mana value",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield", event="spell.cast",
        event_condition=cast_creature_discover_condition(int(match["minimum"])), lowerable=True, exact=not blocked,
        template_id="controller-creature-spell-power-discover-v1", effects=(cast_creature_discover_effect(),),
        mechanics=cast_creature_discover_mechanics(), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
