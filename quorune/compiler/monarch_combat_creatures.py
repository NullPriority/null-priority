"""Compile the exact monarch grouped combat tap-and-stun result."""
from ..native_rules import native
native_monarch_combat_creatures_trigger = native.native_monarch_combat_creatures_trigger
from ..rules.monarch_combat_creatures import DEPENDENCIES,EVENT,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node


def monarch_combat_creatures_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_monarch_combat_creatures_trigger(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=EVENT,
        reason='Monarch combat damage requires its simultaneous source batch and ordered tap/stun result',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities',),
    )
